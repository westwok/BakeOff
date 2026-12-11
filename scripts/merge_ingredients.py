"""Merge one ingredient into another in bakeoff.db, keeping all prices and history.

Usage: python scripts/merge_ingredients.py "From Name" "Into Name"

- Recipe lines using "From" switch to "Into".
- "From"'s supplier prices (and their history) move to "Into".
- "Into" keeps its own chosen price for costing.
- "From" is remembered as an alias of "Into", then deleted.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from app.models import Ingredient, IngredientAlias, RecipeLine, db  # noqa: E402


def merge(src_name, dst_name):
    src = Ingredient.query.filter_by(name=src_name).first()
    dst = Ingredient.query.filter_by(name=dst_name).first()
    if src is None or dst is None:
        sys.exit(f"Not found: {src_name if src is None else dst_name}")
    if src.id == dst.id:
        sys.exit("Those are the same ingredient.")
    if src.unit != dst.unit:
        sys.exit(f"Units differ ({src.unit} vs {dst.unit}) - fix one first.")

    lines = RecipeLine.query.filter_by(ingredient_id=src.id).all()
    aliases = IngredientAlias.query.filter_by(ingredient_id=src.id).all()
    moved = list(src.products)
    has_alias = IngredientAlias.query.filter(db.func.lower(IngredientAlias.alias) == src.name.lower()).first()

    # re-point rows by id so the delete-orphan cascade never sees the prices as orphans
    src.preferred_product = None
    db.session.flush()
    for line in lines:
        line.ingredient_id = dst.id
    for p in moved:
        p.ingredient_id = dst.id
    for al in aliases:
        al.ingredient_id = dst.id
    if not has_alias:
        db.session.add(IngredientAlias(alias=src.name, ingredient_id=dst.id))
    db.session.flush()
    db.session.expire_all()

    db.session.delete(db.session.get(Ingredient, src.id))
    db.session.commit()
    dst = db.session.get(Ingredient, dst.id)
    print(f"Merged '{src_name}' into '{dst_name}': {len(lines)} recipe lines, {len(moved)} supplier prices moved.")
    p = dst.active_product
    print(f"'{dst_name}' is costed at £{p.pack_price:.2f} per {p.pack_size:g}{dst.unit}"
          f" ({p.supplier.name if p.supplier else 'no supplier'}).")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with create_app().app_context():
        merge(sys.argv[1], sys.argv[2])
