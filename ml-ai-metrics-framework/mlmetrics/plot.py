"""Plotting: time-series line charts as dependency-free SVG.

Matplotlib is not required — the chart is built by hand from the
series so the report step works on any machine with a Python standard
library. A threshold line can be overlaid so a breach is visible at a
glance.
"""
import html


def line_chart_svg(series, title, threshold=None, width=720, height=260):
    """Render [(ts, value)] as an SVG line chart; returns the SVG text."""
    if not series:
        return ('<svg xmlns="http://www.w3.org/2000/svg" width="720" height="60">'
                '<text x="10" y="30">No data</text></svg>')
    ts = [t for t, _ in series]
    values = [v for _, v in series]
    lo_t, hi_t = min(ts), max(ts)
    lo_v, hi_v = min(values), max(values)
    if threshold is not None:
        lo_v = min(lo_v, threshold)
        hi_v = max(hi_v, threshold)
    if hi_v == lo_v:
        hi_v = lo_v + 1.0
    if hi_t == lo_t:
        hi_t = lo_t + 1.0
    pad_l, pad_r, pad_t, pad_b = 56, 12, 28, 24
    inner_w = width - pad_l - pad_r
    inner_h = height - pad_t - pad_b

    def x(t):
        return pad_l + (t - lo_t) / (hi_t - lo_t) * inner_w

    def y(v):
        return pad_t + (1.0 - (v - lo_v) / (hi_v - lo_v)) * inner_h

    points = " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in series)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">']
    parts.append(f'<text x="{width // 2}" y="18" text-anchor="middle"'
                 f' font-family="sans-serif" font-size="14">{html.escape(title)}</text>')
    parts.append(f'<polyline points="{points}" fill="none" stroke="#2563eb" stroke-width="1.5"/>')
    if threshold is not None:
        parts.append(f'<line x1="{pad_l}" y1="{y(threshold):.1f}" x2="{width - pad_r}"'
                     f' y2="{y(threshold):.1f}" stroke="#dc2626" stroke-dasharray="5,3"/>')
        parts.append(f'<text x="{width - pad_r}" y="{y(threshold) - 4:.1f}" text-anchor="end"'
                     f' font-family="sans-serif" font-size="11" fill="#dc2626">'
                     f'threshold {threshold:g}</text>')
    parts.append(f'<text x="8" y="{pad_t + 4}" font-family="sans-serif" font-size="11">{hi_v:.2f}</text>')
    parts.append(f'<text x="8" y="{height - 6}" font-family="sans-serif" font-size="11">{lo_v:.2f}</text>')
    parts.append('</svg>')
    return "".join(parts)
