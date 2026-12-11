"""List price changes made in the app (not from the spreadsheet import), newest first.

Usage: python scripts/price_changes.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from app.models import PriceHistory  # noqa: E402

with create_app().app_context():
    rows = (PriceHistory.query.filter(~PriceHistory.source.like("import%"))
            .order_by(PriceHistory.date.desc(), PriceHistory.id.desc()).all())
    if not rows:
        print("No price changes made in the app yet.")
    for h in rows:
        p = h.product
        sup = p.supplier.name if p.supplier else "-"
        print(f"{h.date}  {p.ingredient.name:28} {sup:20} £{h.price:.2f} for {h.pack_size:g}{p.ingredient.unit}  ({h.source})")
