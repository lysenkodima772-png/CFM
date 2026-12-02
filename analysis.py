"""Збирає всі розрахунки для одного запиту користувача в єдиний результат."""
from dataclasses import dataclass, field
from typing import Optional

from . import calc
from .fmt import money, num, pct
from .loader import Dataset
from .models import Period, group_name

MIN_CLAIMS_FOR_STABILITY = 5   # менше випадків - висновок про стабільність ненадійний


@dataclass
class Settings:
    period_a: Period
    period_b: Optional[Period] = None
    group: Optional[int] = None        # None - увесь портфель
    rate: float = 0.165                # річна ставка r (десятковий дріб)
    reserve_days: int = 90             # очікуваний строк виплати резерву R_j, днів


@dataclass
class Result:
    settings: Settings
    group_label: str
    metrics_a: calc.Metrics
    metrics_b: Optional[calc.Metrics]
    groups: dict = field(default_factory=dict)     # назва групи -> Metrics (+ «Загалом»)
    monthly: list = field(default_factory=list)
    sensitivity: list = field(default_factory=list)
    contract_rows: list = field(default_factory=list)
    claim_rows: list = field(default_factory=list)
    conclusion: list = field(default_factory=list)


def select_group(ds: Dataset, group: Optional[int]):
    """Для того, щоб порахувати окрему групу, залишаємо її договори та їхні випадки."""
    if group is None:
        return ds.contracts, ds.claims
    contracts = [c for c in ds.contracts if c.group == group]
    ids = {c.id for c in contracts}
    return contracts, [cl for cl in ds.claims if cl.contract_id in ids]


def claim_rows(ds: Dataset, period: Period) -> list:
    """Усі випадки з позначкою, чи потрапляють вони в аналіз."""
    rows = [{"claim": cl, "status": "враховано" if period.contains(cl.date) else "поза періодом",
             "ok": period.contains(cl.date)} for cl in ds.claims]
    rows += [{"claim": cl, "status": f"відхилено: {why}", "ok": False} for cl, why in ds.rejected]
    return sorted(rows, key=lambda r: r["claim"].date)


def build_conclusion(m: calc.Metrics, label: str, period: Period) -> list:
    """Короткий автоматичний висновок за підсумковими показниками."""
    if m.contracts == 0:
        return ["У вибраному періоді немає діючих договорів - показники не розраховуються."]
    sign = "позитивний" if m.tech_result >= 0 else "від'ємний"
    text = [
        f"За період {period.label()} ({label}) технічний результат {sign}: {money(m.tech_result)} грн. "
        f"Зароблена премія - {money(m.earned_premium)} грн, збитки з урахуванням резервів - "
        f"{money(m.losses)} грн, комісійні - {money(m.earned_commission)} грн."]
    if m.combined_ratio is not None:
        verdict = ("збитки та комісійні не перевищують зароблених премій"
                   if m.combined_ratio <= 100 else "збитки та комісійні перевищують зароблені премії")
        text.append(f"Збитковість {pct(m.loss_ratio)}, комбінований коефіцієнт "
                    f"{pct(m.combined_ratio)} - {verdict}.")
    text.append(f"З урахуванням умовного інвестиційного ефекту при r = {num(m.rate * 100, 1)}% "
                f"фінансовий результат становить близько {money(m.fin_result)} грн.")
    if m.claims < 2:
        text.append("Показники стабільності не розраховуються: потрібно щонайменше 2 випадки.")
    elif m.claims < MIN_CLAIMS_FOR_STABILITY:
        text.append(f"Випадків лише {m.claims} - їх замало для надійного висновку про стабільність портфеля.")
    return text


def analyze(ds: Dataset, s: Settings) -> Result:
    contracts, claims = select_group(ds, s.group)
    label = "увесь портфель" if s.group is None else group_name(s.group)

    metrics_a = calc.compute_metrics(contracts, claims, s.period_a, s.rate, s.reserve_days)
    metrics_b = (calc.compute_metrics(contracts, claims, s.period_b, s.rate, s.reserve_days)
                 if s.period_b else None)

    groups = {}
    for g in sorted({c.group for c in ds.contracts}):
        gc, gl = select_group(ds, g)
        groups[group_name(g)] = calc.compute_metrics(gc, gl, s.period_a, s.rate, s.reserve_days)
    groups["Загалом"] = calc.compute_metrics(ds.contracts, ds.claims, s.period_a, s.rate, s.reserve_days)

    return Result(
        settings=s, group_label=label, metrics_a=metrics_a, metrics_b=metrics_b, groups=groups,
        monthly=calc.monthly_series(contracts, claims, s.period_a),
        sensitivity=calc.sensitivity(contracts, claims, s.period_a, s.reserve_days),
        contract_rows=calc.contract_rows(contracts, s.period_a),
        claim_rows=claim_rows(ds, s.period_a),
        conclusion=build_conclusion(metrics_a, label, s.period_a),
    )