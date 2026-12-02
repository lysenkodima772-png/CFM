"""Діаграми для сторінки: Python (matplotlib) малює їх як SVG, шаблон лише вставляє результат."""
import io

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter
from markupsafe import Markup

INK, BLUE, AMBER, GREEN, GRAY = "#1f2d3a", "#2a6f97", "#d08a2e", "#3f8f6b", "#9aa5b1"

matplotlib.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
    "axes.edgecolor": GRAY, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#e3e7eb", "grid.linewidth": 0.8, "axes.axisbelow": True,
})

_thousands = FuncFormatter(lambda v, _: f"{v:,.0f}".replace(",", "\u00a0"))


def _new(width=7.2, height=3.6):
    fig = Figure(figsize=(width, height))
    return fig, fig.subplots()


def _to_svg(fig, salt: str) -> Markup:
    """Для того, щоб кілька вбудованих SVG не конфліктували, кожному задаємо власну «сіль» id."""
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
    """Премії та збитки в часі (за місяцями)."""
    fig, ax = _new()
    if not monthly or not any(r["premium"] or r["losses"] for r in monthly):
        _empty(fig, ax)
        return _to_svg(fig, "monthly")
    x = range(len(monthly))
    w = 0.38
    ax.bar([i - w / 2 for i in x], [r["premium"] for r in monthly], w, color=BLUE, label="Зароблені премії")
    ax.bar([i + w / 2 for i in x], [r["losses"] for r in monthly], w, color=AMBER, label="Збитки (S + R)")
    ax.plot(list(x), [r["premium"] - r["losses"] - r["commission"] for r in monthly],
            color=GREEN, marker="o", linewidth=1.8, label="Технічний результат")
    ax.set_xticks(list(x), [r["label"] for r in monthly])
    ax.yaxis.set_major_formatter(_thousands)
    ax.set_ylabel("грн")
    ax.legend(frameon=False, ncols=3, loc="upper center", bbox_to_anchor=(0.5, 1.14))
    return _to_svg(fig, "monthly")


def groups_chart(groups: dict) -> Markup:
    """Порівняння страхових груп: премії, збитки, технічний результат."""
    fig, ax = _new()
    items = [(k, v) for k, v in groups.items() if k != "Загалом"]
    if not items:
        _empty(fig, ax)
        return _to_svg(fig, "groups")
    series = [("Зароблені премії", "earned_premium", BLUE), ("Збитки (S + R)", "losses", AMBER),
              ("Технічний результат", "tech_result", GREEN)]
    w = 0.26
    for k, (title, attr, color) in enumerate(series):
        bars = ax.bar([i + (k - 1) * w for i in range(len(items))],
                      [getattr(m, attr) for _, m in items], w, color=color, label=title)
        _labels(ax, bars)
    ax.set_xticks(range(len(items)), [name for name, _ in items])
    ax.yaxis.set_major_formatter(_thousands)
    ax.set_ylabel("грн")
    ax.legend(frameon=False, ncols=3, loc="upper center", bbox_to_anchor=(0.5, 1.14))
    return _to_svg(fig, "groups")


def ratios_chart(items: list) -> Markup:
    """Динаміка коефіцієнтів LR, ER, CR за періодами. items = [(підпис, Metrics), ...]."""
    fig, ax = _new()
    items = [(t, m) for t, m in items if m.combined_ratio is not None]
    if not items:
        _empty(fig, ax)
        return _to_svg(fig, "ratios")
    names = [("LR, збитковість", "loss_ratio", AMBER), ("ER, витрати", "expense_ratio", GRAY),
             ("CR, комбінований", "combined_ratio", BLUE)]
    w = 0.8 / len(items)
    for k, (title, m) in enumerate(items):
        bars = ax.bar([i + (k - (len(items) - 1) / 2) * w for i in range(3)],
                      [getattr(m, attr) for _, attr, _ in names], w * 0.92,
                      color=[c for _, _, c in names], alpha=1 - 0.45 * k, label=title)
        _labels(ax, bars, "{:.1f}%")
    ax.axhline(100, color=INK, linewidth=0.8, linestyle="--")
    ax.set_xticks(range(3), [n for n, _, _ in names])
    ax.set_ylabel("% від зароблених премій")
    if len(items) > 1:
        ax.legend(frameon=False, loc="upper right")
    return _to_svg(fig, "ratios")


def sensitivity_chart(points: list, rate: float, fin_result: float) -> Markup:
    """Фінансовий результат залежно від річної ставки r; окремо позначена поточна ставка."""
    fig, ax = _new()
    if not points:
        _empty(fig, ax)
        return _to_svg(fig, "sens")
    ax.plot([r * 100 for r, _ in points], [v for _, v in points], color=BLUE, linewidth=2)
    ax.scatter([rate * 100], [fin_result], color=AMBER, zorder=3, s=55)
    ax.annotate(f"r = {rate * 100:.1f}%\n{fin_result:,.0f} грн".replace(",", "\u00a0"),
                (rate * 100, fin_result), xytext=(12, -34), textcoords="offset points", fontsize=9)
    ax.yaxis.set_major_formatter(_thousands)
    ax.set_xlabel("Річна ставка r, %")
    ax.set_ylabel("Фінансовий результат, грн")
    return _to_svg(fig, "sens")


def losses_chart(values: list, mean, std) -> Markup:
    """Розподіл сум збитків: стовпчик на випадок (до 20), інакше гістограма."""
    fig, ax = _new()
    if not values:
        _empty(fig, ax)
        return _to_svg(fig, "losses")
    if len(values) <= 20:
        bars = ax.bar(range(1, len(values) + 1), sorted(values, reverse=True), color=BLUE, width=0.6)
        _labels(ax, bars)
        ax.set_xticks(range(1, len(values) + 1))
        ax.set_xlabel("Випадки (за спаданням суми)")
        ax.axhline(mean, color=AMBER, linewidth=1.6, label=f"середнє {mean:,.0f} грн".replace(",", "\u00a0"))
        if std:
            ax.axhspan(mean - std, mean + std, color=AMBER, alpha=0.15, label="± 1 станд. відхилення")
    else:
        ax.hist(values, bins=10, color=BLUE, edgecolor="white")
        ax.axvline(mean, color=AMBER, linewidth=1.6, label=f"середнє {mean:,.0f} грн".replace(",", "\u00a0"))
        ax.set_xlabel("Сума збитку, грн")
        ax.set_ylabel("Кількість випадків")
    if len(values) <= 20:
        ax.set_ylabel("грн")
        ax.yaxis.set_major_formatter(_thousands)
    ax.legend(frameon=False, loc="upper right")
    return _to_svg(fig, "losses")