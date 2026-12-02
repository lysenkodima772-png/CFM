"""Розрахунок показників страхового портфеля за формулами з технічного завдання."""
import math
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Optional

from .models import Claim, Contract, Period, DAYS_IN_YEAR, ONE_DAY


# ---------------------------------------------------------------- дні та експозиція

def overlap_days(c: Contract, a: date, b: date) -> int:
    """Скільки днів договір діє у півінтервалі [a, b).

    Для того, щоб остання дата договору враховувалась, беремо end + 1 день:
    договір 01.01-30.06 має 181 день, а не 180.
    """
    return max(0, (min(c.end + ONE_DAY, b) - max(c.start, a)).days)


def exposure_days(c: Contract, period: Period) -> int:
    """d_i = max(0; min(t_i + 1, T1) - max(s_i, T0))."""
    return overlap_days(c, period.t0, period.t1)


# ---------------------------------------------------------------- вартість грошей

def growth_factor(rate: float, years: float) -> float:
    """Простий відсоток при n <= 1 року, складний при n > 1."""
    if years <= 1:
        return 1 + rate * years
    return (1 + rate) ** years


def interest(amount: float, rate: float, years: float) -> float:
    """Дохід від розміщення суми на заданий строк."""
    return amount * (growth_factor(rate, years) - 1)


# ---------------------------------------------------------------- результат

@dataclass
class Metrics:
    contracts: int = 0            # договорів, що діють у періоді
    claims: int = 0               # m
    exposure: float = 0.0         # E, страхових років
    earned_premium: float = 0.0   # P^e
    earned_commission: float = 0.0  # C^e
    paid: float = 0.0             # sum S_j
    reserves: float = 0.0         # sum R_j
    losses: float = 0.0           # L = sum (S_j + R_j)
    frequency: Optional[float] = None       # F = m / E
    avg_loss: Optional[float] = None        # X = L / m
    loss_ratio: Optional[float] = None      # LR, %
    expense_ratio: Optional[float] = None   # ER, %
    combined_ratio: Optional[float] = None  # CR, %
    tech_result: float = 0.0                # P^e - L - C^e
    std: Optional[float] = None             # s
    cv: Optional[float] = None              # CV, %
    reserve_income: float = 0.0     # дохід від розміщення резерву з премій
    payout_lost_income: float = 0.0  # недоотриманий дохід через виплати S_j
    investment_income: float = 0.0   # I(r)
    discount_effect: float = 0.0     # ефект від резерву R_j, що виплачується пізніше
    fin_result: float = 0.0          # Π_фін
    rate: float = 0.0
    loss_values: list = field(default_factory=list)


def _ratio(num: float, den: float) -> Optional[float]:
    return num / den * 100 if den > 0 else None


def sample_std(values: list) -> Optional[float]:
    """Вибіркове стандартне відхилення (m - 1 у знаменнику), потрібно m >= 2."""
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    return math.sqrt(sum((x - mean) ** 2 for x in values) / (len(values) - 1))


def claims_in_period(claims: Iterable[Claim], period: Period) -> list:
    return [cl for cl in claims if period.contains(cl.date)]


def investment_effects(contracts, claims, period: Period, rate: float, reserve_days: int):
    """Повертає (дохід від резерву, втрата доходу через виплати, ефект резерву R_j)."""
    reserve_income = 0.0
    for c in contracts:
        d = exposure_days(c, period)
        if d > 0:
            # з кожної премії формується резерв P_i - C_i, який розміщується на d_i днів
            reserve_income += interest(c.premium - c.commission, rate, d / DAYS_IN_YEAR)

    lost = 0.0
    discount = 0.0
    for cl in claims:
        # виплата S_j припиняє приносити дохід від дати випадку до T1
        lost += interest(cl.paid, rate, (period.t1 - cl.date).days / DAYS_IN_YEAR)
        if cl.reserve > 0:
            # залишок резерву виплачується пізніше: вигода = R - R / (1 + r*n)
            pv = cl.reserve / growth_factor(rate, reserve_days / DAYS_IN_YEAR)
            discount += cl.reserve - pv
    return reserve_income, lost, discount


def compute_metrics(contracts: list, claims: list, period: Period,
                    rate: float = 0.0, reserve_days: int = 90) -> Metrics:
    """Усі показники для набору договорів і випадків у межах періоду."""
    m = Metrics(rate=rate)
    active = [c for c in contracts if exposure_days(c, period) > 0]
    m.contracts = len(active)

    for c in active:
        d = exposure_days(c, period)
        share = d / c.full_days
        m.exposure += d / DAYS_IN_YEAR
        m.earned_premium += c.premium * share
        m.earned_commission += c.commission * share

    chosen = claims_in_period(claims, period)
    m.claims = len(chosen)
    m.paid = sum(cl.paid for cl in chosen)
    m.reserves = sum(cl.reserve for cl in chosen)
    m.losses = m.paid + m.reserves
    m.loss_values = [cl.loss for cl in chosen]

    if m.exposure > 0 and m.claims:
        m.frequency = m.claims / m.exposure
    elif m.exposure > 0:
        m.frequency = 0.0
    if m.claims:
        m.avg_loss = m.losses / m.claims

    m.loss_ratio = _ratio(m.losses, m.earned_premium)
    m.expense_ratio = _ratio(m.earned_commission, m.earned_premium)
    m.combined_ratio = _ratio(m.losses + m.earned_commission, m.earned_premium)
    m.tech_result = m.earned_premium - m.losses - m.earned_commission

    m.std = sample_std(m.loss_values)
    if m.std is not None and m.avg_loss:
        m.cv = m.std / m.avg_loss * 100

    m.reserve_income, m.payout_lost_income, m.discount_effect = investment_effects(
        active, chosen, period, rate, reserve_days)
    m.investment_income = m.reserve_income - m.payout_lost_income
    m.fin_result = m.tech_result + m.investment_income + m.discount_effect
    return m


# ---------------------------------------------------------------- допоміжні таблиці

def contract_rows(contracts: list, period: Period) -> list:
    """Розрахунок за кожним договором (d_i, e_i, зароблена премія та комісія)."""
    rows = []
    for c in contracts:
        d = exposure_days(c, period)
        share = d / c.full_days
        rows.append({
            "contract": c, "days": d, "full_days": c.full_days,
            "exposure": d / DAYS_IN_YEAR,
            "earned_premium": c.premium * share,
            "earned_commission": c.commission * share,
        })
    return rows


def month_segments(period: Period):
    """Календарні місяці в межах періоду як півінтервали [a, b)."""
    a = period.t0
    while a < period.t1:
        nxt = date(a.year + (a.month == 12), a.month % 12 + 1, 1)
        yield a, min(nxt, period.t1)
        a = nxt


def monthly_series(contracts: list, claims: list, period: Period) -> list:
    """Динаміка зароблених премій, комісій і збитків за місяцями."""
    rows = []
    for a, b in month_segments(period):
        premium = commission = 0.0
        for c in contracts:
            share = overlap_days(c, a, b) / c.full_days
            premium += c.premium * share
            commission += c.commission * share
        losses = sum(cl.loss for cl in claims if a <= cl.date < b)
        rows.append({"label": f"{a:%m.%Y}", "premium": premium,
                     "commission": commission, "losses": losses})
    return rows


def sensitivity(contracts: list, claims: list, period: Period, reserve_days: int,
                rates=None) -> list:
    """Фінансовий результат для сітки ставок r (0 ... 40 % з кроком 1 %)."""
    rates = rates if rates is not None else [i / 100 for i in range(0, 41)]
    return [(r, compute_metrics(contracts, claims, period, r, reserve_days).fin_result)
            for r in rates]