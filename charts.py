import io
import math
from typing import Optional

import matplotlib
matplotlib.use("Agg")
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter
from markupsafe import Markup


DARK, YELLOW, GREEN, GRAY = "#23262b", "#f5b800", "#3f8f6b", "#9aa5b1"
INK = "#1b1d21"

matplotlib.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
    "axes.edgecolor": GRAY, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#e8e4da", "grid.linewidth": 0.8, "axes.axisbelow": True,
})

_thousands = FuncFormatter(lambda v, _: f"{v:,.0f}".replace(",", "\u00a0"))


def _money(v: float) -> str:

    return f"{v:,.0f}".replace(",", "\u00a0")


def _new(width=7.2, height=3.6):

    fig = Figure(figsize=(width, height))
    return fig, fig.subplots()


def _to_svg(fig, salt: str) -> Markup:
    
    matplotlib.rcParams["svg.hashsalt"] = salt
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    svg = buf.getvalue()
    return Markup(svg[svg.index("<svg"):])


def _empty(fig, ax, text="Немає даних для побудови"):

    ax.axis("off")
    ax.text(0.5, 0.5, text, ha="center", va="center", color=GRAY, transform=ax.transAxes)


def _labels(ax, bars, fmt="{:,.0f}"):

    for b in bars:
        h = b.get_height()
        if h:
            ax.annotate(fmt.format(h).replace(",", "\u00a0"), (b.get_x() + b.get_width() / 2, h),
                        ha="center", va="bottom" if h >= 0 else "top", fontsize=8,
                        xytext=(0, 2 if h >= 0 else -2), textcoords="offset points")


def monthly_chart(monthly: list) -> Markup:
    
    n = len(monthly)
    fig, ax = _new(width=7.2 + min(n, 48) * 0.08)
    if not monthly or not any(r["premium"] or r["losses"] for r in monthly):
        _empty(fig, ax)
        return _to_svg(fig, "monthly")
    x = list(range(n))
    w = 0.26
    ax.bar([i - w for i in x], [r["premium"] for r in monthly], w, color=DARK, label="Зароблені премії")
    ax.bar(x, [r["losses"] for r in monthly], w, color=YELLOW, label="Витрати на вимоги")
    ax.bar([i + w for i in x], [r["commission"] for r in monthly], w, color="#6c757d", label="Витрати на комісії")
    ax.plot(x, [r["premium"] - r["losses"] - r["commission"] for r in monthly],
            color=GREEN, marker="o", markersize=6 if n <= 18 else 3,
            linewidth=1.8 if n <= 18 else 1.2, label="Технічний результат")
    step = -(-n // 12)                      
    ticks = x[::step]
    ax.set_xticks(ticks, [monthly[i]["label"] for i in ticks],
                  rotation=0 if n <= 8 else 45, ha="center" if n <= 8 else "right")
    ax.yaxis.set_major_formatter(_thousands)
    ax.set_ylabel("грн")
    ax.legend(frameon=False, ncols=4, loc="upper center", bbox_to_anchor=(0.5, 1.14))
    return _to_svg(fig, "monthly")


def groups_chart(groups: dict, only_group: Optional[str] = None) -> Markup:
    
    fig, ax = _new()
    base_items = [(k, v) for k, v in groups.items() if k not in ("Загалом", "Усього")]
    if only_group is not None:
        filtered = [(k, v) for k, v in base_items if k == only_group]
        items = filtered if filtered else base_items
    else:
        items = base_items
    if not items:
        _empty(fig, ax)
        return _to_svg(fig, "groups")
    series = [
        ("Зароблені премії", "earned_premium", DARK),
        ("Витрати на вимоги", "losses", YELLOW),
        ("Витрати на комісії", "earned_commission", "#6c757d"),
        ("Технічний результат", "tech_result", GREEN),
    ]
    w = 0.20
    for k, (title, attr, color) in enumerate(series):
        bars = ax.bar([i + (k - 1.5) * w for i in range(len(items))],
                      [getattr(m, attr) for _, m in items], w, color=color, label=title)
        _labels(ax, bars)
    ax.set_xticks(range(len(items)), [name for name, _ in items])
    ax.yaxis.set_major_formatter(_thousands)
    ax.set_ylabel("грн")
    ax.legend(frameon=False, ncols=4, loc="upper center", bbox_to_anchor=(0.5, 1.14))
    return _to_svg(fig, "groups")


def ratios_chart(items: list) -> Markup:
    
    fig, ax = _new()
    items = [(t, m) for t, m in items if m.combined_ratio is not None]
    if not items:
        _empty(fig, ax)
        return _to_svg(fig, "ratios")
    names = [("Витрати за випадками, %", "loss_ratio", YELLOW), ("Витрати на комісії, %", "expense_ratio", GRAY),
             ("Комбінований коефіцієнт", "combined_ratio", DARK)]
    w = 0.8 / len(items)
    max_val = 100.0
    for k, (title, m) in enumerate(items):
        vals = [getattr(m, attr) for _, attr, _ in names]
        max_val = max(max_val, max(vals))
        bars = ax.bar([i + (k - (len(items) - 1) / 2) * w for i in range(3)],
                      vals, w * 0.92,
                      color=[c for _, _, c in names], alpha=1 - 0.45 * k, label=title)
        _labels(ax, bars, "{:.1f}%")
    ax.axhline(100, color=INK, linewidth=0.8, linestyle="--")
    ax.set_ylim(top=max_val * 1.14)
    ax.set_xticks(range(3), [n for n, _, _ in names])
    ax.set_ylabel("% від зароблених премій")
    return _to_svg(fig, "ratios")


def sensitivity_chart(points: list, rate: float, fin_result: float) -> Markup:
    
    fig, ax = _new()
    if not points:
        _empty(fig, ax)
        return _to_svg(fig, "sens")
    ax.plot([r * 100 for r, _ in points], [v for _, v in points], color=DARK, linewidth=2)
    ax.scatter([rate * 100], [fin_result], color=YELLOW, edgecolors=DARK, zorder=3, s=70)
    ax.annotate(f"ставка {rate * 100:.1f}%\n{_money(fin_result)} грн",
                (rate * 100, fin_result), xytext=(12, -34), textcoords="offset points", fontsize=9)
    ax.yaxis.set_major_formatter(_thousands)
    ax.set_xlabel("Річна ставка, %")
    ax.set_ylabel("Фінансовий результат, грн")
    return _to_svg(fig, "sens")


def losses_chart(values: list, mean, std) -> Markup:
    
    fig, ax = _new()
    if not values:
        _empty(fig, ax)
        return _to_svg(fig, "losses")

    if len(values) <= 20:
        bars = ax.bar(range(1, len(values) + 1), sorted(values, reverse=True), color=DARK, width=0.6)
        _labels(ax, bars)
        ax.set_xticks(range(1, len(values) + 1))
        ax.set_xlabel("Випадки (за спаданням суми вимоги)")
        ax.set_ylabel("грн")
        ax.yaxis.set_major_formatter(_thousands)
        ax.axhline(mean, color=YELLOW, linewidth=1.8, label=f"середня сума {_money(mean)} грн")
        if std:
            ax.axhspan(max(mean - std, 0), mean + std, color=YELLOW, alpha=0.18, label="типовий розкид")
    else:
        arr = np.asarray(values, dtype=float)
        cap = float(np.percentile(arr, 95))
        main, extra = arr[arr <= cap], arr[arr > cap]
        bins = int(min(20, max(8, round(math.sqrt(len(main))))))
        ax.hist(main, bins=np.linspace(0, cap, bins + 1), color=DARK, edgecolor="white")
        ax.set_xlim(0, cap)
        ax.xaxis.set_major_formatter(_thousands)
        ax.set_xlabel("Сума вимоги, грн")
        ax.set_ylabel("Кількість вимог")
        median = float(np.median(arr))
        ax.axvline(median, color=YELLOW, linewidth=2, label=f"типова сума (медіана) {_money(median)} грн")
        if mean <= cap:
            ax.axvline(mean, color=GREEN, linewidth=1.5, linestyle="--", label=f"середня сума {_money(mean)} грн")
        if extra.size:
            ax.plot([], [], " ", label=f"ще {extra.size} вимог понад {_money(cap)} грн "
                                      f"(найбільша {_money(arr.max())} грн)")
    ax.legend(frameon=False, loc="upper right", fontsize=9)
    return _to_svg(fig, "losses")