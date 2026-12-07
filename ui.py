from html import escape
from pathlib import Path

import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BLUE = "#2a78d6"
LIGHT_BLUE = "#5598e7"   # second shade of blue, for collaboration activities
ORANGE = "#eb6834"
INK = "#1d2433"
MUTED = "#6b7280"
FONT = "Inter, 'Segoe UI', sans-serif"
DONUT_COLOURS = [BLUE, ORANGE, "#1baf7a", "#eda100", "#8b5cf6", "#9ca3af", "#cbd5e1"]   # blue, orange, aqua, yellow, then extras
HOVER = dict(bgcolor="white", bordercolor="#e8e4dc", font=dict(family=FONT, size=13, color=INK))


# Page building blocks
def load_css():
    css = (Path(__file__).parent / "style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def is_mobile():
    """True when the page was opened on a phone (judged from the browser's user-agent; tablets count as desktop)."""
    try:
        agent = st.context.headers.get("User-Agent", "") or ""
    except Exception:
        return False
    agent = agent.lower()
    return "iphone" in agent or "ipod" in agent or ("android" in agent and "mobile" in agent)


def html(markup):
    st.markdown(markup, unsafe_allow_html=True)


def hero(eyebrow, title, text=""):
    """Page header: small label, big title, one-line description."""
    html(f'<div class="hero"><div class="eyebrow">{eyebrow}</div><h1>{title}</h1>'
         f'{f"<p>{text}</p>" if text else ""}</div>')


def card_header(title, sub=""):
    html(f'<p class="card-title">{title}</p>' + (f'<p class="card-sub">{sub}</p>' if sub else ""))


_card_count = [0]


def card():
    """A white rounded card. Use as:  with card(): ..."""
    _card_count[0] += 1
    return st.container(border=True, key=f"card_{_card_count[0]}")


def tiles(items):
    """Row of stat tiles. items = [(label, value, small text), ...]"""
    cells = "".join(f'<div class="tile"><div class="k">{k}</div><div class="v">{v}</div>'
                    f'<div class="s">{s}</div></div>' for k, v, s in items)
    html(f'<div class="tiles">{cells}</div>')


def chips(items, kind=""):
    """Small rounded tags. kind = "offer" (blue), "need" (orange) or "" (grey)."""
    if not items:
        return '<div class="chips"><span class="chip">-</span></div>'
    return '<div class="chips">' + "".join(f'<span class="chip {kind}">{escape(x)}</span>' for x in items) + "</div>"


def contact_line(person, with_preference=False):
    parts = []
    if person["email"]:
        parts.append(f'<a href="mailto:{escape(person["email"])}">{escape(person["email"])}</a>')
    if person["phone_number"]:
        parts.append(escape(person["phone_number"]))
    line = " · ".join(parts) or "No contact details given"
    if with_preference and person["contact_pref"]:
        line += f' · prefers {escape(person["contact_pref"].lower())}'
    return line


# Charts
def show(fig):
    if fig is None:
        st.caption("No answers to show for this question.")
        return
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def with_extras(order, values):
    """Keep the usual order, but add any unexpected answers at the end so nobody disappears."""
    order = list(order)
    return order + sorted(str(v) for v in values if v not in order and str(v) not in ("", "nan"))


def style(fig, height):
    """Shared chart look: no gridlines, no background, our font and hover box."""
    fig.update_layout(
        height=height, margin=dict(l=0, r=36, t=6, b=6),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, color=INK, size=13), showlegend=False, barcornerradius=5, hoverlabel=HOVER,
        dragmode=False,
    )
    fig.update_xaxes(showgrid=False, zeroline=False, showline=False, title=None)
    fig.update_yaxes(showgrid=False, zeroline=False, showline=False, title=None)
    return fig


def count_bar(series, order=None, horizontal=True, height=None, colour=BLUE):
    """Bar chart counting how often each value appears. order = fixed order of the bars."""
    counts = series.value_counts()
    if counts.empty:
        return None
    if order is not None:
        counts = counts.reindex(with_extras(order, counts.index)).fillna(0).astype(int)
    elif horizontal:
        counts = counts.sort_values()
    data = counts.rename_axis("label").reset_index(name="people")

    if horizontal:
        if order is not None:
            data = data.iloc[::-1]                        # first item in `order` at the top
        extra_lines = sum(wrap(str(x), LABEL_WIDTH).count("<br>") for x in data["label"])
        data["label"] = [wrap(str(x), LABEL_WIDTH) for x in data["label"]]   # long labels wrap instead of being cut off
        fig = px.bar(data, x="people", y="label", orientation="h", text="people")
        fig.update_traces(hovertemplate="%{y}: %{x} people<extra></extra>")
        fig.update_xaxes(visible=False)
        fig.update_yaxes(tickfont=dict(color="#4b5563"), ticksuffix="  ")
        height = height or max(140, 34 * len(data) + 14 * extra_lines + 20)
        fig.update_layout(bargap=0.38)
    else:
        fig = px.bar(data, x="label", y="people", text="people")
        fig.update_traces(hovertemplate="%{x}: %{y} people<extra></extra>")
        fig.update_yaxes(visible=False)
        fig.update_xaxes(tickfont=dict(color="#4b5563"), type="category")   # "09" stays a label, not a number
        height = height or 260
        fig.update_layout(bargap=0.45)

    fig.update_traces(marker_color=colour, textposition="outside", cliponaxis=False,
                      textfont=dict(color=INK, size=12))
    return style(fig, height)


def donut(series, order, height=300):
    """Donut chart with the total in the middle and percentages in the legend."""
    counts = series.value_counts()
    counts = counts.reindex(with_extras(order, counts.index)).fillna(0).astype(int)
    counts = counts[counts > 0]
    if counts.empty:
        return None
    share = counts / counts.sum() * 100
    names = [f"{name}  <b>{pct:.0f}%</b>" if pct >= 1 else f"{name}  <b>&lt;1%</b>"
             for name, pct in share.items()]

    fig = go.Figure(go.Pie(
        labels=names, values=counts.values, hole=0.64, sort=False, direction="clockwise",
        marker=dict(colors=(DONUT_COLOURS * 3)[:len(counts)], line=dict(color="white", width=2)),
        textinfo="none", customdata=counts.index,
        hovertemplate="%{customdata}: %{value} people<extra></extra>",
    ))
    fig.add_annotation(text=f"<b>{counts.sum()}</b><br><span style='font-size:12px;color:{MUTED}'>people</span>",
                       showarrow=False, font=dict(family=FONT, size=22, color=INK))
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=20, b=20), paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, color=INK, size=13), showlegend=True, hoverlabel=HOVER,
        legend=dict(orientation="v", x=1.0, xanchor="left", y=0.5, yanchor="middle", font=dict(size=13)),
    )
    return fig


def grouped_bar(labels, series, colours, height):
    """Horizontal bars side by side. series = {"name": values, ...}. Hover shows every value for the row."""
    names = list(series)
    labels = [wrap(str(x), LABEL_WIDTH) for x in labels]
    values = [list(v) for v in series.values()]
    row_values = list(zip(*values, strict=True))           # every value for each row, for the hover
    hover = "<b>%{y}</b>" + "".join(f"<br>{n}: %{{customdata[{i}]}}" for i, n in enumerate(names)) + "<extra></extra>"

    fig = go.Figure()
    for name, vals, colour in zip(names, values, colours, strict=True):
        fig.add_bar(y=labels, x=vals, name=name, orientation="h", marker_color=colour, text=vals,
                    customdata=row_values, hovertemplate=hover)
    fig.update_traces(textposition="outside", cliponaxis=False, textfont=dict(size=13, color=INK))
    style(fig, height)
    fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.08, showlegend=True,
                      legend=dict(orientation="h", y=1.08, x=0, traceorder="reversed", font=dict(size=13)),
                      margin=dict(l=0, r=44, t=30, b=6))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(ticksuffix="  ", tickfont=dict(color=INK, size=14))
    return fig


LABEL_WIDTH = 26


def percent_bars(percent, counts, height=None):
    """Horizontal bars of percentages, one per row (a heatmap column for small screens).
    percent and counts are Series with the same index."""
    percent = percent.sort_values()
    counts = counts.reindex(percent.index)
    labels = [wrap(str(x), LABEL_WIDTH) for x in percent.index]
    fig = go.Figure(go.Bar(
        y=labels, x=percent.values, orientation="h", marker_color=BLUE,
        text=[f"{p:.0f}%" for p in percent.values], customdata=counts.values,
        hovertemplate="%{y}: %{customdata} people (%{x:.0f}%)<extra></extra>"))
    fig.update_traces(textposition="outside", cliponaxis=False, textfont=dict(size=12, color=INK))
    style(fig, height or 34 * len(percent) + 14 * sum(x.count("<br>") for x in labels) + 30)
    fig.update_layout(bargap=0.38, margin=dict(l=0, r=44, t=6, b=6))
    fig.update_xaxes(visible=False, range=[0, max(percent.max() * 1.18, 10)])
    fig.update_yaxes(ticksuffix="  ", tickfont=dict(color="#4b5563"))
    return fig


def wrap(label, width=14):
    """Break a long label into lines of about `width` characters."""
    lines, line = [], ""
    for word in label.split():
        if line and len(line) + len(word) + 1 > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return "<br>".join(lines + [line])


def heatmap(percent, counts, row_height=46, label_space=190):
    # full names for the hover box; wrapped names for the axes
    activity = np.broadcast_to(np.array(percent.columns), percent.shape)
    college = np.broadcast_to(np.array(percent.index)[:, None], percent.shape)
    fig = go.Figure(go.Heatmap(
        z=percent.values, x=[wrap(c) for c in percent.columns], y=[wrap(r, 26) for r in percent.index],
        text=percent.round(0).astype(int).astype(str) + "%", texttemplate="%{text}",
        textfont=dict(size=12), customdata=np.dstack([counts.values, activity, college]),
        xgap=3, ygap=3, showscale=False,
        colorscale=["#f3f7fd", "#b7d3f6", "#5598e7", "#1c5cab", "#0d366b"],
        hovertemplate="<b>%{customdata[2]}</b><br>%{customdata[1]}: %{customdata[0]} people (%{z:.0f}%)"
                      "<extra></extra>",
    ))
    style(fig, row_height * len(percent) + 90)
    # same space on both sides so the grid sits in the middle of the card
    fig.update_layout(margin=dict(l=label_space, r=label_space, t=80, b=6))
    fig.update_xaxes(side="top", tickangle=0, tickfont=dict(color="#4b5563", size=11.5))
    fig.update_yaxes(ticksuffix="  ", tickfont=dict(color="#4b5563", size=12), autorange="reversed",
                     automargin=False)
    return fig


def timeline(daily, reminders=(), height=360):
    """Daily responses as bars, running total as a line, optional reminder dates as dashed lines."""
    fig = go.Figure()
    fig.add_bar(x=daily["day"], y=daily["responses"], name="Registrations that day", marker_color=LIGHT_BLUE,
                hovertemplate="%{x|%d %b %Y}: %{y} registrations<extra></extra>")
    fig.add_scatter(x=daily["day"], y=daily["total"], name="Running total", yaxis="y2", mode="lines",
                    line=dict(color=ORANGE, width=2.5),
                    hovertemplate="%{x|%d %b %Y}: %{y} in total<extra></extra>")
    for d in reminders:
        fig.add_vline(x=d, line_dash="dash", line_color=MUTED, line_width=1.2)
        fig.add_annotation(x=d, y=1.02, yref="paper", text="Reminder", showarrow=False,
                           font=dict(size=11, color=MUTED), yanchor="bottom")
    style(fig, height)
    fig.update_layout(showlegend=True, barcornerradius=3, bargap=0.25,
                      legend=dict(orientation="h", y=1.14, x=0, font=dict(size=13)),
                      margin=dict(l=0, r=0, t=40, b=6),
                      yaxis2=dict(overlaying="y", side="right", showgrid=False, zeroline=False,
                                  rangemode="tozero", tickfont=dict(color=ORANGE)))
    fig.update_yaxes(tickfont=dict(color="#4b5563"), selector=dict(overlaying=None))
    fig.update_xaxes(tickformat="%d %b", tickfont=dict(color="#4b5563"))
    return fig


CLUSTER_COLOURS = [BLUE, ORANGE, "#1baf7a", "#eda100", "#8b5cf6", "#e0559a", "#14b8c4", "#9ca3af"]


def network_chart(G, pos, positions, partners, height=None):
    """Interest network: dot size = people, line width = people listing both, colour = cluster."""
    fig = go.Figure()

    # links, in three thickness bands (Plotly draws one width per trace)
    weights = [d["weight"] for _, _, d in G.edges(data=True)]
    cuts = np.quantile(weights, [0.5, 0.85]) if weights else [0, 0]
    for band, (width, alpha) in enumerate([(0.8, 0.22), (1.8, 0.32), (3.2, 0.45)]):
        xs, ys = [], []
        for a, b, d in G.edges(data=True):
            level = 0 if d["weight"] <= cuts[0] else 1 if d["weight"] <= cuts[1] else 2
            if level == band:
                xs += [pos[a][0], pos[b][0], None]
                ys += [pos[a][1], pos[b][1], None]
        fig.add_scatter(x=xs, y=ys, mode="lines", hoverinfo="skip", showlegend=False,
                        line=dict(width=width, color=f"rgba(100,116,139,{alpha})"))

    # dots, one trace per label position so labels can sit above or below
    biggest = max(G.nodes[n]["count"] for n in G.nodes)
    for where in ("bottom center", "top center"):
        nodes = [n for n in G.nodes if positions[n] == where]
        if not nodes:
            continue
        hover = []
        for n in nodes:
            with_ = "<br>".join(f"&nbsp;&nbsp;{escape(p)} ({w})" for p, w in partners(G, n))
            hover.append(f"<b>{escape(n)}</b><br>{G.nodes[n]['count']} people<br>"
                         f"<span style='color:{MUTED}'>Often listed with:</span><br>{with_}")
        fig.add_scatter(
            x=[pos[n][0] for n in nodes], y=[pos[n][1] for n in nodes], mode="markers+text",
            text=[n for n in nodes], textposition=where, showlegend=False,
            textfont=dict(size=11.5, color="#374151"),
            marker=dict(size=[12 + 26 * (G.nodes[n]["count"] / biggest) ** 0.7 for n in nodes],
                        color=[CLUSTER_COLOURS[G.nodes[n]["cluster"] % len(CLUSTER_COLOURS)] for n in nodes],
                        line=dict(color="white", width=1.5), opacity=0.92),
            hovertext=hover, hovertemplate="%{hovertext}<extra></extra>",
        )

    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    x_range = [min(min(xs) - 0.6, -0.1), max(max(xs) + 0.6, 6.1)]   # at least the card width, + label room
    y_range = [min(ys) - 0.3, max(ys) + 0.2]
    # same scale on both axes, so the picture isn't squashed; height follows the shape
    height = height or int(20 + 900 * (y_range[1] - y_range[0]) / (x_range[1] - x_range[0]))
    style(fig, max(360, min(height, 1400)))
    fig.update_xaxes(visible=False, range=x_range)
    fig.update_yaxes(visible=False, range=y_range, scaleanchor="x", scaleratio=1)
    fig.update_layout(margin=dict(l=0, r=0, t=6, b=6), dragmode="pan")
    return fig
