# SPDX-License-Identifier: MIT
"""Plotly figure builders for the publication forest plots, frontier plots and confusion matrices."""

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

_tier_order = ['Flagship', 'Fast', 'Open']
_grp_col = {'Flagship':'#2166ac','Fast':'#d6604d','Open':'#4dac26'}

# Common log-axis limits and explicit decimal labels for the two POR figures.
POR_LIMITS = (0.25, 11.0)
POR_TICKS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)

def _fmt_p_jama(p):
    # NaN / None → degenerate, no reliable p-value
    if p is None or (isinstance(p, float) and np.isnan(p)):
        return "—"
    if p < 0.001: return "<.001"
    if p < 0.01: return f"{p:.3f}"[1:]   # e.g. .004
    if p > 0.99: return ">.99"
    return f"{p:.2f}"[1:]                  # e.g. .03


def _build_jama_forest(rows_list, panel_title, flip_sign=False, invert_direction_labels=False):
    """Build a JAMA-style integrated table + forest plot.
    Single-axis approach: table columns via annotations on the left,
    forest points on the right, all sharing one y-axis."""
    if not rows_list:
        return None
    import copy
    rows = [copy.deepcopy(r) for r in rows_list]
    if flip_sign:
        for r in rows:
            rd_orig, lo_orig, hi_orig = r["rd"], r["ci_lo"], r["ci_hi"]
            r["rd"], r["ci_lo"], r["ci_hi"] = -rd_orig, -hi_orig, -lo_orig

    # Fixed model display order within each tier
    _model_order = {
        "Flagship": ["Gemini 3 Pro", "Grok 4", "Claude Sonnet 4.5", "GPT-5.2 Pro"],
        "Fast": ["Gemini 3 Flash", "Grok 4 Fast", "Claude Haiku 4.5", "GPT-5.2"],
        "Open": ["GLM 4.7", "Kimi K2", "DeepSeek V3.2", "Qwen3 235B"],
    }
    ordered = []
    for tier in _tier_order:
        tier_rows = [r for r in rows if r["tier"] == tier]
        pooled = [r for r in tier_rows if r["level"] == "pooled"]
        models_in_tier = [r for r in tier_rows if r["level"] == "model"]
        # Sort by fixed order
        order_list = _model_order.get(tier, [])
        order_map = {name: i for i, name in enumerate(order_list)}
        models_in_tier.sort(key=lambda x: order_map.get(x["comparison"], 99))
        ordered.extend(pooled + models_in_tier)

    # Build display rows with spacers for tier separators
    display_rows = []
    current_tier = None
    for r in ordered:
        if current_tier is not None and r["tier"] != current_tier:
            display_rows.append(None)  # spacer
        current_tier = r["tier"]
        display_rows.append(r)

    n_display = len(display_rows)

    fig = go.Figure()

    # Colours – print-friendly (white background for PNG export)
    _tcol = {"Flagship": "#2166ac", "Fast": "#d6604d", "Open": "#4dac26"}
    _pcol = "#000000"
    _txt_col = "#333333"
    _txt_bold = "#000000"
    _hdr_col = "#555555"

    y_idx = 0
    for dr in display_rows:
        if dr is None:
            y_idx += 0.6  # compact tier gap
            continue

        is_pooled = dr["level"] == "pooled"
        color = _pcol if is_pooled else _tcol.get(dr["tier"], "#aaa")
        marker_sym = "diamond" if is_pooled else "square"
        marker_sz = 11 if is_pooled else 9
        line_w = 2.2 if is_pooled else 1.5

        # Handle NaN CIs (degenerate: perfect within-vignette agreement)
        _ci_lo_raw = dr["ci_lo"]
        _ci_hi_raw = dr["ci_hi"]
        _is_degenerate = (
            (isinstance(_ci_lo_raw, float) and np.isnan(_ci_lo_raw)) or
            (isinstance(_ci_hi_raw, float) and np.isnan(_ci_hi_raw))
        )
        if _is_degenerate:
            # Zero-width error bar: draws just the dot
            _arr_plus = 0.0
            _arr_minus = 0.0
            _hover_ci = "(—, —)"
        else:
            _arr_plus = _ci_hi_raw - dr["rd"]
            _arr_minus = dr["rd"] - _ci_lo_raw
            _hover_ci = f"({_ci_lo_raw:+.2f}, {_ci_hi_raw:+.2f})"

        # Forest plot point + CI
        fig.add_trace(go.Scatter(
            x=[dr["rd"]], y=[y_idx],
            error_x=dict(type="data", symmetric=False,
                         array=[_arr_plus],
                         arrayminus=[_arr_minus],
                         thickness=line_w, width=0, color=color),
            mode="markers",
            marker=dict(size=marker_sz, color=color, symbol=marker_sym,
                        line=dict(width=1.0, color="#333")),
            showlegend=False,
            hovertemplate=(
                f"RD = {dr['rd']:+.2f} {_hover_ci}"
                f"<extra></extra>"
            ),
        ))

        # --- Table annotations (positioned to the LEFT of the plot using paper coords) ---
        if is_pooled:
            label = f"<b>{dr['tier']}</b>"
        else:
            label = f"&nbsp;&nbsp;{dr['comparison']}"

        c_pct_str = f"{dr['council_pct']:.1f}"
        i_pct_str = f"{dr['comparator_pct']:.1f}"
        p_str = _fmt_p_jama(dr['p'])
        if _is_degenerate:
            rd_str = f"{dr['rd']:+.2f} (—, —)  P=—"
        else:
            rd_str = f"{dr['rd']:+.2f} ({_ci_lo_raw:+.2f}, {_ci_hi_raw:+.2f})  P={p_str}"
        if is_pooled:
            rd_str = f"<b>{rd_str}</b>"

        txt_color = _txt_bold if is_pooled else _txt_col
        _fsz = 11

        # Col 1: label (far left)
        fig.add_annotation(
            x=-0.01, y=y_idx, xref="paper", yref="y",
            text=label, showarrow=False, xanchor="right",
            font=dict(size=_fsz, color=txt_color, family="Arial"),
        )

        # Col 2: RD (95% CI) + p
        fig.add_annotation(
            x=1.01, y=y_idx, xref="paper", yref="y",
            text=rd_str, showarrow=False, xanchor="left",
            font=dict(size=_fsz, color=txt_color, family="Arial"),
        )

        y_idx += 1

    # ── Column headers ──
    header_y = -1.0

    fig.add_annotation(
        x=-0.01, y=header_y, xref="paper", yref="y",
        text="<b>Comparison</b>", showarrow=False, xanchor="right",
        font=dict(size=11, color=_hdr_col, family="Arial"),
    )
    fig.add_annotation(
        x=1.01, y=header_y, xref="paper", yref="y",
        text="<b>RD, % (95% CI)  P</b>", showarrow=False, xanchor="left",
        font=dict(size=11, color=_hdr_col, family="Arial"),
    )

    # Direction labels
    left_label = "<b>Favors Council</b>" if invert_direction_labels else "<b>Favors Individual</b>"
    right_label = "<b>Favors Individual</b>" if invert_direction_labels else "<b>Favors Council</b>"
    # Place direction labels anchored to each side of the zero line
    fig.add_annotation(
        x=0, y=header_y, xref="x", yref="y",
        text=f"← {left_label}", showarrow=False, xanchor="right",
        xshift=-8,
        font=dict(size=10, color="#666", family="Arial"),
    )
    fig.add_annotation(
        x=0, y=header_y, xref="x", yref="y",
        text=f"{right_label} →", showarrow=False, xanchor="left",
        xshift=8,
        font=dict(size=10, color="#666", family="Arial"),
    )

    # Null reference line
    fig.add_vline(x=0, line_dash="solid", line_color="#333", line_width=1.2)

    fig.update_layout(
        title=None,
        height=max(280, int(y_idx * 26) + 50),
        margin=dict(l=160, r=280, t=20, b=30),
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        xaxis=dict(
            title_text="Risk Difference (percentage points)",
            title_font=dict(size=11, color="#333"),
            zeroline=True, zerolinecolor="#333", zerolinewidth=1.2,
            gridcolor="rgba(0,0,0,0.08)", gridwidth=0.5,
            tickfont=dict(color="#333", size=10),
            showline=True, linecolor="#999", linewidth=0.5,
            mirror=False,
        ),
        yaxis=dict(
            visible=False,
            range=[y_idx - 0.3, -1.2],
        ),
    )

    return fig


def _build_jama_forest_por(rows_list, panel_title):
    """JAMA-style forest plot for Proportional Odds Ratios (log scale, null=1)."""
    if not rows_list:
        return None
    import copy
    rows = [copy.deepcopy(r) for r in rows_list]

    _tier_order_por = ["Flagship", "Fast", "Open"]
    _model_order_por = {
        "Flagship": ["Gemini 3 Pro", "Grok 4", "Claude Sonnet 4.5", "GPT-5.2 Pro"],
        "Fast": ["Gemini 3 Flash", "Grok 4 Fast", "Claude Haiku 4.5", "GPT-5.2"],
        "Open": ["GLM 4.7", "Kimi K2", "DeepSeek V3.2", "Qwen3 235B"],
    }
    ordered = []
    for tier in _tier_order_por:
        tier_rows = [r for r in rows if r["tier"] == tier]
        pooled = [r for r in tier_rows if r["level"] == "pooled"]
        models_in_tier = [r for r in tier_rows if r["level"] == "model"]
        order_list = _model_order_por.get(tier, [])
        order_map = {name: i for i, name in enumerate(order_list)}
        models_in_tier.sort(key=lambda x: order_map.get(x["comparison"], 99))
        ordered.extend(pooled + models_in_tier)

    display_rows = []
    current_tier = None
    for r in ordered:
        if current_tier is not None and r["tier"] != current_tier:
            display_rows.append(None)
        current_tier = r["tier"]
        display_rows.append(r)

    fig = go.Figure()

    _tcol = {"Flagship": "#2166ac", "Fast": "#d6604d", "Open": "#4dac26"}
    _pcol = "#000000"
    _txt_col = "#333333"
    _txt_bold = "#000000"
    _hdr_col = "#555555"

    y_idx = 0
    for dr in display_rows:
        if dr is None:
            y_idx += 0.6
            continue

        is_pooled = dr["level"] == "pooled"
        color = _pcol if is_pooled else _tcol.get(dr["tier"], "#aaa")
        marker_sym = "diamond" if is_pooled else "square"
        marker_sz = 11 if is_pooled else 9
        line_w = 2.2 if is_pooled else 1.5

        # Plot on log scale
        fig.add_trace(go.Scatter(
            x=[dr["por"]], y=[y_idx],
            error_x=dict(type="data", symmetric=False,
                         array=[dr["ci_hi"] - dr["por"]],
                         arrayminus=[dr["por"] - dr["ci_lo"]],
                         thickness=line_w, width=0, color=color),
            mode="markers",
            marker=dict(size=marker_sz, color=color, symbol=marker_sym,
                        line=dict(width=1.0, color="#333")),
            showlegend=False,
            hovertemplate=(
                f"POR = {dr['por']:.2f} ({dr['ci_lo']:.2f}, {dr['ci_hi']:.2f})"
                f"<extra></extra>"
            ),
        ))

        if is_pooled:
            label = f"<b>{dr['tier']}</b>"
        else:
            label = f"&nbsp;&nbsp;{dr['comparison']}"

        p_str = _fmt_p_jama(dr['p'])
        por_str = f"{dr['por']:.2f} ({dr['ci_lo']:.2f}, {dr['ci_hi']:.2f})  P={p_str}"
        if is_pooled:
            por_str = f"<b>{por_str}</b>"

        txt_color = _txt_bold if is_pooled else _txt_col
        _fsz = 11

        fig.add_annotation(
            x=-0.01, y=y_idx, xref="paper", yref="y",
            text=label, showarrow=False, xanchor="right",
            font=dict(size=_fsz, color=txt_color, family="Arial"),
        )
        fig.add_annotation(
            x=1.01, y=y_idx, xref="paper", yref="y",
            text=por_str, showarrow=False, xanchor="left",
            font=dict(size=_fsz, color=txt_color, family="Arial"),
        )

        y_idx += 1

    # Column headers
    header_y = -1.0
    fig.add_annotation(
        x=-0.01, y=header_y, xref="paper", yref="y",
        text="<b>Comparison</b>", showarrow=False, xanchor="right",
        font=dict(size=11, color=_hdr_col, family="Arial"),
    )
    fig.add_annotation(
        x=1.01, y=header_y, xref="paper", yref="y",
        text="<b>POR (95% CI)  P</b>", showarrow=False, xanchor="left",
        font=dict(size=11, color=_hdr_col, family="Arial"),
    )

    # Anchor direction labels to opposite sides of the null line.
    null_fraction = -np.log10(POR_LIMITS[0]) / np.log10(POR_LIMITS[1] / POR_LIMITS[0])
    fig.add_annotation(
        x=null_fraction, xshift=-20, y=header_y, xref="paper", yref="y",
        text="← <b>Favors Individual</b>", showarrow=False, xanchor="right",
        font=dict(size=10, color="#666", family="Arial"),
    )
    fig.add_annotation(
        x=null_fraction, xshift=20, y=header_y, xref="paper", yref="y",
        text="<b>Favors Council</b> →", showarrow=False, xanchor="left",
        font=dict(size=10, color="#666", family="Arial"),
    )

    # Null reference line at POR = 1
    fig.add_vline(x=1, line_dash="solid", line_color="#333", line_width=1.2)

    fig.update_layout(
        title=None,
        width=900, height=380,
        margin=dict(l=160, r=280, t=20, b=53.75),
        font=dict(family="Arial"),
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        xaxis=dict(
            title_text="Proportional Odds Ratio (log scale)",
            title_font=dict(size=12, color="#333"),
            title_standoff=20,
            type="log",
            zeroline=False,
            showgrid=False,
            tickfont=dict(color="#333", size=8, family="Arial"),
            tickangle=0,
            automargin=False,
            showline=True, linecolor="#999", linewidth=0.5,
            mirror=False,
            range=np.log10(POR_LIMITS).tolist(),
            tickmode="array",
            tickvals=POR_TICKS,
            ticktext=[f"{value:g}" for value in POR_TICKS],
        ),
        yaxis=dict(
            visible=False,
            range=[y_idx - 0.3, -1.2],
        ),
    )

    return fig


def _pareto_frontier(costs, scores):
    """Return sorted (cost, score) pairs on the Pareto frontier.
    A point is dominated by another with no greater cost and no lower score,
    with a strict improvement in at least one dimension."""
    pts = sorted(zip(costs, scores), key=lambda p: (p[0], -p[1]))
    frontier = []
    max_score = -np.inf
    for c, s in pts:
        if s > max_score:
            frontier.append((c, s))
            max_score = s
    return frontier


def _add_frontier_traces(fig, indiv_df, council_df, x_col, y_col, y_label):
    """Add group-colored individual + council traces to a frontier plot."""
    _shown = set()
    for _, row in indiv_df.iterrows():
        grp = row["Group"]
        col = _grp_col.get(grp, "#888")
        show_leg = grp not in _shown
        _shown.add(grp)
        fig.add_trace(go.Scatter(
            x=[row["_cost"]], y=[row[y_col]],
            mode="markers+text",
            marker=dict(size=10, color=col, symbol="circle",
                        line=dict(width=1, color="black")),
            text=[row["Entity"]],
            textposition="top center",
            textfont=dict(size=8, color=col),
            name=f"{grp} — Individual",
            legendgroup=grp,
            showlegend=show_leg,
            hovertemplate=f"<b>{row['Entity']}</b><br>Cost: ${row['_cost']:.4f}<br>{y_label}: {row[y_col]:.1f}%<extra></extra>",
        ))
    _shown_c = set()
    for _, row in council_df.iterrows():
        grp = row["Group"]
        col = _grp_col.get(grp, "#888")
        show_leg = grp not in _shown_c
        _shown_c.add(grp)
        fig.add_trace(go.Scatter(
            x=[row["_cost"]], y=[row[y_col]],
            mode="markers+text",
            marker=dict(size=14, color=col, symbol="diamond",
                        line=dict(width=1.5, color="black")),
            text=[row["Entity"]],
            textposition="top center",
            textfont=dict(size=9, color=col),
            name=f"{grp} — Council",
            legendgroup=grp,
            showlegend=show_leg,
            hovertemplate=f"<b>{row['Entity']}</b><br>Cost: ${row['_cost']:.4f}<br>{y_label}: {row[y_col]:.1f}%<extra></extra>",
        ))


def render_topn(topn_df, GROUP_META):
    _topn_group_colors = {'Flagship':'#E64B35','Fast':'#3C5488','Open':'#00A087'}
    fig_topn = go.Figure()

    for g in sorted(GROUP_META.keys()):
        short = GROUP_META[g]["short"]
        col = _topn_group_colors[short]

        for is_council, dash, sym, lw in [(True, "solid", "diamond", 2.5),
                                           (False, "dash", "circle", 2)]:
            label = f"Council ({short})" if is_council else f"Individual ({short})"
            edata = topn_df[(topn_df["Entity"] == label)].sort_values("Top-n")
            if edata.empty:
                continue

            # Main line
            fig_topn.add_trace(go.Scatter(
                x=edata["Top-n"], y=edata["Accuracy (%)"],
                mode="lines+markers",
                line=dict(color=col, width=lw, dash=dash),
                marker=dict(size=8 if is_council else 7, color=col, symbol=sym,
                            line=dict(width=1, color="white")),
                name=label,
                hovertemplate=f"<b>{label}</b><br>Top-%{{x}}: %{{y:.1f}}%<extra></extra>",
            ))

    fig_topn.update_layout(
        title="Top-n Diagnostic Rank Accuracy",
        xaxis=dict(title="Top-n", dtick=1, range=[0.8, 5.2]),
        yaxis=dict(title="Accuracy (%)"),
        height=550,
        legend=dict(yanchor="bottom", y=0.02, xanchor="right", x=0.98, font=dict(size=11)),
    )
    return fig_topn


def render_matrices(cms):
    # Build subplot grid: 2 rows × 4 cols
    fig_cm = make_subplots(
        rows=2, cols=4,
        subplot_titles=[t for t, _ in cms] + [""],  # 8th cell empty
        horizontal_spacing=0.07, vertical_spacing=0.20,
    )

    _cm_colorscale = [
        [0.0, "#F7F7F7"], [0.25, "#D1E5F0"], [0.5, "#92C5DE"],
        [0.75, "#4393C3"], [1.0, "#2166AC"],
    ]

    _CM_FONT_SIZE = 11  # consistent label size across all matrices

    for idx, (title, cm_df) in enumerate(cms):
        row = idx // 4 + 1
        col = idx % 4 + 1
        z = cm_df.values
        labels = cm_df.index.tolist()
        col_labels = cm_df.columns.tolist()

        # Annotation text: counts (bold on diagonal)
        annotations = []
        for i in range(z.shape[0]):
            for j in range(z.shape[1]):
                val = int(z[i, j])
                is_diag = (labels[i] == col_labels[j])
                txt = f"<b>{val}</b>" if is_diag else str(val)
                annotations.append(txt)
        text_matrix = np.array(annotations).reshape(z.shape)

        fig_cm.add_trace(
            go.Heatmap(
                z=z,
                x=col_labels,
                y=labels,
                text=text_matrix,
                texttemplate="%{text}",
                textfont=dict(size=_CM_FONT_SIZE),
                colorscale=_cm_colorscale,
                showscale=False,
                hovertemplate=(
                    f"<b>{title}</b><br>"
                    "Primary: %{y}<br>Sensitivity: %{x}<br>Count: %{z}<extra></extra>"
                ),
            ),
            row=row, col=col,
        )

        # Axis formatting — label edge subplots with judge names
        fig_cm.update_xaxes(
            tickangle=45, tickfont=dict(size=_CM_FONT_SIZE - 1), row=row, col=col,
            title_text="Sensitivity (o4-mini)" if row == 2 else "",
            title_font=dict(size=_CM_FONT_SIZE),
        )
        fig_cm.update_yaxes(
            tickfont=dict(size=_CM_FONT_SIZE - 1), row=row, col=col,
            title_text="Primary (Claude)" if col == 1 else "",
            title_font=dict(size=_CM_FONT_SIZE),
        )

    # Hide the empty 4th cell in row 2
    fig_cm.update_xaxes(visible=False, row=2, col=4)
    fig_cm.update_yaxes(visible=False, row=2, col=4)

    # Style subplot titles to match _CM_FONT_SIZE
    for ann in fig_cm.layout.annotations:
        ann.font.size = _CM_FONT_SIZE + 1

    fig_cm.update_layout(
        height=620,
        margin=dict(l=50, r=10, t=50, b=40),
    )

    return fig_cm

