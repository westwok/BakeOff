"""Costing engine: rolls ingredient quantities and costs up through nested recipes.

A recipe line holds either an ingredient quantity (in base unit) or a number of
yield-units of a sub-recipe. Everything is scaled per yield unit of the parent.
"""
import math
from collections import defaultdict
from dataclasses import dataclass, field


class RecipeCycleError(ValueError):
    pass


@dataclass
class CostBreakdown:
    batch_cost: float = 0.0
    missing_prices: set = field(default_factory=set)  # ingredient names without a price

    @property
    def complete(self):
        return not self.missing_prices


def ingredient_requirements(recipe, units, _stack=None):
    """Return {Ingredient: base-unit quantity} needed to make `units` yield-units of recipe."""
    _stack = _stack or ()
    if recipe.id in _stack:
        raise RecipeCycleError(f"Recipe '{recipe.name}' contains itself")
    _stack = _stack + (recipe.id,)

    scale = units / recipe.yield_qty
    totals = defaultdict(float)
    for line in recipe.lines:
        if line.ingredient is not None:
            totals[line.ingredient] += line.quantity * scale
        else:
            sub = ingredient_requirements(line.sub_recipe, line.quantity * scale, _stack)
            for ing, qty in sub.items():
                totals[ing] += qty
    return dict(totals)


def batch_cost(recipe):
    """Cost of one full batch (yield_qty units) of the recipe."""
    result = CostBreakdown()
    for ing, qty in ingredient_requirements(recipe, recipe.yield_qty).items():
        cpu = ing.cost_per_unit
        if cpu is None:
            result.missing_prices.add(ing.name)
        else:
            result.batch_cost += qty * cpu
    return result


def unit_cost(recipe):
    """Cost per yield unit (e.g. per doughnut, per slice)."""
    b = batch_cost(recipe)
    return b.batch_cost / recipe.yield_qty, b


def margin(recipe):
    """(margin GBP per unit, margin % of selling price) or (None, None) if unpriced."""
    cost, _ = unit_cost(recipe)
    if not recipe.selling_price:
        return None, None
    m = recipe.selling_price - cost
    return m, m / recipe.selling_price * 100


def packs_needed(quantity, pack_size):
    """Whole packs required, tolerating float noise (e.g. 1000.0000001 g of a 1000 g bag)."""
    if not pack_size:
        return None
    return math.ceil(round(quantity / pack_size, 6))


@dataclass
class ShoppingLine:
    ingredient: object
    quantity: float
    product: object  # SupplierProduct or None
    packs: int | None
    cost_of_packs: float | None

    @property
    def supplier_name(self):
        if self.product is not None and self.product.supplier is not None:
            return self.product.supplier.name
        return "No supplier"


def shopping_list(order):
    """order: iterable of (Recipe, units). Returns {supplier name: [ShoppingLine]} sorted."""
    totals = defaultdict(float)
    for recipe, units in order:
        if units:
            for ing, qty in ingredient_requirements(recipe, units).items():
                totals[ing] += qty

    grouped = defaultdict(list)
    for ing, qty in totals.items():
        product = ing.active_product
        packs = packs_needed(qty, product.pack_size) if product else None
        cost = packs * product.pack_price if packs is not None else None
        line = ShoppingLine(ing, qty, product, packs, cost)
        grouped[line.supplier_name].append(line)

    return {
        s: sorted(lines, key=lambda l: l.ingredient.name.lower())
        for s, lines in sorted(grouped.items(), key=lambda kv: kv[0].lower())
    }


def format_money(value):
    return f"£{value:,.2f}"


def _fmt_qty(q):
    return str(int(q)) if float(q).is_integer() else f"{q:g}"


def email_body(bake_date, items, notes=None, recipient=None):
    """Plain-text charge summary for one recipient (the village hall cafe by default).

    items: iterable of (name, quantity, unit_price). Uses selling prices only - never costs.
    """
    who = recipient or "the village hall cafe"
    lines = [f"Baking for {who} - {bake_date:%A %d %B %Y}", ""]
    total = 0.0
    for name, qty, price in items:
        if not qty:
            continue
        line_total = qty * price
        total += line_total
        lines.append(f"{_fmt_qty(qty)} x {name} @ {format_money(price)} = {format_money(line_total)}")
    lines += ["", f"Total: {format_money(total)}"]
    if notes:
        lines += ["", notes]
    return "\n".join(lines)
