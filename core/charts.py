"""Gráficos SVG generados en servidor (sin dependencias externas de JavaScript)."""
from html import escape

COLORS = {
    "primary": "#4f46e5",
    "success": "#0f9d76",
    "warning": "#f59e0b",
    "danger": "#e11d48",
    "info": "#0ea5e9",
}


def _fmt(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return escape(str(value))
    if number.is_integer():
        return str(int(number))
    return f"{number:.2f}".rstrip("0").rstrip(".")


def _empty(title):
    return (
        f'<div class="chart-empty"><strong>{escape(title)}</strong>'
        "<span>Sin datos calculados todavía.</span></div>"
    )


def horizontal_bar_chart(title, items, value_key, label_key, unit="", color="primary", digits=2):
    """Barras horizontales para una serie de valores."""
    items = list(items or [])
    if not items:
        return _empty(title)

    width = 640
    left = 165
    right = 70
    top = 48
    row_height = 42
    bottom = 34
    height = top + len(items) * row_height + bottom
    plot_width = width - left - right
    values = []
    for item in items:
        try:
            values.append(max(0.0, float(item[value_key])))
        except (KeyError, TypeError, ValueError):
            values.append(0.0)
    maximum = max(values) or 1.0
    maximum = maximum * 1.12
    scale = plot_width / maximum
    fill = COLORS.get(color, color)

    parts = [
        f'<svg class="chart-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{escape(title)}" xmlns="http://www.w3.org/2000/svg">',
        f'<text x="12" y="24" class="chart-title">{escape(title)}</text>',
    ]
    for fraction in (0, 0.5, 1):
        x = left + plot_width * fraction
        parts.append(
            f'<line x1="{x:.1f}" y1="{top - 8}" x2="{x:.1f}" '
            f'y2="{height - bottom + 4}" class="chart-grid"/>'
        )
        parts.append(
            f'<text x="{x:.1f}" y="{height - 12}" class="chart-axis" '
            f'text-anchor="middle">{_fmt(maximum * fraction)}</text>'
        )
    for index, item in enumerate(items):
        y = top + index * row_height
        value = values[index]
        bar_width = max(0.0, value * scale)
        label = str(item.get(label_key, ""))
        parts.append(
            f'<text x="{left - 10}" y="{y + 21}" class="chart-label" '
            f'text-anchor="end">{escape(label[:26])}</text>'
        )
        parts.append(
            f'<rect x="{left}" y="{y + 4}" width="{bar_width:.1f}" height="24" '
            f'rx="6" fill="{fill}"/>'
        )
        parts.append(
            f'<text x="{left + bar_width + 8}" y="{y + 21}" class="chart-value">'
            f"{_fmt(round(value, digits))}{escape(unit)}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


def stacked_bar_chart(title, items, series, unit=""):
    """Barras apiladas: series = [(clave, color, etiqueta), ...]."""
    items = list(items or [])
    if not items or not series:
        return _empty(title)

    width = 640
    left = 165
    right = 70
    top = 58
    row_height = 46
    bottom = 34
    height = top + len(items) * row_height + bottom
    plot_width = width - left - right
    totals = []
    for item in items:
        total = 0.0
        for key, _, _ in series:
            try:
                total += max(0.0, float(item[key]))
            except (KeyError, TypeError, ValueError):
                pass
        totals.append(total)
    maximum = max(totals) or 1.0
    maximum *= 1.12
    scale = plot_width / maximum

    parts = [
        f'<svg class="chart-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{escape(title)}" xmlns="http://www.w3.org/2000/svg">',
        f'<text x="12" y="24" class="chart-title">{escape(title)}</text>',
    ]
    legend_x = 12
    for _, color, legend in series:
        parts.append(
            f'<rect x="{legend_x}" y="34" width="11" height="11" rx="3" '
            f'fill="{COLORS.get(color, color)}"/>'
        )
        parts.append(
            f'<text x="{legend_x + 16}" y="44" class="chart-axis">{escape(legend)}</text>'
        )
        legend_x += 20 + len(legend) * 7
    for fraction in (0, 0.5, 1):
        x = left + plot_width * fraction
        parts.append(
            f'<line x1="{x:.1f}" y1="{top - 8}" x2="{x:.1f}" '
            f'y2="{height - bottom + 4}" class="chart-grid"/>'
        )
        parts.append(
            f'<text x="{x:.1f}" y="{height - 12}" class="chart-axis" '
            f'text-anchor="middle">{_fmt(maximum * fraction)}</text>'
        )
    for index, item in enumerate(items):
        y = top + index * row_height
        parts.append(
            f'<text x="{left - 10}" y="{y + 22}" class="chart-label" text-anchor="end">'
            f"{escape(str(item.get('label', ''))[:26])}</text>"
        )
        x = left
        for key, color, _ in series:
            try:
                value = max(0.0, float(item[key]))
            except (KeyError, TypeError, ValueError):
                value = 0.0
            segment = value * scale
            if segment > 0:
                parts.append(
                    f'<rect x="{x:.1f}" y="{y + 5}" width="{segment:.1f}" height="25" '
                    f'fill="{COLORS.get(color, color)}"/>'
                )
                if segment > 34:
                    parts.append(
                        f'<text x="{x + segment / 2:.1f}" y="{y + 23}" class="chart-inner" '
                        f'text-anchor="middle">{_fmt(round(value, 2))}</text>'
                    )
            x += segment
        parts.append(
            f'<text x="{x + 8:.1f}" y="{y + 23}" class="chart-value">'
            f"{_fmt(round(totals[index], 2))}{escape(unit)}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)
