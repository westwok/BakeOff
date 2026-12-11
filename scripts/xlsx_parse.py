"""Tolerant parser for the recipe tabs of 'Product Costs.xlsx'.

Each recipe tab holds several blocks laid out roughly as:

    <Title>                      (own row, or in column A of the header row)
    Ingredients | Supplier | Cost per pack | Qty in pack | Recipe qty | Cost
    <ingredient rows...>
    (blank) ... =SUM(F..)        batch total
    Units / Qty / Slices | 12    yield
    Cost per item | =F/12        sheet unit cost

Nothing here writes to a database - it just returns plain dataclasses.
"""
import re
from dataclasses import dataclass, field

import openpyxl
from openpyxl.utils import column_index_from_string

NON_RECIPE_SHEETS = {"Lists", "Prices", "Order"}

LABEL_RE = re.compile(
    r"^\s*(qty|units?|slices|number of units|makes|cost per|cost each|doughnuts made|total weight|"
    r"weight per|tin size|grams per|\d+g (baked )?loafs|loafs?|tarts?|pies?|recipe qty|"
    r"mince (grams|cost)|pastry (units|cost)|complete pie|approx|slice price)\b",
    re.I,
)
YIELD_LABEL_RE = re.compile(
    r"(qty|units|slices|number of units|makes|made|loafs?|tarts?|pies?|items)", re.I
)
HEADER_RE = re.compile(r"supplier", re.I)

QTY_RE = re.compile(r"^\s*([\d.]+)\s*(kg|g|ml|l|litre|litres|ltr)?\s*$", re.I)
UNIT_FACTORS = {None: 1, "g": 1, "ml": 1, "kg": 1000, "l": 1000, "litre": 1000, "litres": 1000, "ltr": 1000}

# cost formula like  SUM(C69/D69*(E69/I1))  -> quantity is a weight converted to a count
EGG_WEIGHT_RE = re.compile(r"\*\s*\(\s*E\d+\s*/\s*\$?([A-Z]+)\$?(\d+)\s*\)", re.I)
# a whole-cell reference like  =SUM(F10)  or  =F10  -> sub-recipe "As Above"
SUBREF_RE = re.compile(r"^=\s*(?:SUM\()?\s*\$?([A-Z]+)\$?(\d+)\s*\)?\s*$", re.I)


def parse_qty(value):
    """Return a float from 12, '300g', '5kg', '4 litre', '1000ml'; None if unparseable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = QTY_RE.match(str(value))
    if not m:
        return None
    unit = m.group(2).lower() if m.group(2) else None
    return float(m.group(1)) * UNIT_FACTORS[unit]


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _text(v):
    return v.strip() if isinstance(v, str) and v.strip() else None


@dataclass
class Line:
    sheet: str
    row: int
    raw_name: str
    raw_supplier: str | None
    pack_price: float | None
    pack_size_raw: object
    pack_size: float | None
    qty_raw: object
    qty: float | None
    qty_note: str = ""
    sheet_line_cost: float | None = None
    sub_recipe_ref: str | None = None  # "Sheet!row" of the referenced block title

    @property
    def cost_per_unit(self):
        if self.pack_price is None or not self.pack_size:
            return None
        return self.pack_price / self.pack_size


@dataclass
class Block:
    sheet: str
    title: str
    title_row: int
    lines: list = field(default_factory=list)
    total_row: int | None = None
    sheet_batch_cost: float | None = None
    yield_label: str | None = None
    yield_qty: float | None = None
    sheet_unit_cost: float | None = None
    unit_cost_label: str | None = None
    cost_col: str | None = None  # column holding line costs (F, or G on Brownies)
    notes: list = field(default_factory=list)

    @property
    def first_row(self):
        return self.lines[0].row if self.lines else self.title_row

    @property
    def last_row(self):
        return self.lines[-1].row if self.lines else self.title_row

    @property
    def key(self):
        return f"{self.sheet}!{self.title_row}"


class Workbook:
    def __init__(self, path):
        self.values = openpyxl.load_workbook(path, data_only=True)
        self.formulas = openpyxl.load_workbook(path, data_only=False)

    def sheet_names(self):
        return [ws.title for ws in self.values.worksheets]

    def v(self, sheet, ref):
        return self.values[sheet][ref].value

    def f(self, sheet, ref):
        val = self.formulas[sheet][ref].value
        return val if isinstance(val, str) and val.startswith("=") else None


def _row_values(ws, r, max_col=10):
    return [ws.cell(row=r, column=c).value for c in range(1, max_col + 1)]


def _cost_col(wb, sheet, r):
    """Find the cell on row r whose formula multiplies C/D by E (the line cost)."""
    for col in "FG":
        f = wb.f(sheet, f"{col}{r}")
        if f and re.search(rf"C{r}\s*/\s*D{r}", f, re.I):
            return col
    return None


def parse_sheet(wb, sheet):
    ws = wb.values[sheet]
    blocks = []
    current = None
    pending_title = None
    pending_title_row = None
    title_by_total_cell = {}  # "F10" -> block key, to resolve "As Above" references

    def close():
        nonlocal current
        if current and current.lines:
            blocks.append(current)
        current = None

    def new_block(r):
        nonlocal pending_title, pending_title_row
        b = Block(sheet, pending_title or f"{sheet} block {r}", pending_title_row or r)
        pending_title = pending_title_row = None
        return b

    for r in range(1, ws.max_row + 1):
        A, B, C, D, E, F, G, H, I, J = _row_values(ws, r)
        a = _text(A)

        # header row: "Fillings | Supplier\Brand | ...", title may be in A
        if _text(B) and HEADER_RE.search(B):
            close()
            own_title = a and not re.match(r"^(fillings|ingredients?|ingriedients)$", a, re.I)
            current = new_block(r)
            if own_title:
                current.title, current.title_row = a, r
            continue

        is_label = a and LABEL_RE.match(a)
        qty = parse_qty(E)

        # ingredient line: name in A and a usable recipe quantity in E
        if a and not is_label and qty is not None:
            if current is None:
                current = new_block(r)
            elif current.total_row is not None:
                # new ingredients after a total without a header: treat as a new block
                close()
                current = new_block(r)

            line = Line(
                sheet=sheet,
                row=r,
                raw_name=a,
                raw_supplier=_text(B),
                pack_price=float(C) if _is_num(C) else None,
                pack_size_raw=D,
                pack_size=parse_qty(D),
                qty_raw=E,
                qty=qty,
            )
            col = _cost_col(wb, sheet, r)
            if col and not current.cost_col:
                current.cost_col = col
            cost_cell = f"{col or current.cost_col or 'F'}{r}"
            cv = wb.v(sheet, cost_cell)
            line.sheet_line_cost = float(cv) if _is_num(cv) else None
            formula = wb.f(sheet, cost_cell) or ""

            m = EGG_WEIGHT_RE.search(formula)
            if m:
                ref = f"{m.group(1)}{m.group(2)}"
                per = wb.v(sheet, ref)
                if _is_num(per) and per:
                    line.qty_note = f"{qty:g}g by weight / {per:g}g each"
                    line.qty = qty / per

            m = SUBREF_RE.match(formula)
            if m and line.pack_price is None:
                line.sub_recipe_ref = title_by_total_cell.get(f"{m.group(1)}{m.group(2)}")
                line.qty_note = (line.qty_note + " sub-recipe").strip()

            current.lines.append(line)
            continue

        # total row: SUM over the line costs
        if current and current.lines and current.total_row is None:
            cols = [current.cost_col] if current.cost_col else ["F", "G"]
            for col in cols:
                val = F if col == "F" else G
                f = wb.f(sheet, f"{col}{r}")
                if f and re.match(r"^=\s*SUM\(\s*\$?[FG]\$?\d+\s*:\s*\$?[FG]\$?\d+\s*\)\s*$", f, re.I):
                    current.total_row = r
                    current.sheet_batch_cost = float(val) if _is_num(val) else None
                    title_by_total_cell[f"{col}{r}"] = current.key
                    break
            if current.total_row == r:
                continue

        # label/value pairs after the lines: yield and unit cost
        if current and current.lines:
            cells = [A, B, C, D, E, F]
            found = False
            for i in range(len(cells) - 1):
                lab = _text(cells[i])
                if not lab:
                    continue
                # value is the next non-empty cell within two columns (e.g. A14 label, C14 value)
                val = next((v for v in cells[i + 1 : i + 3] if v is not None), None)
                if re.match(r"^\s*cost per (?!100g|kilo|tray|20)", lab, re.I) or re.match(r"^\s*cost each", lab, re.I):
                    if _is_num(val) and current.sheet_unit_cost is None:
                        current.sheet_unit_cost = float(val)
                        current.unit_cost_label = lab
                        found = True
                elif YIELD_LABEL_RE.search(lab) and not re.search(r"cost|weight|grams|%", lab, re.I):
                    q = parse_qty(val)
                    if q and current.yield_qty is None:
                        current.yield_qty = q
                        current.yield_label = lab
                        found = True
            if found or is_label:
                continue

        # anything else with text only in A is a candidate title for the next block
        if a and not is_label and C is None and E is None:
            if current and current.lines:
                close()
            pending_title, pending_title_row = a, r

    close()

    for b in blocks:
        # infer yield from sheet totals when no label was found
        if b.yield_qty is None and b.sheet_batch_cost and b.sheet_unit_cost:
            guess = b.sheet_batch_cost / b.sheet_unit_cost
            if abs(guess - round(guess)) < 0.02:
                b.yield_qty = float(round(guess))
                b.yield_label = "inferred from total / unit cost"
        if b.yield_qty is None and re.search(r"\btray\b", b.title, re.I):
            b.yield_qty = 1.0
            b.yield_label = "whole tray (assumed)"
        if b.yield_qty is None:
            b.notes.append("yield not found")
    return blocks


def parse_recipes(wb):
    out = []
    for name in wb.sheet_names():
        if name in NON_RECIPE_SHEETS:
            continue
        out.extend(parse_sheet(wb, name))
    return out


@dataclass
class PriceRow:
    row: int
    raw_name: str
    raw_supplier: str | None
    notes: str | None
    price: float | None
    pack_size: float | None
    primary: bool
    last_updated: object
    last_price: float | None

    @property
    def cost_per_unit(self):
        if self.price is None or not self.pack_size:
            return None
        return self.price / self.pack_size


def parse_prices(wb):
    ws = wb.values["Prices"]
    rows = []
    for r in range(2, ws.max_row + 1):
        A, B, C, D, E, F, G, H, I, _ = _row_values(ws, r)
        if not _text(A):
            continue
        rows.append(
            PriceRow(
                row=r,
                raw_name=_text(A),
                raw_supplier=_text(B),
                notes=_text(C) if isinstance(C, str) else (str(C) if C is not None else None),
                price=float(D) if _is_num(D) else None,
                pack_size=parse_qty(E),
                primary=bool(G),
                last_updated=H,
                last_price=float(I) if _is_num(I) else None,
            )
        )
    return rows


def parse_lists(wb):
    """Return (ingredient names, supplier names) from the Lists tab."""
    ws = wb.values["Lists"]
    ings, sups = [], []
    for r in range(2, ws.max_row + 1):
        a, c = _text(ws.cell(r, 1).value), _text(ws.cell(r, 3).value)
        if a:
            ings.append(a)
        if c:
            sups.append(c)
    return ings, sups


ORDER_REF_RE = re.compile(r"(\w+)!\$?([A-Z]+)\$?(\d+)")


def parse_order(wb):
    """Return [{name, row, refs: [(sheet, col, row)]}] for each product row on the Order tab.

    Product rows are in column A with quantity in B; ingredient formulas live in the
    product's column, which we find from row 1 headers matching the product name.
    """
    ws_v = wb.values["Order"]
    ws_f = wb.formulas["Order"]
    products = []
    for r in range(3, ws_v.max_row + 1):
        name = _text(ws_v.cell(r, 1).value)
        if name:
            products.append({"name": name, "row": r, "refs": set()})
    by_row = {p["row"]: p for p in products}

    # every formula in product columns references $B$<row> (qty) plus recipe cells
    for col in range(10, ws_f.max_column + 1):
        for r in range(2, ws_f.max_row + 1):
            f = ws_f.cell(r, col).value
            if not (isinstance(f, str) and f.startswith("=")):
                continue
            # quantity cells are on the Order sheet itself, so skip refs like Brioche!B11
            qty_rows = {int(m) for m in re.findall(r"(?<![!\w$])\$?B\$?(\d+)", f)}
            refs = {(s, c, int(rr)) for s, c, rr in ORDER_REF_RE.findall(f)}
            for qr in qty_rows:
                if qr in by_row:
                    by_row[qr]["refs"] |= refs
    return products
