"""Read the spreadsheet and write review CSVs to migration/ - changes nothing else.

Usage: python scripts/analyse_xlsx.py ["SourceData/Product Costs.xlsx"] [migration]

Outputs:
  ingredient_aliases.csv  every raw ingredient name -> proposed clean name + unit  (REVIEW THIS)
  supplier_aliases.csv    every raw supplier -> proposed supplier (+ brand note)  (REVIEW THIS)
  recipe_blocks.csv       each recipe found, its yield and which Order products use it
  recipes_review.csv      every recipe line with parsed quantities and price checks
  order_products.csv      each Order-tab product and the recipe blocks it draws from

Reviewed copies of the two alias files live in migration/reviewed/ and are never overwritten.
"""
import csv
import os
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.naming import (  # noqa: E402
    best_match,
    best_supplier_match,
    display,
    guess_unit,
    matching_key,
    supplier_key,
)
from scripts.migration_spec import LINE_QTY_FIXES  # noqa: E402
from scripts.xlsx_parse import (  # noqa: E402
    Workbook,
    parse_lists,
    parse_order,
    parse_prices,
    parse_recipes,
)

DEFAULT_XLSX = os.path.join(ROOT, "SourceData", "Product Costs.xlsx")
PRICE_FLAG_PCT = 15  # flag recipe-line prices this far outside the Prices-tab range

# First migration covers just these; widen later by adding sheets / title patterns.
SCOPE_SHEETS = {"Doughnuts", "Fillings", "Brownies"}
SCOPE_TITLES = {"Cakes": re.compile(r"bakewell tart|apple cake|date slice", re.I)}


def in_scope(block):
    if block.sheet in SCOPE_SHEETS:
        return True
    pat = SCOPE_TITLES.get(block.sheet)
    return bool(pat and pat.search(block.title))


class Pool:
    """Canonical names built up as we go; first spelling seen wins as display name."""

    def __init__(self, key_fn, match_fn):
        self.by_key = {}
        self.key_fn, self.match_fn = key_fn, match_fn

    def match(self, raw):
        return self.match_fn(raw, self.by_key)

    def resolve(self, raw):
        match, score = self.match(raw)
        if match:
            return match, score
        name = display(raw) if self.key_fn is matching_key else raw.strip()
        self.by_key[self.key_fn(raw)] = name
        return name, 0


def split_supplier(raw, pool):
    """'Sainsburys \\ Dove Farm' -> ('Sainsburys', 'Dove Farm'); brand-first 'Philadephia\\Costco' is swapped."""
    parts = [p.strip() for p in raw.replace("/", "\\").split("\\") if p.strip()]
    if len(parts) > 1 and not pool.match(parts[0])[0] and pool.match(parts[-1])[0]:
        parts = [parts[-1]] + parts[:-1]
    return parts[0], (" / ".join(parts[1:]) or None)


@dataclass
class Analysis:
    prices: list
    all_blocks: list
    blocks: list  # in scope
    order: list
    order_blocks: dict  # order product name -> [block keys]
    block_users: dict  # block key -> {order product names}
    alias: dict  # raw ingredient -> (name, score)
    occurrences: dict  # raw ingredient -> ["Sheet!row", ...]
    canon_unit: dict  # ingredient name -> unit
    sup_rows: dict  # raw supplier -> (name, brand, score)
    sup_count: Counter
    scope_canon: set = field(default_factory=set)
    scope_sups: set = field(default_factory=set)

    def ingredient_alias_rows(self):
        """Rows of ingredient_aliases.csv, in file order."""
        return sorted(
            (
                [raw, name, self.canon_unit[name], score or "new", len(self.occurrences[raw]),
                 " ".join(self.occurrences[raw][:4])]
                for raw, (name, score) in self.alias.items()
                if name in self.scope_canon
            ),
            key=lambda r: (r[1].lower(), r[0].lower()),
        )

    def supplier_alias_rows(self):
        """Rows of supplier_aliases.csv, in file order."""
        return sorted(
            (
                [raw, n, brand or "", score or "new", self.sup_count[raw]]
                for raw, (n, brand, score) in self.sup_rows.items()
                if raw in self.scope_sups
            ),
            key=lambda r: (r[1].lower(), r[0].lower()),
        )


def analyse(xlsx=DEFAULT_XLSX):
    wb = Workbook(xlsx)
    list_ings, list_sups = parse_lists(wb)
    prices = parse_prices(wb)
    all_blocks = parse_recipes(wb)
    order = parse_order(wb)

    # ---- Order products -> blocks (uses every block so row ranges don't overlap) ----
    def block_for(sheet, row):
        found = None
        for b in sorted((b for b in all_blocks if b.sheet == sheet), key=lambda b: b.title_row):
            if b.title_row <= row:
                found = b  # last block starting at or above the referenced row
        return found

    block_users = defaultdict(set)
    order_blocks = {}
    for p in order:
        keys = []
        for sheet, _col, row in sorted(p["refs"]):
            b = block_for(sheet, row)
            if b and b.key not in keys:
                keys.append(b.key)
                block_users[b.key].add(p["name"])
        order_blocks[p["name"]] = keys

    blocks = [b for b in all_blocks if in_scope(b)]
    for b in blocks:
        for l in b.lines:
            fix = LINE_QTY_FIXES.get((l.sheet, l.row))
            if fix:
                l.qty, l.qty_note = fix

    # ---- suppliers ----
    sup_pool = Pool(supplier_key, best_supplier_match)
    for s in list_sups:
        sup_pool.resolve(s)
    sup_rows, sup_count = {}, Counter()
    for raw in [p.raw_supplier for p in prices] + [l.raw_supplier for b in blocks for l in b.lines]:
        if not raw:
            continue
        sup_count[raw] += 1
        if raw not in sup_rows:
            head, brand = split_supplier(raw, sup_pool)
            name, score = sup_pool.resolve(head)
            sup_rows[raw] = (name, brand, score, head)
    # display each supplier by its most-used spelling (so 'Sainsburys' beats 'Sainburys')
    head_uses = defaultdict(Counter)
    for raw, (name, _b, _s, head) in sup_rows.items():
        head_uses[name][head] += sup_count[raw]
    best_name = {name: c.most_common(1)[0][0] for name, c in head_uses.items()}
    sup_rows = {raw: (best_name[n], b, s) for raw, (n, b, s, _h) in sup_rows.items()}

    # ---- ingredients ----
    ing_pool = Pool(matching_key, lambda raw, c: best_match(raw, c, 88))
    for n in list_ings:
        ing_pool.resolve(n)
    occurrences, pack_sizes = defaultdict(list), defaultdict(list)
    for p in prices:
        occurrences[p.raw_name].append(f"Prices!{p.row}")
        pack_sizes[p.raw_name].append(p.pack_size)
    for b in blocks:
        for l in b.lines:
            if not l.sub_recipe_ref:
                occurrences[l.raw_name].append(f"{l.sheet}!{l.row}")
                pack_sizes[l.raw_name].append(l.pack_size)
    alias = {raw: ing_pool.resolve(raw) for raw in list(occurrences)}

    canon_sizes = defaultdict(list)
    for raw, (name, _) in alias.items():
        canon_sizes[name] += pack_sizes[raw]
    canon_unit = {name: guess_unit(name, sizes) for name, sizes in canon_sizes.items()}

    a = Analysis(prices, all_blocks, blocks, order, order_blocks, block_users, alias,
                 occurrences, canon_unit, sup_rows, sup_count)
    a.scope_canon = {alias[l.raw_name][0] for b in blocks for l in b.lines if not l.sub_recipe_ref}
    a.scope_sups = {l.raw_supplier for b in blocks for l in b.lines if l.raw_supplier}
    a.scope_sups |= {p.raw_supplier for p in prices if p.raw_supplier and alias[p.raw_name][0] in a.scope_canon}
    return a


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:  # BOM so Excel shows £ etc.
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def _r(v, nd=2):
    return "" if v is None else round(v, nd)


def _g(v):
    return "" if v is None else f"{v:g}"


def write_reports(a, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    write_csv(os.path.join(out_dir, "ingredient_aliases.csv"),
              ["raw_name", "ingredient", "unit", "match_score", "uses", "examples"], a.ingredient_alias_rows())
    write_csv(os.path.join(out_dir, "supplier_aliases.csv"),
              ["raw_supplier", "supplier", "brand_note", "match_score", "uses"], a.supplier_alias_rows())

    scope_keys = {b.key for b in a.blocks}
    order_rows = []
    for p in a.order:
        keys = a.order_blocks[p["name"]]
        if keys and not all(k in scope_keys for k in keys):
            continue  # product draws on recipes outside this migration's scope
        order_rows.append([p["name"], p["row"], " + ".join(keys) or "(no formulas found)"])
    write_csv(os.path.join(out_dir, "order_products.csv"), ["order_product", "order_row", "recipe_blocks"], order_rows)

    price_range = defaultdict(list)
    for p in a.prices:
        if p.cost_per_unit:
            price_range[a.alias[p.raw_name][0]].append(p.cost_per_unit)
    sup_map = {raw: v[0] for raw, v in a.sup_rows.items()}

    block_rows, line_rows, flagged = [], [], 0
    for b in a.blocks:
        block_rows.append([
            b.key, b.sheet, b.title, f"{b.first_row}-{b.total_row or b.last_row}", len(b.lines),
            _r(b.sheet_batch_cost), _g(b.yield_qty), b.yield_label or "", _r(b.sheet_unit_cost),
            "; ".join(sorted(a.block_users.get(b.key, []))), "; ".join(b.notes),
        ])
        for l in b.lines:
            ing = f"[sub-recipe {l.sub_recipe_ref}]" if l.sub_recipe_ref else a.alias[l.raw_name][0]
            cpu = l.cost_per_unit
            rng = price_range.get(ing, [])
            flag = ""
            if l.sub_recipe_ref:
                pass
            elif cpu is None:
                flag = "no price on this line"
            elif not rng:
                flag = "not on Prices tab"
            elif cpu < min(rng) * (1 - PRICE_FLAG_PCT / 100) or cpu > max(rng) * (1 + PRICE_FLAG_PCT / 100):
                flag = f"outside Prices tab range by >{PRICE_FLAG_PCT}%"
            flagged += bool(flag)
            line_rows.append([
                b.key, b.title, l.row, l.raw_name, ing, sup_map.get(l.raw_supplier, ""),
                _r(l.pack_price), _g(l.pack_size), l.pack_size_raw if l.pack_size is None else "",
                _g(l.qty), l.qty_note, _r(cpu, 5),
                _r(min(rng), 5) if rng else "", _r(max(rng), 5) if rng else "", flag,
            ])

    write_csv(os.path.join(out_dir, "recipe_blocks.csv"),
              ["block", "sheet", "title", "rows", "lines", "sheet_batch_cost", "yield_qty", "yield_label",
               "sheet_unit_cost", "used_by_order_products", "notes"], block_rows)
    write_csv(os.path.join(out_dir, "recipes_review.csv"),
              ["block", "recipe", "row", "raw_name", "ingredient", "supplier", "pack_price", "pack_size",
               "unparsed_pack_size", "qty", "qty_note", "cost_per_unit", "prices_tab_min", "prices_tab_max", "flag"],
              line_rows)

    print(f"Scope: {', '.join(sorted(SCOPE_SHEETS))} + Cakes trays (Bakewell, Apple Cake, Date Slice)")
    print(f"Prices tab rows:        {len(a.prices)}")
    print(f"Recipe blocks in scope: {len(a.blocks)} of {len(a.all_blocks)}  (lines: {sum(len(b.lines) for b in a.blocks)})")
    print(f"  without a yield:      {sum(1 for b in a.blocks if b.yield_qty is None)}")
    print(f"Ingredients:            {len(a.ingredient_alias_rows())} spellings -> {len(a.scope_canon)} proposed")
    print(f"Suppliers:              {len(a.scope_sups)} spellings -> {len({sup_map[s] for s in a.scope_sups})} proposed")
    print(f"Order products in scope: {len(order_rows)}")
    print(f"Lines flagged:          {flagged}")
    print(f"CSV files written to {out_dir}")


if __name__ == "__main__":
    args = sys.argv[1:]
    write_reports(
        analyse(args[0] if args else DEFAULT_XLSX),
        args[1] if len(args) > 1 else os.path.join(ROOT, "migration"),
    )
