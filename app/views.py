"""Web pages."""
import os
import shutil
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from .costing import RecipeCycleError, email_body, margin, shopping_list, unit_cost
from .models import (
    Bake,
    BakeItem,
    Ingredient,
    Recipe,
    RecipeLine,
    Recipient,
    Supplier,
    SupplierProduct,
    UNITS,
    db,
)

bp = Blueprint("main", __name__)

STALE_DAYS = 180


# ---------------------------------------------------------------- helpers

def _float(value, default=None):
    try:
        return float(str(value).replace("£", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return default


def _supplier(name):
    name = (name or "").strip()
    if not name:
        return None
    s = Supplier.query.filter(db.func.lower(Supplier.name) == name.lower()).first()
    if s is None:
        s = Supplier(name=name)
        db.session.add(s)
    return s


def recipe_summary(recipe):
    try:
        cost, breakdown = unit_cost(recipe)
    except RecipeCycleError as e:
        return {"recipe": recipe, "cost": None, "missing": [str(e)], "margin": None, "margin_pct": None}
    m, pct = margin(recipe)
    return {
        "recipe": recipe,
        "cost": cost,
        "missing": sorted(breakdown.missing_prices),
        "margin": m,
        "margin_pct": pct,
    }


def sellable_by_category():
    groups = {}
    for r in Recipe.query.filter_by(sellable=True).order_by(Recipe.category, Recipe.name):
        groups.setdefault(r.category or "Other", []).append(r)
    return groups


# ---------------------------------------------------------------- home

@bp.route("/")
def home():
    return redirect(url_for("main.plan_bake"))


# ---------------------------------------------------------------- ingredients & prices

@bp.route("/ingredients")
def ingredients():
    q = request.args.get("q", "").strip()
    query = Ingredient.query.order_by(Ingredient.name)
    if q:
        query = query.filter(Ingredient.name.ilike(f"%{q}%"))
    stale_before = date.today() - timedelta(days=STALE_DAYS)
    return render_template("ingredients.html", ingredients=query.all(), q=q, stale_before=stale_before,
                           units=UNITS)


@bp.route("/ingredients/new", methods=["POST"])
def ingredient_new():
    name = request.form.get("name", "").strip()
    if not name:
        flash("Give the ingredient a name.", "error")
        return redirect(url_for("main.ingredients"))
    if Ingredient.query.filter(db.func.lower(Ingredient.name) == name.lower()).first():
        flash(f"'{name}' already exists.", "error")
        return redirect(url_for("main.ingredients", q=name))
    ing = Ingredient(name=name, unit=request.form.get("unit", "g"))
    db.session.add(ing)
    db.session.commit()
    return redirect(url_for("main.ingredient", ing_id=ing.id))


@bp.route("/ingredients/<int:ing_id>", methods=["GET", "POST"])
def ingredient(ing_id):
    ing = db.get_or_404(Ingredient, ing_id)
    if request.method == "POST":
        ing.name = request.form.get("name", ing.name).strip() or ing.name
        unit = request.form.get("unit")
        if unit in UNITS:
            ing.unit = unit
        db.session.commit()
        flash("Saved.", "ok")
        return redirect(url_for("main.ingredient", ing_id=ing.id))
    used_in = (
        Recipe.query.join(RecipeLine, RecipeLine.recipe_id == Recipe.id)
        .filter(RecipeLine.ingredient_id == ing.id)
        .order_by(Recipe.name)
        .distinct()
        .all()
    )
    suppliers = Supplier.query.order_by(Supplier.name).all()
    return render_template("ingredient.html", ing=ing, used_in=used_in, suppliers=suppliers, units=UNITS,
                           stale_before=date.today() - timedelta(days=STALE_DAYS))


@bp.route("/products/<int:prod_id>/price", methods=["POST"])
def product_price(prod_id):
    p = db.get_or_404(SupplierProduct, prod_id)
    price = _float(request.form.get("pack_price"))
    size = _float(request.form.get("pack_size"), p.pack_size)
    if price is None or not size:
        flash("Enter a price and pack size.", "error")
    elif price != p.pack_price or size != p.pack_size:
        p.set_price(price, pack_size=size, source="manual")
        db.session.commit()
        flash(f"Updated {p.ingredient.name}: £{price:.2f} for {size:g} {p.ingredient.unit}.", "ok")
    else:
        p.last_updated = date.today()  # confirmed unchanged
        db.session.commit()
        flash(f"Confirmed {p.ingredient.name} price is still £{price:.2f}.", "ok")
    return redirect(request.form.get("next") or url_for("main.ingredient", ing_id=p.ingredient_id))


@bp.route("/ingredients/<int:ing_id>/products", methods=["POST"])
def product_new(ing_id):
    ing = db.get_or_404(Ingredient, ing_id)
    price, size = _float(request.form.get("pack_price")), _float(request.form.get("pack_size"))
    if price is None or not size:
        flash("Enter a price and pack size.", "error")
        return redirect(url_for("main.ingredient", ing_id=ing.id))
    p = SupplierProduct(ingredient=ing, supplier=_supplier(request.form.get("supplier")),
                        notes=request.form.get("notes") or None, pack_price=price, pack_size=size)
    p.set_price(price, source="manual")
    db.session.add(p)
    if request.form.get("preferred"):
        ing.preferred_product = p
    db.session.commit()
    flash("Supplier price added.", "ok")
    return redirect(url_for("main.ingredient", ing_id=ing.id))


@bp.route("/products/<int:prod_id>/prefer", methods=["POST"])
def product_prefer(prod_id):
    p = db.get_or_404(SupplierProduct, prod_id)
    p.ingredient.preferred_product = p
    db.session.commit()
    return redirect(url_for("main.ingredient", ing_id=p.ingredient_id))


@bp.route("/products/<int:prod_id>/delete", methods=["POST"])
def product_delete(prod_id):
    p = db.get_or_404(SupplierProduct, prod_id)
    ing = p.ingredient
    if ing.preferred_product_id == p.id:
        ing.preferred_product = None
    db.session.delete(p)
    db.session.commit()
    flash("Supplier price removed.", "ok")
    return redirect(url_for("main.ingredient", ing_id=ing.id))


# ---------------------------------------------------------------- recipes

@bp.route("/recipes")
def recipes():
    groups = {}
    for r in Recipe.query.order_by(Recipe.sellable.desc(), Recipe.category, Recipe.name):
        groups.setdefault(r.category or "Other", []).append(recipe_summary(r))
    return render_template("recipes.html", groups=groups)


@bp.route("/recipes/new", methods=["POST"])
def recipe_new():
    name = request.form.get("name", "").strip()
    if not name or Recipe.query.filter_by(name=name).first():
        flash("Choose a new, unique recipe name.", "error")
        return redirect(url_for("main.recipes"))
    r = Recipe(name=name, category=request.form.get("category") or None, yield_qty=1, yield_unit="each")
    db.session.add(r)
    db.session.commit()
    return redirect(url_for("main.recipe", recipe_id=r.id))


@bp.route("/recipes/<int:recipe_id>", methods=["GET", "POST"])
def recipe(recipe_id):
    r = db.get_or_404(Recipe, recipe_id)
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name and name != r.name and Recipe.query.filter_by(name=name).first():
            flash(f"Another recipe is already called '{name}'.", "error")
        elif name:
            r.name = name
        r.category = request.form.get("category") or None
        r.yield_qty = _float(request.form.get("yield_qty"), r.yield_qty) or r.yield_qty
        r.yield_unit = request.form.get("yield_unit") or r.yield_unit
        r.sellable = bool(request.form.get("sellable"))
        r.selling_price = _float(request.form.get("selling_price"))
        r.notes = request.form.get("notes") or None
        for line in r.lines:
            q = _float(request.form.get(f"line_{line.id}"))
            if q is not None:
                line.quantity = q
        db.session.commit()
        flash("Recipe saved.", "ok")
        return redirect(url_for("main.recipe", recipe_id=r.id))

    summary = recipe_summary(r)
    line_rows = []
    for line in r.lines:
        if line.ingredient is not None:
            cpu = line.ingredient.cost_per_unit
            cost = line.quantity * cpu if cpu is not None else None
        else:
            try:
                sub_cost, _ = unit_cost(line.sub_recipe)
                cost = line.quantity * sub_cost
            except RecipeCycleError:
                cost = None
        line_rows.append((line, cost))
    used_in = (
        Recipe.query.join(RecipeLine, RecipeLine.recipe_id == Recipe.id)
        .filter(RecipeLine.sub_recipe_id == r.id)
        .order_by(Recipe.name)
        .all()
    )
    return render_template(
        "recipe.html", r=r, s=summary, line_rows=line_rows, used_in=used_in,
        ingredients=Ingredient.query.order_by(Ingredient.name).all(),
        sub_recipes=Recipe.query.filter(Recipe.id != r.id).order_by(Recipe.name).all(),
        categories=sorted({c for (c,) in db.session.query(Recipe.category).distinct() if c}),
    )


@bp.route("/recipes/<int:recipe_id>/lines", methods=["POST"])
def recipe_line_add(recipe_id):
    r = db.get_or_404(Recipe, recipe_id)
    qty = _float(request.form.get("quantity"))
    choice = request.form.get("item", "")
    if qty is None or ":" not in choice:
        flash("Pick an ingredient or recipe and a quantity.", "error")
        return redirect(url_for("main.recipe", recipe_id=r.id))
    kind, item_id = choice.split(":", 1)
    line = RecipeLine(quantity=qty, position=len(r.lines))
    if kind == "i":
        line.ingredient = db.get_or_404(Ingredient, int(item_id))
    else:
        line.sub_recipe = db.get_or_404(Recipe, int(item_id))
    r.lines.append(line)
    try:
        unit_cost(r)
    except RecipeCycleError:
        db.session.rollback()
        flash("That would make the recipe contain itself.", "error")
        return redirect(url_for("main.recipe", recipe_id=r.id))
    db.session.commit()
    return redirect(url_for("main.recipe", recipe_id=r.id))


@bp.route("/lines/<int:line_id>/delete", methods=["POST"])
def recipe_line_delete(line_id):
    line = db.get_or_404(RecipeLine, line_id)
    rid = line.recipe_id
    db.session.delete(line)
    db.session.commit()
    return redirect(url_for("main.recipe", recipe_id=rid))


@bp.route("/recipes/<int:recipe_id>/duplicate", methods=["POST"])
def recipe_duplicate(recipe_id):
    r = db.get_or_404(Recipe, recipe_id)
    name = f"{r.name} (copy)"
    n = 2
    while Recipe.query.filter_by(name=name).first():
        name = f"{r.name} (copy {n})"
        n += 1
    copy = Recipe(name=name, category=r.category, yield_qty=r.yield_qty, yield_unit=r.yield_unit,
                  sellable=r.sellable, selling_price=r.selling_price, notes=r.notes)
    for line in r.lines:
        copy.lines.append(RecipeLine(position=line.position, ingredient=line.ingredient,
                                     sub_recipe=line.sub_recipe, quantity=line.quantity))
    db.session.add(copy)
    db.session.commit()
    flash(f"Created '{name}'.", "ok")
    return redirect(url_for("main.recipe", recipe_id=copy.id))


@bp.route("/recipes/<int:recipe_id>/delete", methods=["POST"])
def recipe_delete(recipe_id):
    r = db.get_or_404(Recipe, recipe_id)
    if RecipeLine.query.filter_by(sub_recipe_id=r.id).first():
        flash("This recipe is used inside other recipes - remove it from them first.", "error")
        return redirect(url_for("main.recipe", recipe_id=r.id))
    if BakeItem.query.filter_by(recipe_id=r.id).first():
        flash("This recipe is in saved bakes - untick 'Sellable item' instead of deleting it.", "error")
        return redirect(url_for("main.recipe", recipe_id=r.id))
    db.session.delete(r)
    db.session.commit()
    flash(f"Deleted '{r.name}'.", "ok")
    return redirect(url_for("main.recipes"))


# ---------------------------------------------------------------- plan a bake

def _hall_recipient():
    return Recipient.query.filter_by(charge_hall=True).order_by(Recipient.position, Recipient.id).first()


def _order_from_form(form):
    """[(Recipe, Recipient, qty)] from fields q_<recipe id>_<recipient id> (q_<recipe id> = the hall)."""
    totals = {}
    hall = None
    for key, val in form.items():
        if not key.startswith("q_"):
            continue
        q = _float(val)
        if not q or q < 0:
            continue
        parts = key[2:].split("_")
        try:
            recipe_id = int(parts[0])
            recipient_id = int(parts[1]) if len(parts) > 1 else None
        except ValueError:
            continue
        if recipient_id is None:
            hall = hall or _hall_recipient()
            recipient_id = hall.id if hall else None
        totals[(recipe_id, recipient_id)] = totals.get((recipe_id, recipient_id), 0) + q
    order = []
    for (recipe_id, recipient_id), q in totals.items():
        r = db.session.get(Recipe, recipe_id)
        who = db.session.get(Recipient, recipient_id) if recipient_id else None
        if r is not None:
            order.append((r, who, q))
    return _sort_order(order)


def _sort_order(order):
    def key(item):
        r, who, _ = item
        charged = who is None or who.charge_hall
        return (not charged, who.position if who else 0, who.name if who else "",
                r.category or "", r.name)
    return sorted(order, key=key)


@bp.route("/bake", methods=["GET", "POST"])
def plan_bake():
    order, results = [], None
    bake_date = date.today()
    notes = ""
    if request.method == "POST":
        order = _order_from_form(request.form)
        notes = request.form.get("notes", "")
        try:
            bake_date = datetime.strptime(request.form.get("bake_date", ""), "%Y-%m-%d").date()
        except ValueError:
            pass
        if not order:
            flash("Enter a quantity for at least one item.", "error")
        else:
            results = build_results(order, bake_date, notes)
            if request.form.get("action") == "save":
                if results["unpriced"]:
                    flash("Set a selling price for every item that's being charged before saving.", "error")
                else:
                    bake = Bake(date=bake_date, notes=notes or None)
                    for row in results["rows"]:
                        bake.items.append(BakeItem(recipe=row["recipe"], recipient=row["recipient"],
                                                   quantity=row["qty"], unit_cost=row["unit_cost"],
                                                   unit_price=row["price"] or 0.0))
                    db.session.add(bake)
                    db.session.commit()
                    flash("Bake saved.", "ok")
                    return redirect(url_for("main.bake", bake_id=bake.id))
    return _render_plan(order, results, bake_date, notes)


def _render_plan(order, results, bake_date, notes):
    quantities = {(r.id, who.id if who else None): q for r, who, q in order}
    recipients = Recipient.ordered(active_only=True)
    # keep showing an inactive recipient's column if this order uses it
    used = {who.id for _, who, _ in order if who is not None}
    recipients += [w for w in Recipient.ordered() if not w.active and w.id in used]
    return render_template("plan_bake.html", groups=sellable_by_category(), recipients=recipients,
                           quantities=quantities, results=results, bake_date=bake_date, notes=notes)


def build_results(order, bake_date, notes, snapshot=None):
    """Rows, totals, shopping list and email for an order.

    order: [(Recipe, Recipient or None, qty)]; None recipient = the hall.
    snapshot: {(recipe_id, recipient_id): (unit_cost, price)} for saved bakes.
    Only charged recipients' items are charged; each charged recipient gets its own email.
    The shopping list covers everything.
    """
    rows = []
    for r, who, q in order:
        charged = who is None or who.charge_hall
        snap_key = (r.id, who.id if who else None)
        if snapshot and snap_key in snapshot:
            cost, price = snapshot[snap_key]
            missing = []
        else:
            cost, breakdown = unit_cost(r)
            price = r.selling_price
            missing = sorted(breakdown.missing_prices)
        rows.append({
            "recipe": r, "recipient": who, "charged": charged, "qty": q, "unit_cost": cost, "price": price,
            "line_cost": cost * q,
            "line_charge": price * q if (charged and price is not None) else None,
            "missing": missing, "below_cost": charged and price is not None and price < cost,
        })
    hall_rows = [r for r in rows if r["charged"]]
    other_rows = [r for r in rows if not r["charged"]]
    hall_cost = sum(r["line_cost"] for r in hall_rows)
    total_charge = sum(r["line_charge"] or 0 for r in hall_rows)
    unpriced = sorted({r["recipe"].name for r in hall_rows if r["price"] is None})
    shop = shopping_list([(r, q) for r, _, q in order])
    shop_total = sum(l.cost_of_packs or 0 for lines in shop.values() for l in lines)
    groups = {}  # one per recipient, in order (hall first)
    for row in rows:
        w = row["recipient"]
        key = w.id if w else None
        g = groups.setdefault(key, {"name": w.name if w else "Hall", "charged": row["charged"], "rows": [],
                                    "cost": 0.0, "charge": 0.0, "unpriced": False})
        g["rows"].append(row)
        g["cost"] += row["line_cost"]
        if row["charged"]:
            if row["line_charge"] is None:
                g["unpriced"] = True
            else:
                g["charge"] += row["line_charge"]
    for g in groups.values():
        g["qty"] = sum(r["qty"] for r in g["rows"])
        g["margin"] = g["charge"] - g["cost"] if g["charged"] and not g["unpriced"] else None
        # every charged recipient gets its own email (selling prices only)
        g["email"] = (email_body(bake_date, _email_items(g["rows"]), notes, g["name"])
                      if g["charged"] and not g["unpriced"] else None)
    email = next((g["email"] for g in groups.values() if g["email"]), None)
    return {
        "rows": rows, "hall_rows": hall_rows, "other_rows": other_rows, "groups": list(groups.values()),
        "hall_cost": hall_cost, "other_cost": sum(r["line_cost"] for r in other_rows),
        "total_cost": sum(r["line_cost"] for r in rows), "total_charge": total_charge,
        "margin": total_charge - hall_cost if hall_rows and not unpriced else None,
        "unpriced": unpriced, "email": email, "shopping": shop, "shop_total": shop_total,
    }


def _email_items(hall_rows):
    """(name, qty, price) per item, merging the same item at the same price."""
    merged = {}
    for row in hall_rows:
        key = (row["recipe"].name, row["price"])
        merged[key] = merged.get(key, 0) + row["qty"]
    return [(name, qty, price) for (name, price), qty in merged.items()]


# ---------------------------------------------------------------- bakes

@bp.route("/bakes")
def bakes():
    return render_template("bakes.html", bakes=Bake.query.order_by(Bake.date.desc(), Bake.id.desc()).all())


@bp.route("/bakes/<int:bake_id>")
def bake(bake_id):
    b = db.get_or_404(Bake, bake_id)
    order = _sort_order([(i.recipe, i.recipient, i.quantity) for i in b.items])
    snapshot = {(i.recipe_id, i.recipient_id): (i.unit_cost, i.unit_price if i.charged else None)
                for i in b.items}
    results = build_results(order, b.date, b.notes, snapshot)
    return render_template("bake.html", b=b, results=results)


@bp.route("/bakes/<int:bake_id>/delete", methods=["POST"])
def bake_delete(bake_id):
    b = db.get_or_404(Bake, bake_id)
    db.session.delete(b)
    db.session.commit()
    flash("Bake deleted.", "ok")
    return redirect(url_for("main.bakes"))


@bp.route("/bakes/<int:bake_id>/reuse")
def bake_reuse(bake_id):
    """Open Plan a Bake pre-filled with this bake's quantities."""
    b = db.get_or_404(Bake, bake_id)
    order = [(i.recipe, i.recipient, i.quantity) for i in b.items]
    return _render_plan(order, None, date.today(), "")


# ---------------------------------------------------------------- recipients

@bp.route("/recipients", methods=["GET", "POST"])
def recipients():
    if request.method == "POST":
        for who in Recipient.query.all():
            name = request.form.get(f"name_{who.id}", "").strip()
            if name and name != who.name:
                if Recipient.query.filter(db.func.lower(Recipient.name) == name.lower(),
                                          Recipient.id != who.id).first():
                    flash(f"There is already a recipient called '{name}'.", "error")
                else:
                    who.name = name
            who.charge_hall = bool(request.form.get(f"charge_{who.id}"))
            who.active = bool(request.form.get(f"active_{who.id}"))
            who.position = int(_float(request.form.get(f"position_{who.id}"), who.position) or 0)
        new = request.form.get("new_name", "").strip()
        if new:
            if Recipient.query.filter(db.func.lower(Recipient.name) == new.lower()).first():
                flash(f"There is already a recipient called '{new}'.", "error")
            else:
                pos = (db.session.query(db.func.max(Recipient.position)).scalar() or 0) + 1
                db.session.add(Recipient(name=new, charge_hall=bool(request.form.get("new_charge")),
                                         position=pos))
        db.session.commit()
        if not Recipient.query.filter_by(charge_hall=True).first():
            flash("No recipient has Charge ticked, so bakes won't produce an email.", "error")
        else:
            flash("Recipients saved.", "ok")
        return redirect(url_for("main.recipients"))
    used = {rid for (rid,) in db.session.query(BakeItem.recipient_id).distinct()}
    return render_template("recipients.html", recipients=Recipient.ordered(), used=used)


@bp.route("/recipients/<int:rec_id>/delete", methods=["POST"])
def recipient_delete(rec_id):
    who = db.get_or_404(Recipient, rec_id)
    if BakeItem.query.filter_by(recipient_id=who.id).first():
        flash(f"'{who.name}' is in saved bakes - untick 'Show' to hide it instead.", "error")
    else:
        db.session.delete(who)
        db.session.commit()
        flash(f"Removed '{who.name}'.", "ok")
    return redirect(url_for("main.recipients"))


# ---------------------------------------------------------------- backup

@bp.route("/backup", methods=["POST"])
def backup():
    uri = current_app.config["SQLALCHEMY_DATABASE_URI"]
    path = uri.replace("sqlite:///", "")
    if not os.path.exists(path):
        abort(404)
    folder = os.path.join(os.path.dirname(path), "backups")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"bakeoff-{datetime.now():%Y%m%d-%H%M%S}.db")
    db.session.commit()
    shutil.copy2(path, dest)
    flash(f"Backup saved to {dest}", "ok")
    return redirect(request.referrer or url_for("main.home"))
