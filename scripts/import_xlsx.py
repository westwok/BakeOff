"""One-time import of the in-scope recipes into bakeoff.db, using your reviewed alias CSVs.

Usage: python scripts/import_xlsx.py [--replace]

- Ingredient/supplier names come from the SECOND column of migration/reviewed/*.csv.
  Rows are matched back to the original spreadsheet names by their 'examples' (ingredients)
  or by position (suppliers), so edits to the first column don't matter.
- Prices come from the Prices tab. Recipe-line prices are only used for ingredients
  that are not on the Prices tab.
- The spreadsheet is never modified.
"""
import csv
import os
import sys
from collections import Counter, defaultdict
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from app.models import (  # noqa: E402
    Ingredient,
    IngredientAlias,
    PriceHistory,
    Recipe,
    RecipeLine,
    Supplier,
    SupplierProduct,
    db,
)
from scripts import migration_spec as spec  # noqa: E402
from scripts.analyse_xlsx import DEFAULT_XLSX, analyse  # noqa: E402
from scripts.xlsx_parse import Workbook  # noqa: E402

REVIEWED = os.path.join(ROOT, "migration", "reviewed")
DB_PATH = os.path.join(ROOT, "bakeoff.db")


class ReviewMismatch(Exception):
    pass


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def load_ingredient_review(a, path):
    """raw spreadsheet name -> (final ingredient name, unit)."""
    orig = a.ingredient_alias_rows()
    reviewed = read_csv(path)
    by_example = {(r["uses"], r["examples"]): r for r in reviewed}
    out = {}
    for raw, _name, _unit, _score, uses, examples in orig:
        r = by_example.get((str(uses), examples))
        if r is None:
            raise ReviewMismatch(f"Can't find reviewed row for '{raw}' ({examples})")
        out[raw] = (r["ingredient"].strip(), (r["unit"] or "g").strip())

    # same name with different capitals = same ingredient; keep the most-used spelling
    uses = Counter()
    for raw, (name, _) in out.items():
        uses[name] += len(a.occurrences[raw])
    spelling = {}
    for name, _n in uses.most_common():
        spelling.setdefault(name.lower(), name)
    return {raw: (spelling[name.lower()], unit) for raw, (name, unit) in out.items()}


def load_supplier_review(a, path):
    """raw spreadsheet supplier -> (final supplier name, brand note)."""
    orig = a.supplier_alias_rows()
    reviewed = read_csv(path)
    if len(orig) != len(reviewed):
        raise ReviewMismatch(f"supplier_aliases.csv has {len(reviewed)} rows, expected {len(orig)}")
    out = {}
    for o, r in zip(orig, reviewed):
        if str(o[4]) != r["uses"]:
            raise ReviewMismatch(f"supplier rows out of order near '{o[0]}'")
        out[o[0]] = (r["supplier"].strip(), r["brand_note"].strip() or None)
    return out


def tray_prices(xlsx):
    """Selling prices per tray from the Cakes tab price list (L=name, M=loaf, N=tray)."""
    ws = Workbook(xlsx).values["Cakes"]
    prices = {}
    for r in range(1, 30):
        label, tray = ws.cell(r, 12).value, ws.cell(r, 14).value
        if isinstance(label, str) and isinstance(tray, (int, float)):
            prices[label.strip().lower()] = float(tray)
    return prices


def _as_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return None


def run(replace=False, xlsx=DEFAULT_XLSX):
    if os.path.exists(DB_PATH):
        if not replace:
            sys.exit(f"{DB_PATH} already exists - re-run with --replace to rebuild it from the spreadsheet.")
        os.remove(DB_PATH)

    a = analyse(xlsx)
    ing_map = load_ingredient_review(a, os.path.join(REVIEWED, "ingredient_aliases.csv"))
    sup_map = load_supplier_review(a, os.path.join(REVIEWED, "supplier_aliases.csv"))
    today = date.today()
    warnings = []

    app = create_app()
    with app.app_context():
        suppliers = {}

        def supplier(raw):
            if not raw or raw not in sup_map:
                return None, None
            name, brand = sup_map[raw]
            if name not in suppliers:
                suppliers[name] = Supplier(name=name)
                db.session.add(suppliers[name])
            return suppliers[name], brand

        ingredients = {}
        for raw, (name, unit) in ing_map.items():
            if name not in ingredients:
                ingredients[name] = Ingredient(name=name, unit=unit)
                db.session.add(ingredients[name])
            if raw.strip().lower() != name.lower():
                db.session.add(IngredientAlias(alias=raw.strip(), ingredient=ingredients[name]))

        # ---- products from the Prices tab ----
        products_by_ing = defaultdict(list)
        primary = {}
        for p in a.prices:
            if p.raw_name not in ing_map or p.price is None or not p.pack_size:
                continue
            ing = ingredients[ing_map[p.raw_name][0]]
            sup, brand = supplier(p.raw_supplier)
            notes = "; ".join(n for n in [p.notes, brand] if n)
            if p.last_price:
                notes = "; ".join(n for n in [notes, f"previous price £{p.last_price:.2f}"] if n)
            when = _as_date(p.last_updated)  # None if the spreadsheet had no date
            sp = SupplierProduct(ingredient=ing, supplier=sup, notes=notes or None,
                                 pack_size=p.pack_size, pack_price=p.price, last_updated=when)
            sp.history.append(PriceHistory(price=p.price, pack_size=p.pack_size, date=when or today,
                                           source="import" if when else "import, date unknown"))
            db.session.add(sp)
            products_by_ing[ing.name].append(sp)
            if p.primary:
                primary[ing.name] = sp

        # ---- recipe lines: vote for the product actually used; fill gaps from line prices ----
        votes = defaultdict(Counter)
        line_products = {}
        on_prices_tab = {name for name, prods in products_by_ing.items() if prods}
        for b in a.blocks:
            for l in b.lines:
                if l.sub_recipe_ref or l.raw_name not in ing_map:
                    continue
                name = ing_map[l.raw_name][0]
                sup, brand = supplier(l.raw_supplier)
                match = next(
                    (sp for sp in products_by_ing[name]
                     if sp.supplier is sup and l.pack_size and abs(sp.pack_size - l.pack_size) <= 0.01 * sp.pack_size),
                    None,
                )
                if match:
                    votes[name][id(match)] += 1
                    continue
                if name in on_prices_tab:
                    continue  # on the Prices tab: line prices are not imported
                if not l.pack_price or not l.pack_size:
                    continue
                key = (name, sup.name if sup else None, l.pack_size, l.pack_price)
                if key not in line_products:
                    sp = SupplierProduct(ingredient=ingredients[name], supplier=sup, notes=brand,
                                         pack_size=l.pack_size, pack_price=l.pack_price, last_updated=None)
                    sp.history.append(PriceHistory(price=l.pack_price, pack_size=l.pack_size, date=today,
                                                   source="import from recipe, date unknown"))
                    db.session.add(sp)
                    line_products[key] = sp
                    products_by_ing[name].append(sp)
                votes[name][id(line_products[key])] += 1

        for name, ing in ingredients.items():
            prods = products_by_ing[name]
            if not prods and name.lower() == "water":
                sp = SupplierProduct(ingredient=ing, pack_size=1000, pack_price=0, notes="Tap water",
                                     last_updated=today)
                db.session.add(sp)
                prods = [sp]
            if not prods:
                warnings.append(f"No price for ingredient '{name}'")
                continue
            if votes[name]:
                best = votes[name].most_common(1)[0][0]
                ing.preferred_product = next(sp for sp in prods if id(sp) == best)
            elif name in primary:
                ing.preferred_product = primary[name]

        # ---- recipes ----
        recipes = {}
        block_by_key = {b.key: b for b in a.blocks}

        def make_recipe(block, name, category, yield_qty, yield_unit, sellable, notes=None):
            r = Recipe(name=name, category=category, yield_qty=yield_qty, yield_unit=yield_unit,
                       sellable=sellable, notes=notes)
            for pos, l in enumerate(block.lines):
                if l.sub_recipe_ref:
                    warnings.append(f"{name}: sub-recipe line '{l.raw_name}' skipped")
                    continue
                if l.qty is None:
                    continue
                ing = ingredients[ing_map[l.raw_name][0]]
                r.lines.append(RecipeLine(position=pos, ingredient=ing, quantity=l.qty))
            db.session.add(r)
            recipes[block.key] = r
            return r

        for key, (name, unit) in spec.BASE.items():
            b = block_by_key.get(key)
            if b is None:
                warnings.append(f"Block {key} ({name}) not found in spreadsheet")
                continue
            qty = spec.YIELD_OVERRIDES.get(key, b.yield_qty)
            make_recipe(b, name, "Doughnut bases" if key == spec.DOUGH else "Fillings", qty, unit, False,
                        f"Imported from {key} ('{b.title}')")

        tray_price = tray_prices(xlsx)
        for key, (name, sellable, note) in spec.TRAYS.items():
            b = block_by_key.get(key)
            if b is None:
                warnings.append(f"Block {key} ({name}) not found in spreadsheet")
                continue
            category = "Brownies" if key.startswith("Brownies") else "Trays"
            r = make_recipe(b, name, category, 1, "tray", sellable,
                            "; ".join(n for n in [note, f"Imported from {key} ('{b.title}')"] if n))
            label = spec.TRAY_PRICE_LABELS.get(name)
            if label and label.lower() in tray_price:
                r.selling_price = tray_price[label.lower()]

        dough = recipes[spec.DOUGH]
        for name, fillings in spec.DOUGHNUTS.items():
            r = Recipe(name=name, category="Doughnuts", yield_qty=1, yield_unit="doughnut", sellable=True)
            r.lines.append(RecipeLine(position=0, sub_recipe=dough, quantity=1))
            for pos, key in enumerate(fillings, start=1):
                r.lines.append(RecipeLine(position=pos, sub_recipe=recipes[key], quantity=1))
            db.session.add(r)

        db.session.commit()

        print(f"Suppliers:   {Supplier.query.count()}")
        print(f"Ingredients: {Ingredient.query.count()}  (products: {SupplierProduct.query.count()})")
        print(f"Recipes:     {Recipe.query.count()}  (sellable: {Recipe.query.filter_by(sellable=True).count()})")
        unpriced = Recipe.query.filter_by(sellable=True, selling_price=None).count()
        print(f"Sellable recipes still needing a selling price: {unpriced}")
        for w in warnings:
            print("WARNING:", w)


if __name__ == "__main__":
    run(replace="--replace" in sys.argv)
