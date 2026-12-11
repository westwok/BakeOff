from datetime import date

import pytest

from app import create_app
from app.costing import (
    RecipeCycleError,
    email_body,
    ingredient_requirements,
    margin,
    packs_needed,
    shopping_list,
    unit_cost,
)
from app.models import Ingredient, Recipe, RecipeLine, Supplier, SupplierProduct, db


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        yield app
        db.session.remove()


def make_ing(name, pack_price, pack_size, unit="g", supplier=None):
    ing = Ingredient(name=name, unit=unit)
    ing.products.append(SupplierProduct(pack_price=pack_price, pack_size=pack_size, supplier=supplier))
    db.session.add(ing)
    return ing


@pytest.fixture
def doughnut_setup(app):
    wessex = Supplier(name="Wessex Mill")
    costco = Supplier(name="Costco")
    flour = make_ing("Strong White Flour", 11.75, 16000, supplier=wessex)  # from spreadsheet
    butter = make_ing("Butter", 5.79, 500, supplier=costco)
    eggs = make_ing("Eggs", 1.55, 12, unit="each")
    milk = make_ing("Whole Milk", 1.0, 1000, unit="ml")

    dough = Recipe(name="Doughnut Dough", yield_qty=40, yield_unit="doughnut")
    dough.lines = [
        RecipeLine(ingredient=flour, quantity=1000),
        RecipeLine(ingredient=butter, quantity=250),
        RecipeLine(ingredient=eggs, quantity=8),
    ]
    custard = Recipe(name="Vanilla Custard", yield_qty=20, yield_unit="filling")
    custard.lines = [RecipeLine(ingredient=milk, quantity=1000), RecipeLine(ingredient=eggs, quantity=4)]

    filled = Recipe(name="Vanilla Doughnut", yield_qty=1, sellable=True, selling_price=1.50)
    filled.lines = [
        RecipeLine(sub_recipe=dough, quantity=1),
        RecipeLine(sub_recipe=custard, quantity=1),
    ]
    db.session.add_all([dough, custard, filled])
    db.session.commit()
    return dict(flour=flour, butter=butter, eggs=eggs, milk=milk, dough=dough, custard=custard, filled=filled)


def test_sub_recipe_requirements_scale(doughnut_setup):
    s = doughnut_setup
    req = ingredient_requirements(s["filled"], 40)
    assert req[s["flour"]] == pytest.approx(1000)
    assert req[s["butter"]] == pytest.approx(250)
    assert req[s["eggs"]] == pytest.approx(8 + 4 * 2)  # dough eggs + two custard batches
    assert req[s["milk"]] == pytest.approx(2000)


def test_unit_cost_rolls_up(doughnut_setup):
    s = doughnut_setup
    dough_batch = 11.75 / 16000 * 1000 + 5.79 / 500 * 250 + 1.55 / 12 * 8
    custard_batch = 1.0 / 1000 * 1000 + 1.55 / 12 * 4
    cost, breakdown = unit_cost(s["filled"])
    assert breakdown.complete
    assert cost == pytest.approx(dough_batch / 40 + custard_batch / 20)


def test_margin(doughnut_setup):
    s = doughnut_setup
    cost, _ = unit_cost(s["filled"])
    m, pct = margin(s["filled"])
    assert m == pytest.approx(1.50 - cost)
    assert pct == pytest.approx((1.50 - cost) / 1.50 * 100)


def test_margin_unpriced(doughnut_setup):
    assert margin(doughnut_setup["dough"]) == (None, None)


def test_price_change_flows_through_and_logs_history(doughnut_setup):
    s = doughnut_setup
    before, _ = unit_cost(s["filled"])
    product = s["butter"].active_product
    product.set_price(6.79, when=date(2026, 12, 1))
    db.session.commit()
    after, _ = unit_cost(s["filled"])
    assert after == pytest.approx(before + (1.00 / 500 * 250) / 40)
    assert [h.price for h in product.history] == [6.79]


def test_missing_price_reported(app):
    mystery = Ingredient(name="Tonka Beans", unit="each")
    r = Recipe(name="Tonka Thing", yield_qty=1)
    r.lines = [RecipeLine(ingredient=mystery, quantity=1)]
    db.session.add(r)
    db.session.commit()
    cost, breakdown = unit_cost(r)
    assert cost == 0
    assert breakdown.missing_prices == {"Tonka Beans"}


def test_cycle_detected(app):
    a = Recipe(name="A", yield_qty=1)
    b = Recipe(name="B", yield_qty=1)
    db.session.add_all([a, b])
    db.session.flush()
    a.lines = [RecipeLine(sub_recipe=b, quantity=1)]
    b.lines = [RecipeLine(sub_recipe=a, quantity=1)]
    db.session.commit()
    with pytest.raises(RecipeCycleError):
        unit_cost(a)


def test_preferred_product_overrides_cheapest(app):
    ing = make_ing("Butter", 5.00, 500)
    dear = SupplierProduct(pack_price=10.0, pack_size=500)
    ing.products.append(dear)
    db.session.commit()
    assert ing.cost_per_unit == pytest.approx(0.01)
    ing.preferred_product = dear
    db.session.commit()
    assert ing.cost_per_unit == pytest.approx(0.02)


@pytest.mark.parametrize(
    "qty,size,expected",
    [(1000, 1000, 1), (1000.0000001, 1000, 1), (1001, 1000, 2), (0.5, 12, 1), (5090, 500, 11)],
)
def test_packs_needed(qty, size, expected):
    assert packs_needed(qty, size) == expected


def test_shopping_list_groups_by_supplier(doughnut_setup):
    s = doughnut_setup
    sl = shopping_list([(s["filled"], 40)])
    assert list(sl) == ["Costco", "No supplier", "Wessex Mill"]
    butter = sl["Costco"][0]
    assert butter.quantity == pytest.approx(250) and butter.packs == 1
    eggs = next(l for l in sl["No supplier"] if l.ingredient.name == "Eggs")
    assert eggs.quantity == pytest.approx(16) and eggs.packs == 2
    assert eggs.cost_of_packs == pytest.approx(3.10)


def test_email_body_uses_selling_price_and_skips_zero():
    body = email_body(
        date(2026, 12, 5),
        [("Vanilla Doughnut", 20, 1.5), ("Brownie", 0, 2.0), ("Lemon Drizzle Slice", 10, 2.25)],
    )
    assert "Saturday 05 December 2026" in body
    assert "20 x Vanilla Doughnut @ £1.50 = £30.00" in body
    assert "Brownie" not in body
    assert "10 x Lemon Drizzle Slice @ £2.25 = £22.50" in body
    assert body.rstrip().endswith("Total: £52.50")
