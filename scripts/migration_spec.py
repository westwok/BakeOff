"""What to create from each spreadsheet block (keyed 'Sheet!title_row').

BASE recipes are building blocks (dough, fillings) - not sold on their own.
TRAYS are sold whole: one recipe batch = one tray, matching how the Order tab counts them.
DOUGHNUTS are sold singly: 1 doughnut's worth of dough + 1 filling's worth of each filling block.
"""

DOUGH = "Doughnuts!1"

# Individual spreadsheet lines whose quantity was entered in a different unit.
# (sheet, row) -> (corrected qty, note)
LINE_QTY_FIXES = {
    ("Brownies", 49): (5, "325g of egg entered as quantity; sheet cost (£0.65) = 5 eggs"),
}

# block key -> (recipe name, yield unit). Yield qty comes from the sheet unless given in YIELD_OVERRIDES.
BASE = {
    DOUGH: ("Doughnut Dough", "doughnut"),
    "Fillings!1": ("Vanilla Filling", "filling"),
    "Fillings!14": ("Chocolate Filling", "filling"),
    "Fillings!26": ("Raspberry Jam Filling", "filling"),
    "Fillings!32": ("Raspberry Jam Filling (Sainsburys jam)", "filling"),
    "Fillings!37": ("Homemade Raspberry Jam", "filling"),
    "Fillings!44": ("Pistachio Filling", "filling"),
    "Fillings!56": ("Apple & Cinnamon Filling", "filling"),
    "Fillings!64": ("Praline Filling", "filling"),
    "Fillings!75": ("Caramel Filling", "filling"),
    "Fillings!88": ("Honeycomb", "filling"),
    "Fillings!95": ("Lemon Chantilly Filling", "filling"),
    "Fillings!104": ("Lemon Curd (1kg batch)", "batch"),
    "Fillings!111": ("Chocolate Orange Filling", "filling"),
    "Fillings!127": ("Rhubarb & Custard Filling", "filling"),
    "Fillings!139": ("Eton Mess Filling", "filling"),
    "Fillings!148": ("Strawberry Tonka Filling", "filling"),
    "Fillings!161": ("Orange & Cardamom Filling", "filling"),
    "Fillings!175": ("Blackberry Cheesecake Filling", "filling"),
    "Fillings!189": ("Coffee & Walnut Filling", "filling"),
    "Fillings!202": ("Lemon Meringue Filling", "filling"),
}
YIELD_OVERRIDES = {"Fillings!104": 1}

# block key -> (product name, sellable, note)
TRAYS = {
    "Brownies!1": ("Plain Brownies", True, "Cuts into 14"),
    "Brownies!17": ("Orange Brownies", True, "Cuts into 14"),
    "Brownies!33": ("Cherry Brownies", True, "Cuts into 14"),
    "Brownies!47": ("Walnut Brownies", True, "Cuts into 14"),
    "Brownies!64": ("Hazelnut & Almond Brownies (large tray)", False, "Marked NOT USED in the spreadsheet"),
    "Brownies!81": ("Nut Brownies", True, "Hazelnuts & almonds, smaller tray. Cuts into 14"),
    "Brownies!98": ("Pecan Brownies", True, "Callebaut. Cuts into 14"),
    "Brownies!114": ("Salted Caramel Brownies", True, "Cuts into 14"),
    "Cakes!124": ("Bakewell Tray", True, "30cm x 22cm tray"),
    "Cakes!109": ("Date Slice Tray", True, "30cm x 22cm tray"),
    "Cakes!196": ("Apple Cake Tray", True, ""),
}

# doughnut product -> filling block keys (dough is always added)
DOUGHNUTS = {
    "Plain Doughnut": [],
    "Vanilla Doughnut": ["Fillings!1"],
    "Chocolate Doughnut": ["Fillings!14"],
    "Raspberry Jam Doughnut": ["Fillings!26"],
    "Pistachio Doughnut": ["Fillings!44"],
    "Apple & Cinnamon Doughnut": ["Fillings!56"],
    "Praline Doughnut": ["Fillings!64"],
    "Caramel & Honeycomb Doughnut": ["Fillings!75", "Fillings!88"],
    "Lemon Chantilly Doughnut": ["Fillings!95"],
    "Chocolate Orange Doughnut": ["Fillings!111"],
    "Rhubarb & Custard Doughnut": ["Fillings!127"],
    "Eton Mess Doughnut": ["Fillings!139"],
    "Strawberry Tonka Doughnut": ["Fillings!148"],
    "Orange & Cardamom Doughnut": ["Fillings!161"],
    "Blackberry Cheesecake Doughnut": ["Fillings!175"],
    "Coffee & Walnut Doughnut": ["Fillings!189"],
    "Lemon Meringue Doughnut": ["Fillings!202"],
}

# Order-tab product name -> app product (used by the verification script)
ORDER_TO_PRODUCT = {
    "Vanilla": "Vanilla Doughnut",
    "Chocolate": "Chocolate Doughnut",
    "Pistachio": "Pistachio Doughnut",
    "Apple & Cinnamon": "Apple & Cinnamon Doughnut",
    "Praline": "Praline Doughnut",
    "Caramel & Honeycomb": "Caramel & Honeycomb Doughnut",
    "Lemon Chantilly": "Lemon Chantilly Doughnut",
    "Raspberry Jam": "Raspberry Jam Doughnut",
    "Chocolate Orange": "Chocolate Orange Doughnut",
    "Rhubarb & Custard": "Rhubarb & Custard Doughnut",
    "Eton Mess": "Eton Mess Doughnut",
    "Strawberry Tonka": "Strawberry Tonka Doughnut",
    "Orange & Cardamom": "Orange & Cardamom Doughnut",
    "Blackberry Cheesecake": "Blackberry Cheesecake Doughnut",
    "Lemon Meringue": "Lemon Meringue Doughnut",
    "Coffee & Walnut": "Coffee & Walnut Doughnut",
    "Plain": "Plain Doughnut",
    "Plain Brownie": "Plain Brownies",
    "Nut Brownie": "Nut Brownies",
    "Cherry Brownie": "Cherry Brownies",
    "Orange Brownies": "Orange Brownies",
    "Salted Caramel Brownies": "Salted Caramel Brownies",
    "Bakewell Tray": "Bakewell Tray",
    "Date Slice Tray": "Date Slice Tray",
    "Apple Cake Tray": "Apple Cake Tray",
}
# The Order tab's "Doughnuts" row is the dough for all doughnuts; in the app each doughnut includes its dough.
ORDER_DOUGH_ROW_NAME = "Doughnuts"

# Tray selling prices from the Cakes tab price list (columns L-N)
TRAY_PRICE_LABELS = {"Bakewell Tray": "Bakewell Tart", "Date Slice Tray": "Date Slice", "Apple Cake Tray": "Apple Cake"}
