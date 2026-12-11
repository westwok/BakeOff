"""Dump every sheet of the workbook to text (values and formulas) for inspection.

Usage: python scripts/dump_xlsx.py "SourceData/Product Costs.xlsx" migration/dump
"""
import os
import sys

import openpyxl


def main(path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    wb_v = openpyxl.load_workbook(path, data_only=True)
    wb_f = openpyxl.load_workbook(path, data_only=False)
    for ws in wb_v.worksheets:
        wf = wb_f[ws.title]
        with open(os.path.join(out_dir, f"{ws.title}.txt"), "w", encoding="utf-8") as fh:
            for row in ws.iter_rows():
                cells = []
                for c in row:
                    if c.value is None:
                        continue
                    f = wf[c.coordinate].value
                    txt = repr(c.value) if not isinstance(c.value, str) else c.value
                    if isinstance(f, str) and f.startswith("="):
                        txt += f"  [{f}]"
                    cells.append(f"{c.coordinate}={txt}")
                if cells:
                    fh.write(" | ".join(cells) + "\n")
    print("dumped", len(wb_v.worksheets), "sheets to", out_dir)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
