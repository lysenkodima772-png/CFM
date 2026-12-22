from dataclasses import dataclass, field
from typing import Optional

from . import calc
from .fmt import money, num
from .loader import Dataset
from .models import Period, group_name

MIN_CLAIMS_FOR_STABILITY = 5   


@dataclass
class Settings:
    period_a: Period
    period_b: Optional[Period] = None
    group: Optional[int] = None       
    rate: float = 0.165              
    reserve_days: int = 90            


@dataclass
class Result:
    settings: Settings
    group_label: str
    metrics_a: calc.Metrics
    metrics_b: Optional[calc.Metrics]
    groups: dict = field(default_factory=dict)    
    monthly: list = field(default_factory=list)
    sensitivity: list = field(default_factory=list)
    contract_rows: list = field(default_factory=list)
    claim_rows: list = field(default_factory=list)
    conclusion: list = field(default_factory=list)
    contract_rows_b: list = field(default_factory=list)
    groups_b: dict = field(default_factory=dict)       
    monthly_b: list = field(default_factory=list)       
    sensitivity_b: list = field(default_factory=list)  
    conclusion_b: list = field(default_factory=list)
    contract_table_rows: list = field(default_factory=list)


def select_group(ds: Dataset, group: Optional[int]):
    if group is None:
        return ds.contracts, ds.claims
    contracts = [c for c in ds.contracts if c.group == group]
    ids = {c.id for c in contracts}
    return contracts, [cl for cl in ds.claims if cl.contract_id in ids]


def contract_table_rows(contracts: list, period_a: Period, period_b: Optional[Period] = None) -> list:
   
    rows_a = {r["contract"].id: r for r in calc.contract_rows(contracts, period_a)}
    rows_b = {r["contract"].id: r for r in calc.contract_rows(contracts, period_b)} if period_b else {}

    out = []
    for c in contracts:
        ra = rows_a[c.id]
        rb = rows_b.get(c.id)
        in_a = ra["days"] > 0
        in_b = (rb is not None) and (rb["days"] > 0)

        if period_b is None:
            if in_a:
                out.append({"period_label": "Період A", "row": ra, "ok": True})
            else:
                out.append({"period_label": "поза періодом", "row": ra, "ok": False})
        else:
            if in_a:
                out.append({"period_label": "Період A", "row": ra, "ok": True})
            if in_b:
                out.append({"period_label": "Період B", "row": rb, "ok": True})
            if not in_a and not in_b:
                out.append({"period_label": "поза періодами", "row": ra, "ok": False})
    return out



def claim_rows(ds: Dataset, period_a: Period, period_b: Optional[Period] = None) -> list:
    def _status(dt) -> tuple[str, bool]:
        in_a = period_a.contains(dt)
        in_b = period_b.contains(dt) if period_b is not None else False
        if in_a and in_b:
            return "враховано (періоди A і B)", True
        if in_a:
            return "враховано (період A)" if period_b is not None else "враховано", True
        if in_b:
            return "враховано (період B)", True
        return "поза періодом", False

    rows = []
    for cl in ds.claims:
        st, ok = _status(cl.date)
        rows.append({"claim": cl, "status": st, "ok": ok})
    rows += [{"claim": cl, "status": f"відхилено: {why}", "ok": False} for cl, why in ds.rejected]
    return sorted(rows, key=lambda r: r["claim"].date)


def _tech_sign_word(value: float) -> str:
    if value > 0:
        return "додатний"
    if value < 0:
        return "від'ємний"
    return "нульовий"


def _combined_comment(combined_ratio: Optional[float]) -> str:
    if combined_ratio is None:
        return "недостатньо даних для оцінки покриття витрат преміями"
    if combined_ratio < 100:
        return "премій вистачає на покриття вимог і комісій"
    if combined_ratio == 100:
        return "премії рівні сумі вимог і комісій"
    return "премій не вистачає на повне покриття вимог і комісій"


def _fmt_pct_comma(val: Optional[float], decimals: int = 2) -> str:
    if val is None:
        return "—"
    return f"{num(val, decimals).replace('.', ',')}%"


def build_conclusion(m: calc.Metrics, label: str, period: Period) -> list[str]:
    if m.contracts == 0:
        return ["У вибраному періоді немає діючих договорів — показники не розраховуються."]

    period_str = period.label()
    scope_str = label.lower() if label else "увесь портфель"
    tech_word = _tech_sign_word(m.tech_result)

    p1 = (
        f"За період {period_str} ({scope_str}) технічний результат {tech_word} "
        f"і становить {money(m.tech_result)} грн. Зароблені премії — {money(m.earned_premium)} грн, "
        f"витрати на вимоги (виплати й резерви) — {money(m.losses)} грн, "
        f"витрати на комісії — {money(m.earned_commission)} грн."
    )

    p2 = (
        f"Коефіцієнт витрат (за випадками) становить {_fmt_pct_comma(m.loss_ratio, 2)}, "
        f"а комбінований коефіцієнт — {_fmt_pct_comma(m.combined_ratio, 2)}: "
        f"{_combined_comment(m.combined_ratio)}."
    )

    rate_str = _fmt_pct_comma(m.rate * 100, 1)
    p3 = (
        f"З урахуванням доходу від інвестування коштів за ставкою {rate_str} "
        f"підсумковий фінансовий результат становить близько {money(m.fin_result)} грн."
    )

    return [p1, p2, p3]


def group_metrics(ds: Dataset, period: Period, s: Settings) -> dict:
    out = {}
    target_groups = [s.group] if s.group is not None else sorted({c.group for c in ds.contracts})
    for g in target_groups:
        gc, gl = select_group(ds, g)
        out[group_name(g)] = calc.compute_metrics(gc, gl, period, s.rate, s.reserve_days)
    if s.group is None:
        out["Усього"] = calc.compute_metrics(ds.contracts, ds.claims, period, s.rate, s.reserve_days)
    return out


def analyze(ds: Dataset, s: Settings) -> Result:
    contracts, claims = select_group(ds, s.group)
    label = "увесь портфель" if s.group is None else group_name(s.group)

    metrics_a = calc.compute_metrics(contracts, claims, s.period_a, s.rate, s.reserve_days)
    metrics_b = (
        calc.compute_metrics(contracts, claims, s.period_b, s.rate, s.reserve_days)
        if s.period_b
        else None
    )

    return Result(
        settings=s,
        group_label=label,
        metrics_a=metrics_a,
        metrics_b=metrics_b,
        groups=group_metrics(ds, s.period_a, s),
        groups_b=group_metrics(ds, s.period_b, s) if s.period_b else {},
        monthly=calc.monthly_series(contracts, claims, s.period_a),
        monthly_b=calc.monthly_series(contracts, claims, s.period_b) if s.period_b else [],
       sensitivity=calc.sensitivity(
            contracts, claims, s.period_a, s.reserve_days, current_rate=s.rate
        ),
        sensitivity_b=(
            calc.sensitivity(
                contracts, claims, s.period_b, s.reserve_days, current_rate=s.rate
            )
            if s.period_b
            else []
        ),
        contract_rows=calc.contract_rows(contracts, s.period_a),
        contract_table_rows=contract_table_rows(contracts, s.period_a, s.period_b),
        claim_rows=claim_rows(ds, s.period_a, s.period_b),
        conclusion=build_conclusion(metrics_a, label, s.period_a),
        contract_rows_b=calc.contract_rows(contracts, s.period_b) if s.period_b else [],
        conclusion_b=(build_conclusion(metrics_b, label, s.period_b) if metrics_b else []),
    )
