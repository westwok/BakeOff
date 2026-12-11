import pytest

from app.naming import (
    best_match,
    best_supplier_match,
    compatible,
    display,
    guess_unit,
    matching_key,
    supplier_key,
)
from scripts.xlsx_parse import parse_qty


@pytest.mark.parametrize(
    "raw,key",
    [
        ("Eggs (Free Range)", "eggs"),
        ("Eggs (Free Range) 68g each", "eggs"),
        ("Plain  Flour", "plain flour"),
        ("Groud cinnamon", "ground cinnamon"),
        ("Sunflour oil", "sunflower oil"),
        ("Full fat milk", "whole milk"),
        ("Chocolate 70%", "dark chocolate 70%"),
        ("Vanila Pods", "vanilla pods"),
    ],
)
def test_matching_key(raw, key):
    assert matching_key(raw) == key


def test_display_keeps_capitals():
    assert display("HB Ingredients") == "HB Ingredients"
    assert display("vanilla extract") == "Vanilla Extract"
    assert display("Groud cinnamon") == "Ground Cinnamon"


def test_percentages_and_colours_never_merge():
    assert not compatible("dark chocolate 70%", "dark chocolate 50%")
    assert not compatible("light brown sugar", "dark brown sugar")
    assert compatible("piping bag", "piping bags")


def test_best_match_plural_and_threshold():
    pool = {"piping bags": "Piping Bags", "dark chocolate 70%": "Dark Chocolate 70%"}
    assert best_match("Piping bag", pool) == ("Piping Bags", 99)
    assert best_match("Dark Chocolate 50%", pool) == (None, 0)


SUPPLIERS = {
    supplier_key(n): n
    for n in ["HB Ingredients", "Ingredients for cooks", "Caudwells Mill", "chocolatetradingco.com",
              "buywholefoodsonline", "Watergo Farm", "Costco", "SousChef"]
}


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("HBIngreidients", "HB Ingredients"),
        ("Ingredients for cooks", "Ingredients for cooks"),
        ("Caudwell", "Caudwells Mill"),
        ("Chocolate trading", "chocolatetradingco.com"),
        ("BWOL", "buywholefoodsonline"),
        ("BuyWholeFoods", "buywholefoodsonline"),
        ("Watgego", "Watergo Farm"),
        ("Costo", "Costco"),
        ("Sous Chef", "SousChef"),
        ("Tesco", None),
    ],
)
def test_supplier_match(raw, expected):
    assert best_supplier_match(raw, SUPPLIERS)[0] == expected


@pytest.mark.parametrize(
    "name,unit", [("Eggs", "each"), ("Lemon Extract", "ml"), ("Whole Milk", "ml"), ("Lemon Curd", "g"), ("Butter", "g")]
)
def test_guess_unit(name, unit):
    assert guess_unit(name) == unit


@pytest.mark.parametrize(
    "raw,val",
    [(12, 12.0), ("300g", 300.0), ("5kg", 5000.0), ("4 litre", 4000.0), ("1000ml", 1000.0), ("approx", None), (None, None)],
)
def test_parse_qty(raw, val):
    assert parse_qty(raw) == val
