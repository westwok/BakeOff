import re
from datetime import date

import pytest

from app import create_app
from app.models import (Bake, Ingredient, PriceHistory, Recipe, RecipeLine, Recipient, Supplier,
                        SupplierProduct, db)


@pytest.fixture
def client():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        sup = Supplier(name="Costco")
        flour = Ingredient(name="Flour", unit="g")
        flour.products.append(SupplierProduct(supplier=sup, pack_price=5.0, pack_size=5000))
        eggs = Ingredient(name="Eggs", unit="each")
        eggs.products.append(SupplierProduct(pack_price=1.80, pack_size=12))
        dough = Recipe(name="Dough", yield_qty=10, yield_unit="doughnut")
        dough.lines = [RecipeLine(ingredient=flour, quantity=1000), RecipeLine(ingredient=eggs, quantity=4)]
        dn = Recipe(name="Plain Doughnut", category="Doughnuts", yield_qty=1, yield_unit="doughnut",
                    sellable=True, selling_price=1.5)
        dn.lines = [RecipeLine(sub_recipe=dough, quantity=1)]
        tray = Recipe(name="Bakewell Tray", category="Trays", yield_qty=1, yield_unit="tray", sellable=True)
        tray.lines = [RecipeLine(ingredient=flour, quantity=350)]
        db.session.add_all([dough, dn, tray])
        db.session.commit()
        yield app.test_client()


def ids(name):
    return Recipe.query.filter_by(name=name).one().id


@pytest.mark.parametrize("url", ["/bake", "/bakes", "/recipes", "/ingredients", "/ingredients?q=fl"])
def test_pages_load(client, url):
    assert client.get(url).status_code == 200


def test_recipe_and_ingredient_pages(client):
    assert b"Cost per batch" in client.get(f"/recipes/{ids('Plain Doughnut')}").data
    ing = Ingredient.query.filter_by(name="Flour").one()
    assert b"Supplier prices" in client.get(f"/ingredients/{ing.id}").data


def test_plan_bake_calculates_and_emails(client):
    dn = ids("Plain Doughnut")
    r = client.post("/bake", data={"bake_date": "2026-12-05", f"q_{dn}": "20", "action": "calculate"})
    html = r.data.decode()
    assert "20 x Plain Doughnut @ £1.50 = £30.00" in html
    assert "Total: £30.00" in html
    # 2 batches of dough: 2000g flour (one 5kg bag), 8 eggs (one box)
    assert re.search(r"2\.00 kg.*?1 × 5\.00 kg", html, re.S)
    # cost per doughnut = (1000g flour £1.00 + 4 eggs £0.60) / 10 = £0.16
    assert re.search(r"Plain Doughnut</a>\s*</td>.*?£0\.16", html, re.S)


def test_cannot_save_without_selling_price(client):
    tray = ids("Bakewell Tray")
    r = client.post("/bake", data={"bake_date": "2026-12-05", f"q_{tray}": "2", "action": "save"},
                    follow_redirects=True)
    assert b"Set a selling price" in r.data
    assert Bake.query.count() == 0


def test_save_bake_snapshots_prices(client):
    dn = ids("Plain Doughnut")
    r = client.post("/bake", data={"bake_date": "2026-12-05", f"q_{dn}": "20", "action": "save"})
    assert r.status_code == 302
    bake = Bake.query.one()
    assert bake.total_charge == pytest.approx(30.0)
    # later price rise doesn't change what was charged
    db.session.get(Recipe, dn).selling_price = 2.0
    db.session.commit()
    page = client.get(f"/bakes/{bake.id}").data.decode()
    assert "Total: £30.00" in page


def test_reuse_bake_form_posts_to_plan_bake(client):
    dn = ids("Plain Doughnut")
    client.post("/bake", data={"bake_date": "2026-12-05", f"q_{dn}": "20", "action": "save"})
    bake = Bake.query.one()
    page = client.get(f"/bakes/{bake.id}/reuse").data.decode()
    assert 'action="/bake"' in page
    hall = Recipient.query.filter_by(charge_hall=True).one()
    assert re.search(rf'name="q_{dn}_{hall.id}"\s+value="20"', page)
    r = client.post("/bake", data={"bake_date": "2026-12-12", f"q_{dn}": "20", "action": "save"})
    assert r.status_code == 302
    assert Bake.query.count() == 2


def who(name):
    return Recipient.query.filter_by(name=name).one().id


def test_default_recipients_seeded(client):
    names = [(r.name, r.charge_hall) for r in Recipient.ordered()]
    assert names == [("Hall cafe", True), ("Me", False), ("Other", False)]
    assert client.get("/recipients").status_code == 200


def test_items_for_me_are_shopped_but_not_charged(client):
    dn = ids("Plain Doughnut")
    r = client.post("/bake", data={"bake_date": "2026-12-05", f"q_{dn}_{who('Hall cafe')}": "20",
                                   f"q_{dn}_{who('Me')}": "10", "action": "calculate"})
    html = r.data.decode()
    email = re.search(r'id="email-body-\d+">(.*?)</div>', html, re.S).group(1)
    assert "20 x Plain Doughnut @ £1.50 = £30.00" in email
    assert "Total: £30.00" in email
    assert "10 x" not in email and "30 x" not in email
    assert "For Me" in html and "For Hall cafe" in html
    # breakdown by recipient: hall 20 charged £30 cost £3.20; me 10 cost £1.60, not charged
    table = re.search(r'class="by-recipient">(.*?)</table>', html, re.S).group(1)
    cells = [" ".join(re.sub(r"<[^>]+>", " ", c).split()) for c in re.findall(r"<td[^>]*>(.*?)</td>", table, re.S)]
    assert cells[:5] == ["Hall cafe", "20", "£3.20", "£30.00", "£26.80"]
    assert cells[5:10] == ["Me (not charged)", "10", "£1.60", "", ""]
    assert cells[10:] == ["Total", "30", "£4.80", "£30.00", "£26.80"]
    # shopping list covers all 30: 3 batches of dough = 3kg flour, 12 eggs
    assert re.search(r"3\.00 kg", html)


def test_bake_only_for_me_needs_no_price_and_has_no_email(client):
    tray = ids("Bakewell Tray")  # no selling price
    r = client.post("/bake", data={"bake_date": "2026-12-05", f"q_{tray}_{who('Me')}": "1", "action": "save"})
    assert r.status_code == 302
    bake = Bake.query.one()
    assert bake.total_charge == 0
    assert bake.other_cost == pytest.approx(0.35)
    page = client.get(f"/bakes/{bake.id}").data.decode()
    assert "email-body" not in page
    assert "Nothing in this bake is charged" in page


def test_each_charged_recipient_gets_own_email(client):
    dn, tray = ids("Plain Doughnut"), ids("Bakewell Tray")
    db.session.get(Recipe, tray).selling_price = 17.0
    fayre = Recipient(name="Prep Fayre", charge_hall=True, position=5)
    db.session.add(fayre)
    db.session.commit()
    hall, me = who("Hall cafe"), who("Me")
    html = client.post("/bake", data={"bake_date": "2026-12-05", f"q_{dn}_{hall}": "20",
                                      f"q_{tray}_{fayre.id}": "2", f"q_{dn}_{me}": "6",
                                      "action": "calculate"}).data.decode()
    emails = re.findall(r'id="email-body-\d+">(.*?)</div>', html, re.S)
    assert len(emails) == 2
    cafe, fayre_email = emails
    assert cafe.startswith("Baking for Hall cafe - Saturday 05 December 2026")
    assert "20 x Plain Doughnut @ £1.50 = £30.00" in cafe and "Total: £30.00" in cafe
    assert "Bakewell" not in cafe and "6 x" not in cafe
    assert fayre_email.startswith("Baking for Prep Fayre - ")
    assert "2 x Bakewell Tray @ £17.00 = £34.00" in fayre_email and "Total: £34.00" in fayre_email
    assert "Doughnut" not in fayre_email
    assert "Email for Me" not in html


def test_saved_bake_splits_charge_and_reuses_columns(client):
    dn = ids("Plain Doughnut")
    hall, me = who("Hall cafe"), who("Me")
    client.post("/bake", data={"bake_date": "2026-12-05", f"q_{dn}_{hall}": "20", f"q_{dn}_{me}": "4",
                               "action": "save"})
    bake = Bake.query.one()
    assert bake.total_charge == pytest.approx(30.0)
    assert bake.hall_cost == pytest.approx(20 * 0.16)
    assert bake.other_cost == pytest.approx(4 * 0.16)
    listing = client.get("/bakes").data.decode()
    body = listing.split("</thead>", 1)[1]
    rows = [[" ".join(re.sub(r"<[^>]+>", " ", c).split()) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S)]
    assert rows == [
        ["Sat 05 Dec 2026", "Hall cafe", "20 × Plain Doughnut", "£3.20", "£30.00", "£26.80"],
        ["Me (not charged)", "4 × Plain Doughnut", "£0.64", "", ""],
        ["Bake total", "", "£3.84", "£30.00", "£26.80"],
    ]
    page = client.get(f"/bakes/{bake.id}/reuse").data.decode()
    assert re.search(rf'name="q_{dn}_{hall}"\s+value="20"', page)
    assert re.search(rf'name="q_{dn}_{me}"\s+value="4"', page)


def test_add_and_rename_recipients(client):
    hall, me, other = who("Hall cafe"), who("Me"), who("Other")
    data = {f"name_{hall}": "Maple Tree", f"charge_{hall}": "on", f"active_{hall}": "on",
            f"name_{me}": "Me", f"active_{me}": "on", f"name_{other}": "Other",
            "new_name": "Prep Fayre"}
    client.post("/recipients", data=data)
    assert Recipient.query.filter_by(name="Maple Tree", charge_hall=True).count() == 1
    assert Recipient.query.filter_by(name="Other").one().active is False
    assert Recipient.query.filter_by(name="Prep Fayre", charge_hall=False).count() == 1
    page = client.get("/bake").data.decode()
    assert "Prep Fayre" in page and ">Other<" not in page


def test_upgrade_adds_recipient_column_to_old_database(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE recipe (id INTEGER PRIMARY KEY, name VARCHAR(160) NOT NULL UNIQUE, category VARCHAR(60),
            yield_qty FLOAT NOT NULL, yield_unit VARCHAR(30) NOT NULL, sellable BOOLEAN NOT NULL,
            selling_price FLOAT, notes TEXT);
        CREATE TABLE bake (id INTEGER PRIMARY KEY, date DATE NOT NULL, notes TEXT);
        CREATE TABLE bake_item (id INTEGER PRIMARY KEY, bake_id INTEGER NOT NULL, recipe_id INTEGER NOT NULL,
            quantity FLOAT NOT NULL, unit_cost FLOAT NOT NULL, unit_price FLOAT NOT NULL);
        INSERT INTO recipe VALUES (1, 'Vanilla', 'Doughnuts', 1, 'doughnut', 1, 1.35, NULL);
        INSERT INTO bake VALUES (1, '2026-11-28', NULL);
        INSERT INTO bake_item VALUES (1, 1, 1, 20, 0.5, 1.35);
    """)
    con.commit()
    con.close()
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}", "TESTING": True})
    with app.app_context():
        bake = db.session.get(Bake, 1)
        assert bake.items[0].recipient.name == "Hall cafe"
        assert bake.total_charge == pytest.approx(27.0)
        db.session.remove()
        db.engine.dispose()
    # running again is harmless
    create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}", "TESTING": True})


def test_update_price_logs_history(client):
    p = Ingredient.query.filter_by(name="Flour").one().active_product
    client.post(f"/products/{p.id}/price", data={"pack_price": "6.00", "pack_size": "5000"})
    db.session.refresh(p)
    assert p.pack_price == 6.0
    assert PriceHistory.query.filter_by(product_id=p.id, price=6.0, source="manual").count() == 1
    assert p.last_updated == date.today()


def test_edit_recipe_and_add_line(client):
    tray = ids("Bakewell Tray")
    flour = Ingredient.query.filter_by(name="Flour").one()
    client.post(f"/recipes/{tray}", data={"name": "Bakewell Tray", "yield_qty": "1", "yield_unit": "tray",
                                          "sellable": "on", "selling_price": "17"})
    client.post(f"/recipes/{tray}/lines", data={"quantity": "100", "item": f"i:{flour.id}"})
    r = db.session.get(Recipe, tray)
    assert r.selling_price == 17
    assert [l.quantity for l in r.lines] == [350, 100]


def test_add_line_rejects_cycle(client):
    dough, dn = ids("Dough"), ids("Plain Doughnut")
    r = client.post(f"/recipes/{dough}/lines", data={"quantity": "1", "item": f"r:{dn}"}, follow_redirects=True)
    assert b"contain itself" in r.data
    assert len(db.session.get(Recipe, dough).lines) == 2
