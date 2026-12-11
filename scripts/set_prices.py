"""Set the selling price for every sellable recipe in a category.

Usage: python scripts/set_prices.py "Doughnuts" 1.35
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from app.costing import unit_cost  # noqa: E402
from app.models import Recipe, db  # noqa: E402


def set_prices(category, price):
    recipes = Recipe.query.filter_by(category=category, sellable=True).order_by(Recipe.name).all()
    if not recipes:
        sys.exit(f"No sellable recipes in category '{category}'.")
    for r in recipes:
        old = r.selling_price
        r.selling_price = price
        cost, _ = unit_cost(r)
        flag = "  <-- BELOW COST" if price < cost else ""
        was = f"£{old:.2f}" if old is not None else "none"
        print(f"{r.name:34} was {was:>6}  now £{price:.2f}  cost £{cost:.2f}  margin £{price - cost:.2f}{flag}")
    db.session.commit()
    print(f"Updated {len(recipes)} recipes.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with create_app().app_context():
        set_prices(sys.argv[1], float(sys.argv[2]))
