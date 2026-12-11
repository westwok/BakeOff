"""BakeOff - local bake planning and costing app."""
import os

from flask import Flask

from .models import db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///" + os.path.join(BASE_DIR, "bakeoff.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SECRET_KEY="bakeoff-local",
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    with app.app_context():
        db.create_all()
        upgrade_database()

    from . import formatting, views

    formatting.register(app)
    app.register_blueprint(views.bp)
    return app


def upgrade_database():
    """Bring an existing bakeoff.db up to date without losing anything.

    create_all() makes new tables but never adds columns to existing ones, so
    columns added later are added here. Safe to run every start-up.
    """
    from sqlalchemy import inspect, text

    from .models import DEFAULT_RECIPIENTS, Recipient

    cols = {c["name"] for c in inspect(db.engine).get_columns("bake_item")}
    if "recipient_id" not in cols:
        db.session.execute(text("ALTER TABLE bake_item ADD COLUMN recipient_id INTEGER REFERENCES recipient(id)"))
        db.session.commit()

    if Recipient.query.count() == 0:
        for pos, (name, charge) in enumerate(DEFAULT_RECIPIENTS):
            db.session.add(Recipient(name=name, charge_hall=charge, position=pos))
        db.session.commit()

    # older bakes were all for the hall
    hall = Recipient.query.filter_by(charge_hall=True).order_by(Recipient.position).first()
    if hall is not None:
        db.session.execute(text("UPDATE bake_item SET recipient_id = :r WHERE recipient_id IS NULL"), {"r": hall.id})
        db.session.commit()
