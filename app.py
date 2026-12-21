import os
import secrets
from datetime import date
from pathlib import Path

from flask import Flask, render_template, request, send_from_directory, session

from analytics import charts
from analytics.analysis import Result, Settings, analyze
from analytics.fmt import money, num, pct
from analytics.loader import DataError, Dataset, load_demo, load_files, parse_number
from analytics.models import Period, group_name

BASE = Path(__file__).parent
SAMPLE_DIR = BASE / "sample_data"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(16)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024     
app.jinja_env.filters.update(money=money, num=num, pct=pct, gname=group_name)

DEMO = load_demo(SAMPLE_DIR)
UPLOADED: dict = {}          

TABS = ("overview", "groups", "charts", "data")
CHARTS = ("monthly", "groupcmp", "ratios", "sens", "losses")

DEFAULT_A = (date(2026, 1, 1), date(2026, 6, 30))
DEFAULT_B = Period(date(2026, 7, 1), date(2026, 12, 31))


ROWS = [
    ("Договорів у періоді", "contracts", "int"),
    ("Страхових випадків", "claims", "int"),
    ("Зароблені премії, грн", "earned_premium", "money"),
    ("Витрати на вимоги (виплати й резерви), грн", "losses", "money"),
    ("Витрати на комісії, грн", "earned_commission", "money"),
    ("Експозиція, договірних років", "exposure", "4"),
    ("Частота випадків, договірний рік", "frequency", "3"),
    ("Середня сума вимоги, грн", "avg_loss", "money"),
    ("Коефіцієнт витрат (за випадками), %", "loss_ratio", "2"),
    ("Частка витрат на комісії, %", "expense_ratio", "2"),
    ("Комбінований коефіцієнт, %", "combined_ratio", "2"),
    ("Технічний результат, грн", "tech_result", "money"),
    ("Фінансовий результат, грн", "fin_result", "money"),
]


def current_dataset(reset: bool = False) -> Dataset:

    sid = session.setdefault("sid", secrets.token_hex(8))
    if reset:
        UPLOADED.pop(sid, None)
    return UPLOADED.get(sid, DEMO)


def _date(text: str, name: str, errors: list, fallback: date) -> date:

    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        errors.append(f"{name}: вкажіть коректну дату.")
        return fallback


def read_form(ds: Dataset, form) -> tuple:
    
    errors = []
    a0 = _date(form.get("a_start", DEFAULT_A[0].isoformat()), "Початок періоду", errors, DEFAULT_A[0])
    a1 = _date(form.get("a_end", DEFAULT_A[1].isoformat()), "Кінець періоду", errors, DEFAULT_A[1])
    if a1 < a0 or (a1 - a0).days > 3660:
        errors.append("Період має бути коректним і не довшим за 10 років - використано період за замовчуванням.")
        a0, a1 = DEFAULT_A
    period_a = Period(a0, a1)

    period_b = None
    if form.get("compare"):
        b0 = _date(form.get("b_start"), "Початок другого періоду", errors, a0)
        b1 = _date(form.get("b_end"), "Кінець другого періоду", errors, a1)
        if b1 < b0 or (b1 - b0).days > 3660:
            errors.append("Другий період: кінець раніше за початок або період довший за 10 років - порівняння вимкнено.")
        elif b0 == period_a.start and b1 == period_a.end:
            errors.append("Другий період не може повністю збігатися з першим - порівняння вимкнено.")
        else:
            period_b = Period(b0, b1)

    group = None
    raw_group = form.get("group", "all")
    if raw_group != "all":
        try:
            group = int(raw_group)
            if group not in {c.group for c in ds.contracts}:
                group = None
        except ValueError:
            group = None

    rate = ds.default_rate
    if "rate" in form:
        try:
            raw_rate = parse_number(form["rate"])
            rate = raw_rate / 100
            if not (0.0 <= rate <= 1.0):
                raise ValueError
        except ValueError:
            errors.append("Ставка r має бути від 0 до 100 %.")
            rate = ds.default_rate

    reserve_days = 90
    if "reserve_days" in form:
        try:
            raw_days = parse_number(form["reserve_days"])
            if not raw_days.is_integer() or not (0 <= raw_days <= 3650):
                raise ValueError
            reserve_days = int(raw_days)
        except ValueError:
            errors.append("Строк виплати резерву за замовчуванням - ціле число днів від 0 до 3650.")
            reserve_days = 90

    return Settings(period_a, period_b, group, rate, reserve_days), errors


def build_charts(res: Result) -> dict:

    s, m = res.settings, res.metrics_a
    items = [(s.period_a.label(), m)]
    if res.metrics_b:
        items.append((s.period_b.label(), res.metrics_b))
    return {
        "monthly": charts.monthly_chart(res.monthly),
        "monthly_b": charts.monthly_chart(res.monthly_b) if res.monthly_b else None,
       "groupcmp": charts.groups_chart(res.groups, res.group_label if s.group is not None else None),
        "groupcmp_b": (
            charts.groups_chart(res.groups_b, res.group_label if s.group is not None else None)
            if res.groups_b
            else None
        ),
        "ratios": charts.ratios_chart(items),
        "sens": charts.sensitivity_chart(res.sensitivity, s.rate, m.fin_result),
        "sens_b": (
            charts.sensitivity_chart(res.sensitivity_b, s.rate, res.metrics_b.fin_result)
            if (res.metrics_b and res.sensitivity_b)
            else None
        ),
        "losses": charts.losses_chart(m.loss_values, m.avg_loss, m.std),
        "losses_b": (
            charts.losses_chart(
                res.metrics_b.loss_values, res.metrics_b.avg_loss, res.metrics_b.std
            )
            if res.metrics_b
            else None
        ),
    }


@app.route("/", methods=["GET", "POST"])
def index():

    errors, notices = [], []
    ds = current_dataset(reset=request.form.get("action") == "reset")
    if request.form.get("action") == "reset":
        notices.append("Повернуто демонстраційні дані.")

    if request.method == "POST":
        f_contracts, f_claims = request.files.get("contracts"), request.files.get("claims")
        if (f_contracts and f_contracts.filename) or (f_claims and f_claims.filename):
            try:
                if not (f_contracts and f_contracts.filename and f_claims and f_claims.filename):
                    raise DataError("Завантажте обидві таблиці: договори та страхові випадки.")
                ds = load_files(f_contracts, f_claims)
                UPLOADED[session.setdefault("sid", secrets.token_hex(8))] = ds
                notices.append(f"Дані завантажено: {ds.source}.")
            except DataError as exc:
                errors.extend(str(exc).split("\n"))
                ds = current_dataset()

    form = request.form if request.method == "POST" else {}
    settings, form_errors = read_form(ds, form)
    errors.extend(form_errors)

    res = analyze(ds, settings)
    tab = request.form.get("tab", "overview")
    if tab not in TABS:
        tab = "overview"
    chart = request.form.get("chart", "monthly")
    if chart not in CHARTS:
        chart = "monthly"

    return render_template(
        "index.html", ds=ds, res=res, s=settings, m=res.metrics_a, charts=build_charts(res),
        errors=errors, notices=notices, tab=tab, chart=chart, rows=ROWS,
        b_start=request.form.get("b_start") or DEFAULT_B.start.isoformat(),
        b_end=request.form.get("b_end") or DEFAULT_B.end.isoformat(),
        groups=sorted({c.group for c in ds.contracts}),
    )


@app.route("/sample/<name>")
def sample(name):

    if name not in ("contracts.csv", "claims.csv"):
        return ("Не знайдено", 404)
    return send_from_directory(SAMPLE_DIR, name, as_attachment=True)


if __name__ == "__main__":
    app.run(debug=True)