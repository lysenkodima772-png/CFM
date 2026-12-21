import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Optional

from .models import Claim, Contract, Period, DAYS_IN_YEAR, ONE_DAY


def overlap_days(c: Contract, a: date, b: date) -> int:
    
    return max(0, (min(c.end + ONE_DAY, b) - max(c.start, a)).days)


def exposure_days(c: Contract, period: Period) -> int:
    
    return overlap_days(c, period.t0, period.t1)


def growth_factor(rate: float, years: float) -> float:
    
    if years <= 1:
        return 1 + rate * years
    whole_years = math.floor(years)
    frac_year = years - whole_years
    return ((1 + rate) ** whole_years) * (1 + rate * frac_year)


def interest(amount: float, rate: float, years: float) -> float:
    
    return amount * (growth_factor(rate, years) - 1)




@dataclass
class Metrics:
    contracts: int = 0            
    claims: int = 0               
    exposure: float = 0.0         
    earned_premium: float = 0.0   
    earned_commission: float = 0.0  
    paid: float = 0.0             
    reserves: float = 0.0         
    losses: float = 0.0           
    frequency: Optional[float] = None       
    avg_loss: Optional[float] = None        
    loss_ratio: Optional[float] = None      
    expense_ratio: Optional[float] = None   
    combined_ratio: Optional[float] = None  
    tech_result: float = 0.0                
    std: Optional[float] = None             
    cv: Optional[float] = None              
    reserve_income: float = 0.0     
    payout_lost_income: float = 0.0 
    investment_income: float = 0.0   
    discount_effect: float = 0.0     
    fin_result: float = 0.0          
    rate: float = 0.0
    loss_values: list = field(default_factory=list)


def _ratio(num: float, den: float) -> Optional[float]:
    return num / den * 100 if den > 0 else None


def sample_std(values: list) -> Optional[float]:
   
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    return math.sqrt(sum((x - mean) ** 2 for x in values) / (len(values) - 1))


def claims_in_period(claims: Iterable[Claim], period: Period) -> list:

    return [cl for cl in claims if period.contains(cl.date)]


def investment_effects(contracts, claims, period: Period, rate: float, reserve_days: int):
   
    reserve_income = 0.0
    for c in contracts:
        d = exposure_days(c, period)
        if d > 0:
            share = d / c.full_days
            net_earned = (c.premium - c.commission) * share
            invest_days = (period.t1 - max(c.start, period.t0)).days
            reserve_income += interest(net_earned, rate, invest_days / DAYS_IN_YEAR)

    lost = 0.0
    discount = 0.0
    for cl in claims:
        days = cl.reserve_days if cl.reserve_days is not None else reserve_days
        pay_date = cl.date + timedelta(days=days)
        lost_days = max(0, (period.t1 - pay_date).days)
        lost += interest(cl.paid, rate, lost_days / DAYS_IN_YEAR)

        if cl.reserve > 0:
            pv = cl.reserve / growth_factor(rate, days / DAYS_IN_YEAR)
            discount += cl.reserve - pv

    return reserve_income, lost, discount


def compute_metrics(contracts: list, claims: list, period: Period,
                    rate: float = 0.0, reserve_days: int = 90) -> Metrics:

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


def contract_rows(contracts: list, period: Period) -> list:
    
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
   
    a = period.t0
    while a < period.t1:
        nxt = date(a.year + (a.month == 12), a.month % 12 + 1, 1)
        yield a, min(nxt, period.t1)
        a = nxt


def monthly_series(contracts: list, claims: list, period: Period) -> list:
   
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
                rates=None, current_rate: float = 0.0) -> list:
    
    if rates is None:
        top = max(100, int(math.ceil(current_rate * 100 / 10) * 10))    
        step = max(1, top // 100)
        rates = [i / 100 for i in range(0, top + 1, step)]
    return [(r, compute_metrics(contracts, claims, period, r, reserve_days).fin_result)
            for r in rates]