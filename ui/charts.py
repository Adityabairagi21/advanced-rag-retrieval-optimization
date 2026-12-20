"""Plotly charts in one style. Blue is always the advanced system and orange the baseline."""
import plotly.graph_objects as go
import streamlit as st

LIGHT = {"advanced": "#257de0", "baseline": "#f47230", "ink": "#191919", "muted": "#666666", "grid": "#e6e8eb", "surface": "#ffffff"}
DARK = {"advanced": "#338ced", "baseline": "#e76624", "ink": "#efefef", "muted": "#9c9c9c", "grid": "#2c2f33", "surface": "#121315"}
NAMES = {"baseline": "Baseline", "advanced": "Advanced"}


def colors():
    return DARK if st.context.theme.type == "dark" else LIGHT


def show(figure, key, height=300, legend=True):
    c = colors()
    figure.update_layout(height=height, margin=dict(l=8, r=8, t=34 if legend else 10, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                         font=dict(family="Inter, sans-serif", size=13, color=c["muted"]), showlegend=legend, barmode="group", bargap=0.35, bargroupgap=0.08,
                         legend=dict(orientation="h", y=1.02, x=0, yanchor="bottom", traceorder="normal", itemclick=False, itemdoubleclick=False),
                         hoverlabel=dict(font=dict(family="Inter, sans-serif")), barcornerradius=4, dragmode=False)
    figure.update_xaxes(gridcolor=c["grid"], zeroline=False, fixedrange=True, automargin=True)
    figure.update_yaxes(gridcolor=c["grid"], zeroline=False, fixedrange=True, automargin=True)
    st.plotly_chart(figure, key=key, theme=None, width="stretch", config={"displayModeBar": False})


def compare(labels, values, key, form=".2f", top=None, height=300):
    """Two bars for each label. values: {"baseline": [...], "advanced": [...]}"""
    figure, c = go.Figure(), colors()
    for system in ("baseline", "advanced"):
        figure.add_bar(x=labels, y=values[system], name=NAMES[system], marker_color=c[system], texttemplate=f"%{{y:{form}}}", textposition="outside", cliponaxis=False,
                       textfont=dict(color=c["ink"], size=12), hovertemplate=f"%{{x}}<br>{NAMES[system]}: %{{y:{form}}}<extra></extra>")
    figure.update_xaxes(showgrid=False)
    figure.update_yaxes(tickformat=form, range=[0, top] if top else None, nticks=5)
    show(figure, key, height)


def steps(items, measure, label, key):
    """The effect of each technique. Only the first bar is the baseline."""
    items, c = items[::-1], colors()
    figure = go.Figure(go.Bar(x=[s[measure] for s in items], y=[s["name"] for s in items], orientation="h", width=0.55, texttemplate="%{x:.3f}", textposition="outside",
                              marker_color=[c["baseline"] if s["name"].startswith("Baseline") else c["advanced"] for s in items], cliponaxis=False,
                              textfont=dict(color=c["ink"], size=12), customdata=[s["retrieval_seconds"] for s in items],
                              hovertemplate=f"%{{y}}<br>{label}: %{{x:.3f}}<br>Retrieval: %{{customdata:.3f}} s<extra></extra>"))
    figure.update_xaxes(range=[0, 1.08], tickformat=".1f", nticks=6)
    figure.update_yaxes(showgrid=False, tickfont=dict(color=c["ink"]))
    show(figure, key, 44 * len(items) + 40, legend=False)


def lines(series, key, form=".2f", suffix=""):
    """series: {"baseline": (x, y), "advanced": (x, y)}"""
    figure, c = go.Figure(), colors()
    for system in ("baseline", "advanced"):
        x, y = series.get(system, ([], []))
        if x:
            figure.add_scatter(x=x, y=y, name=NAMES[system], mode="lines+markers", line=dict(color=c[system], width=2),
                               marker=dict(size=8, line=dict(color=c["surface"], width=2)), hovertemplate=f"{NAMES[system]}: %{{y:{form}}}{suffix}<extra></extra>")
    figure.update_layout(hovermode="x unified")
    figure.update_xaxes(showgrid=False, type="category", nticks=8)
    figure.update_yaxes(rangemode="tozero", ticksuffix=suffix, nticks=5)
    show(figure, key)
