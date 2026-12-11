"""Compare the imported app data against the spreadsheet.

Usage: python scripts/verify_costs.py      (writes migration/verify_report.txt)

1. Parse check   - each recipe's line costs (using the spreadsheet's own line prices) must
                   add up to the sheet's batch total. Proves quantities were read correctly.
2. Cost change   - app batch cost (Prices-tab prices) vs the sheet's batch total.
3. Order check   - the quantities currently on the Order tab, run through the app's shopping
                   list, compared ingredient by ingredient with the Order tab's totals (column I).
"""
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from app.costing import batch_cost, shopping_list  # noqa: E402
from app.models import Ingredient, IngredientAlias, Recipe  # noqa: E402
from app.naming import matching_key  # noqa: E402
from scripts import migration_spec as spec  # noqa: E402
from scripts.analyse_xlsx import DEFAULT_XLSX, analyse  # noqa: E402
from scripts.xlsx_parse import Workbook  # noqa: E402

TOL = 0.01


def block_names():
    names = {k: v[0] for k, v in spec.BASE.items()}
    names.update({k: v[0] for k, v in spec.TRAYS.items()})
    return names


def main(xlsx=DEFAULT_XLSX):
    a = analyse(xlsx)
    names = block_names()
    problems = 0

    print("1. PARSE CHECK (sheet line prices vs sheet batch total)")
    for b in a.blocks:
        own = sum(l.cost_per_unit * l.qty for l in b.lines if l.cost_per_unit and l.qty)
        sheet = b.sheet_batch_cost
        if sheet is None:
            print(f"   ?  {b.key:14} {b.title}: no batch total on sheet")
            continue
        ok = abs(own - sheet) <= max(0.01, TOL * sheet)
        problems += not ok
        if not ok:
            print(f"   X  {b.key:14} {b.title}: parsed £{own:.2f} vs sheet £{sheet:.2f}")
    print(f"   {len(a.blocks)} recipes checked, {problems} mismatches\n")

    app = create_app()
    with app.app_context():
        print("2. COST CHANGE (app, using Prices tab) vs spreadsheet batch cost")
        print(f"   {'recipe':45} {'sheet':>8} {'app':>8} {'change':>8}")
        for b in a.blocks:
            r = Recipe.query.filter_by(name=names.get(b.key)).first()
            if r is None or b.sheet_batch_cost is None:
                continue
            bc = batch_cost(r)
            change = (bc.batch_cost - b.sheet_batch_cost) / b.sheet_batch_cost * 100 if b.sheet_batch_cost else 0
            missing = f"  (no price: {', '.join(sorted(bc.missing_prices))})" if bc.missing_prices else ""
            print(f"   {r.name[:45]:45} £{b.sheet_batch_cost:7.2f} £{bc.batch_cost:7.2f} {change:+7.1f}%{missing}")

        print("\n   PRICES TO CHECK - the app's price differs by >15% from what your recipe sheets use")
        lookup_ing = {i.name: i for i in Ingredient.query.all()}
        alias_to = {al.alias.lower(): al.ingredient.name for al in IngredientAlias.query.all()}
        seen = defaultdict(set)
        for b in a.blocks:
            for l in b.lines:
                if not l.cost_per_unit:
                    continue
                name = alias_to.get(l.raw_name.strip().lower(), l.raw_name.strip())
                ing = lookup_ing.get(name) or next(
                    (i for n, i in lookup_ing.items() if n.lower() == name.lower()), None)
                if ing is None or not ing.cost_per_unit:
                    continue
                if abs(l.cost_per_unit - ing.cost_per_unit) > 0.15 * ing.cost_per_unit:
                    seen[ing.name].add((l.raw_supplier or "?", l.pack_price, l.pack_size_raw))
        for name in sorted(seen):
            p = lookup_ing[name].active_product
            sup = p.supplier.name if p.supplier else "?"
            sheet = "; ".join(f"£{pr:g}/{sz} {s}" for s, pr, sz in sorted(seen[name], key=str))
            print(f"   {name[:28]:28} app: £{p.pack_price:g}/{p.pack_size:g} {sup} | recipes: {sheet}")

        print("\n3. ORDER CHECK (current Order tab quantities)")
        ws = Workbook(xlsx).values["Order"]
        order = []
        dough_qty = 0
        for p in a.order:
            qty = ws.cell(p["row"], 2).value
            if not isinstance(qty, (int, float)) or not qty:
                continue
            if p["name"] == spec.ORDER_DOUGH_ROW_NAME:
                dough_qty = qty
                continue
            prod = spec.ORDER_TO_PRODUCT.get(p["name"])
            if prod is None:
                print(f"   (skipping '{p['name']}' x{qty:g}: not in this migration)")
                continue
            order.append((Recipe.query.filter_by(name=prod).one(), qty))
            print(f"   {qty:g} x {prod}")
        doughnuts = sum(q for r, q in order if r.category == "Doughnuts")
        if dough_qty != doughnuts:
            print(f"   NOTE: Order tab makes dough for {dough_qty:g} doughnuts but fillings add up to {doughnuts:g}")

        app_totals = {}
        for lines in shopping_list(order).values():
            for l in lines:
                app_totals[l.ingredient.name] = l.quantity

        # Order tab: column H ingredient name, column I total
        lookup = {matching_key(i.name): i.name for i in Ingredient.query.all()}
        lookup.update({matching_key(al.alias): al.ingredient.name for al in IngredientAlias.query.all()})
        sheet_totals = defaultdict(float)
        unknown = []
        for r in range(2, ws.max_row + 1):
            h, i = ws.cell(r, 8).value, ws.cell(r, 9).value
            if not isinstance(h, str) or not isinstance(i, (int, float)) or not i:
                continue
            name = lookup.get(matching_key(h))
            if name:
                sheet_totals[name] += i
            else:
                unknown.append(f"{h.strip()} ({i:g})")

        bad = 0
        print(f"\n   {'ingredient':32} {'order tab':>10} {'app':>10}")
        for name in sorted(set(sheet_totals) | set(app_totals)):
            s, ap = sheet_totals.get(name, 0), app_totals.get(name, 0)
            ok = abs(s - ap) <= max(0.5, TOL * max(s, ap))
            bad += not ok
            print(f"   {'  ' if ok else 'X '}{name[:30]:30} {s:10.1f} {ap:10.1f}")
        if unknown:
            print(f"   Order-tab ingredients not in this migration: {', '.join(unknown)}")
        print(f"   {bad} ingredient totals differ")


if __name__ == "__main__":
    report = os.path.join(ROOT, "migration", "verify_report.txt")
    with open(report, "w", encoding="utf-8-sig") as fh:
        sys.stdout = fh
        main()
    sys.stdout = sys.__stdout__
    print(f"Report written to {report}")
