# BakeOff

A small app on this PC that replaces `SourceData/Product Costs.xlsx` for planning bakes, costing items and charging the people you bake for.

## Start it
Double-click **`BakeOff.bat`**. It opens http://localhost:5000 in your browser. Close the black window to stop it.
(The first run sets itself up, which takes a minute.)

## Pages
- **Plan a bake**: enter how many of each item for each recipient, one column per recipient. "Work it out" gives:
  - a breakdown by recipient: cost for everyone, plus charge and margin for charged recipients
  - an **email for each charged recipient**, with a Copy button, listing only their items at selling price
  - a shopping list for the whole bake, grouped by shop and rounded up to whole packs

  "Save bake" keeps a record with the prices used. Print gives a compact single A4 sheet.
- **Recipients**: who you bake for, e.g. a cafe, Me, Prep Fayre, Web Orders. Tick **Charge** for recipients you charge; the others are just costed. You can also rename, add, hide or reorder them.
- **Past bakes**: earlier bakes, broken down by recipient. You can reopen one to copy the emails again or reuse its quantities.
- **Recipes**: cost, selling price and margin for each item. Doughnuts are built from *Doughnut Dough* + a *filling*, so changing a filling updates every doughnut that uses it.
- **Ingredients & prices**: one place for every price. Type a new price and press Enter. Old prices are kept in the price history. Prices not checked for 6 months show in amber.
- **Back up** (top right): copies the database into `backups/`.

All data lives in `bakeoff.db`. The spreadsheet is never changed.

## Re-importing from the spreadsheet
This **replaces** `bakeoff.db`, so only do it before you start using the app for real:

```
.venv\Scripts\python.exe scripts\import_xlsx.py --replace
.venv\Scripts\python.exe scripts\verify_costs.py
```

- `migration/reviewed/` holds your reviewed ingredient and supplier name lists used by the import.
- `migration/verify_report.txt` compares the app with the spreadsheet.
- `scripts/migration_spec.py` says which spreadsheet blocks become which recipes. Currently that's doughnuts, fillings, brownies, and the Bakewell, Date Slice and Apple Cake trays.

## Tests
```
.venv\Scripts\python.exe -m pytest -q tests
```
