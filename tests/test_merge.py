import pytest

from app import create_app
from app.models import Ingredient, IngredientAlias, PriceHistory, Recipe, RecipeLine, SupplierProduct, db
from scripts.merge_ingredients import merge


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        yield app


def test_merge_moves_lines_prices_and_history(app):
    gran = Ingredient(name="Granulated Sugar", unit="g")
    keep = SupplierProduct(pack_price=1.30, pack_size=2000)
    gran.products.append(keep)
    sugar = Ingredient(name="Sugar", unit="g")
    p = SupplierProduct(pack_price=5.79, pack_size=5000)
    p.set_price(5.79)
    sugar.products.append(p)
    brownie = Recipe(name="Brownie", yield_qty=1)
    brownie.lines = [RecipeLine(ingredient=sugar, quantity=450)]
    db.session.add_all([gran, sugar, brownie])
    db.session.commit()
    gran.preferred_product = keep
    db.session.commit()

    merge("Sugar", "Granulated Sugar")

    assert Ingredient.query.filter_by(name="Sugar").first() is None
    gran = Ingredient.query.filter_by(name="Granulated Sugar").one()
    assert len(gran.products) == 2
    assert gran.preferred_product.pack_price == 1.30
    assert Recipe.query.one().lines[0].ingredient.name == "Granulated Sugar"
    assert PriceHistory.query.count() == 1
    assert IngredientAlias.query.filter_by(alias="Sugar").one().ingredient_id == gran.id
