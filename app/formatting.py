"""Jinja filters."""


def money(v):
    if v is None:
        return "—"
    return f"£{v:,.2f}"


def money_precise(v):
    """For per-gram costs etc: show more decimals when small."""
    if v is None:
        return "—"
    if abs(v) < 0.1:
        return f"£{v:.4f}"
    return f"£{v:,.2f}"


def qty(v, unit="g"):
    if v is None:
        return "—"
    if unit == "g" and v >= 1000:
        return f"{v / 1000:,.2f} kg"
    if unit == "ml" and v >= 1000:
        return f"{v / 1000:,.2f} L"
    n = f"{v:,.1f}".rstrip("0").rstrip(".")
    return f"{n} {unit}" if unit != "each" else n


def unit_cost_label(unit):
    return {"g": "per 100g", "ml": "per 100ml", "each": "each"}.get(unit, "per unit")


def unit_cost_value(cpu, unit):
    if cpu is None:
        return None
    return cpu * 100 if unit in ("g", "ml") else cpu


def price_chart(history, width=360, height=90):
    """Small SVG step chart of unit cost over time from PriceHistory rows."""
    from markupsafe import Markup

    pts = [(h.date, h.price / h.pack_size) for h in history if h.pack_size]
    if len(pts) < 2:
        return Markup("")
    pts.sort(key=lambda p: p[0])
    t0, t1 = pts[0][0].toordinal(), max(pts[-1][0].toordinal(), pts[0][0].toordinal() + 1)
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    span = (hi - lo) or hi or 1
    pad = 8

    def xy(d, v):
        x = pad + (d.toordinal() - t0) / (t1 - t0) * (width - 2 * pad)
        y = height - pad - (v - lo) / span * (height - 2 * pad)
        return x, y

    path, prev_y = [], None
    for d, v in pts:
        x, y = xy(d, v)
        if prev_y is not None:
            path.append(f"L{x:.1f},{prev_y:.1f}")
        path.append(f"{'M' if prev_y is None else 'L'}{x:.1f},{y:.1f}")
        prev_y = y
    dots = "".join(f'<circle cx="{xy(d, v)[0]:.1f}" cy="{xy(d, v)[1]:.1f}" r="3"/>' for d, v in pts)
    return Markup(
        f'<svg class="spark" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<path d="{" ".join(path)}" fill="none" stroke="#b5562b" stroke-width="2"/>'
        f'<g fill="#b5562b">{dots}</g></svg>'
    )


def register(app):
    app.jinja_env.globals["price_chart"] = price_chart
    app.jinja_env.filters["money"] = money
    app.jinja_env.filters["money_precise"] = money_precise
    app.jinja_env.filters["qty"] = qty
    app.jinja_env.globals["unit_cost_label"] = unit_cost_label
    app.jinja_env.globals["unit_cost_value"] = unit_cost_value
