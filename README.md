# BakeOff

A small app on this PC that replaces `SourceData/Product Costs.xlsx` for planning bakes, costing items and charging the village hall.

## Start it
Double-click **`BakeOff.bat`**. It opens http://localhost:5000 in your browser. Close the black window to stop it.
(The first run sets itself up, which takes a minute.)

## Pages
- **Plan a bake**: enter how many of each item. "Work it out" gives the charge, cost and margin, a shopping list grouped by shop (rounded up to whole packs), and the **email text for the hall** with a Copy button. "Save bake" keeps a record with the prices used.
  There's a quantity column per recipient (Hall cafe, Me, Other…). Recipients with **Charge** ticked are charged at selling price and each get their own email. The others are just costed. Results (and Past bakes) are broken down by recipient, and the shopping list covers everyone.
- **Recipients**: rename, add (e.g. Prep Fayre, Web Orders), hide or reorder the columns on Plan a bake.
- **Past bakes**: earlier bakes. You can reopen one to copy the email again or reuse its quantities.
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
