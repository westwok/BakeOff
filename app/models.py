"""Database models.

Quantities are stored in the ingredient's base unit: grams (g), millilitres (ml) or items (each).
"""
from datetime import date

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

UNITS = ("g", "ml", "each")


class Supplier(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)

    def __repr__(self):
        return f"<Supplier {self.name}>"


class Ingredient(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    unit = db.Column(db.String(8), nullable=False, default="g")
    category = db.Column(db.String(60))
    preferred_product_id = db.Column(
        db.Integer, db.ForeignKey("supplier_product.id", use_alter=True), nullable=True
    )

    products = db.relationship(
        "SupplierProduct",
        back_populates="ingredient",
        foreign_keys="SupplierProduct.ingredient_id",
        cascade="all, delete-orphan",
    )
    preferred_product = db.relationship(
        "SupplierProduct", foreign_keys=[preferred_product_id], post_update=True
    )

    @property
    def active_product(self):
        """The product used for costing: the preferred one, else the cheapest per unit."""
        if self.preferred_product is not None:
            return self.preferred_product
        priced = [p for p in self.products if p.cost_per_unit is not None]
        return min(priced, key=lambda p: p.cost_per_unit) if priced else None

    @property
    def cost_per_unit(self):
        p = self.active_product
        return p.cost_per_unit if p else None

    def __repr__(self):
        return f"<Ingredient {self.name}>"


class SupplierProduct(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ingredient_id = db.Column(db.Integer, db.ForeignKey("ingredient.id"), nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("supplier.id"), nullable=True)
    notes = db.Column(db.String(200))
    pack_size = db.Column(db.Float, nullable=False)  # in ingredient base unit
    pack_price = db.Column(db.Float, nullable=False)  # GBP
    last_updated = db.Column(db.Date)  # None = never confirmed (e.g. imported without a date)

    ingredient = db.relationship(
        "Ingredient", back_populates="products", foreign_keys=[ingredient_id]
    )
    supplier = db.relationship("Supplier")
    history = db.relationship(
        "PriceHistory",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="PriceHistory.date",
    )

    @property
    def cost_per_unit(self):
        if not self.pack_size:
            return None
        return self.pack_price / self.pack_size

    def set_price(self, price, pack_size=None, when=None, source="manual"):
        """Change price (and optionally pack size), logging history."""
        when = when or date.today()
        if pack_size is not None:
            self.pack_size = pack_size
        self.pack_price = price
        self.last_updated = when
        self.history.append(
            PriceHistory(price=price, pack_size=self.pack_size, date=when, source=source)
        )


class PriceHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("supplier_product.id"), nullable=False)
    price = db.Column(db.Float, nullable=False)
    pack_size = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    source = db.Column(db.String(20), default="manual")  # manual / receipt / import

    product = db.relationship("SupplierProduct", back_populates="history")


class IngredientAlias(db.Model):
    """Remembers raw names (from the spreadsheet or receipts) that map to an ingredient."""

    id = db.Column(db.Integer, primary_key=True)
    alias = db.Column(db.String(200), unique=True, nullable=False)
    ingredient_id = db.Column(db.Integer, db.ForeignKey("ingredient.id"), nullable=False)
    ingredient = db.relationship("Ingredient")


class Recipe(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), unique=True, nullable=False)
    category = db.Column(db.String(60))
    yield_qty = db.Column(db.Float, nullable=False, default=1)
    yield_unit = db.Column(db.String(30), nullable=False, default="each")
    sellable = db.Column(db.Boolean, nullable=False, default=False)
    selling_price = db.Column(db.Float)  # per yield unit, GBP
    notes = db.Column(db.Text)

    lines = db.relationship(
        "RecipeLine",
        back_populates="recipe",
        foreign_keys="RecipeLine.recipe_id",
        cascade="all, delete-orphan",
        order_by="RecipeLine.position",
    )

    def __repr__(self):
        return f"<Recipe {self.name}>"


class RecipeLine(db.Model):
    """A line is either `quantity` of an ingredient (base unit) or `quantity`
    yield-units of a sub-recipe (e.g. 1 doughnut's worth of dough)."""

    id = db.Column(db.Integer, primary_key=True)
    recipe_id = db.Column(db.Integer, db.ForeignKey("recipe.id"), nullable=False)
    position = db.Column(db.Integer, default=0)
    ingredient_id = db.Column(db.Integer, db.ForeignKey("ingredient.id"))
    sub_recipe_id = db.Column(db.Integer, db.ForeignKey("recipe.id"))
    quantity = db.Column(db.Float, nullable=False)

    recipe = db.relationship("Recipe", back_populates="lines", foreign_keys=[recipe_id])
    ingredient = db.relationship("Ingredient")
    sub_recipe = db.relationship("Recipe", foreign_keys=[sub_recipe_id])

    __table_args__ = (
        db.CheckConstraint(
            "(ingredient_id IS NULL) != (sub_recipe_id IS NULL)",
            name="line_ingredient_xor_subrecipe",
        ),
    )


class Recipient(db.Model):
    """Who a bake item is for. Only recipients with charge_hall go on the hall's email/charge."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    charge_hall = db.Column(db.Boolean, nullable=False, default=False)
    active = db.Column(db.Boolean, nullable=False, default=True)  # shown on Plan a bake
    position = db.Column(db.Integer, nullable=False, default=0)

    @classmethod
    def ordered(cls, active_only=False):
        q = cls.query
        if active_only:
            q = q.filter_by(active=True)
        return q.order_by(cls.charge_hall.desc(), cls.position, cls.name).all()

    def __repr__(self):
        return f"<Recipient {self.name}>"


DEFAULT_RECIPIENTS = (("Hall cafe", True), ("Me", False), ("Other", False))


class Bake(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, default=date.today)
    notes = db.Column(db.Text)
    items = db.relationship("BakeItem", back_populates="bake", cascade="all, delete-orphan")

    @property
    def hall_items(self):
        return [i for i in self.items if i.charged]

    @property
    def other_items(self):
        return [i for i in self.items if not i.charged]

    @property
    def by_recipient(self):
        """Per-recipient summary, charged recipients first: dicts of name, charged, lines, qty, cost,
        charge, margin."""
        groups = {}
        for i in self.items:
            w = i.recipient
            g = groups.setdefault(w.id if w else None, {
                "recipient": w, "name": w.name if w else "Hall", "charged": i.charged,
                "lines": [], "qty": 0.0, "cost": 0.0, "charge": 0.0,
            })
            g["lines"].append(i)
            g["qty"] += i.quantity
            g["cost"] += i.line_cost
            g["charge"] += i.line_charge
        for g in groups.values():
            g["lines"].sort(key=lambda i: ((i.recipe.category or ""), i.recipe.name))
            g["margin"] = g["charge"] - g["cost"] if g["charged"] else None
        return sorted(groups.values(), key=lambda g: (
            not g["charged"], g["recipient"].position if g["recipient"] else 0, g["name"]))

    @property
    def total_charge(self):
        """What is charged (selling prices of charged recipients' items only)."""
        return sum(i.line_charge for i in self.hall_items)

    @property
    def hall_cost(self):
        return sum(i.line_cost for i in self.hall_items)

    @property
    def other_cost(self):
        return sum(i.line_cost for i in self.other_items)

    @property
    def total_cost(self):
        return sum(i.line_cost for i in self.items)


class BakeItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    bake_id = db.Column(db.Integer, db.ForeignKey("bake.id"), nullable=False)
    recipe_id = db.Column(db.Integer, db.ForeignKey("recipe.id"), nullable=False)
    recipient_id = db.Column(db.Integer, db.ForeignKey("recipient.id"))  # None = hall (older bakes)
    quantity = db.Column(db.Float, nullable=False)
    unit_cost = db.Column(db.Float, nullable=False)  # snapshot at bake time
    unit_price = db.Column(db.Float, nullable=False)  # snapshot at bake time (0 if unpriced, not for hall)

    bake = db.relationship("Bake", back_populates="items")
    recipe = db.relationship("Recipe")
    recipient = db.relationship("Recipient")

    @property
    def charged(self):
        return self.recipient is None or self.recipient.charge_hall

    @property
    def line_charge(self):
        return self.quantity * self.unit_price if self.charged else 0.0

    @property
    def line_cost(self):
        return self.quantity * self.unit_cost
