"""Базові структури даних: договір, страховий випадок, аналізований період."""
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

DAYS_IN_YEAR = 365          # довжина страхового року, задана за умовою
ONE_DAY = timedelta(days=1)

GROUP_NAMES = {1: "ОСЦПВ", 2: "КАСКО"}


def group_name(group: int) -> str:
    """Для того, щоб показати групу людською мовою, беремо назву зі словника."""
    return GROUP_NAMES.get(group, f"Група {group}")


@dataclass(frozen=True)
class Contract:
    id: str
    group: int          # g_i
    start: date         # s_i, перший день дії (включно)
    end: date           # t_i, останній день дії (включно)
    premium: float      # P_i
    commission: float   # C_i

    @property
    def full_days(self) -> int:
        """D_i - повна тривалість договору в днях (обидві дати включно)."""
        return (self.end - self.start).days + 1


@dataclass(frozen=True)
class Claim:
    id: str
    contract_id: str    # i(j)
    date: date          # tau_j
    paid: float         # S_j - виплачена сума
    reserve: float      # R_j - резерв під майбутню виплату
    rate: Optional[float] = None   # r з таблиці (десятковий дріб), якщо задана

    @property
    def loss(self) -> float:
        """X_j = S_j + R_j."""
        return self.paid + self.reserve


@dataclass(frozen=True)
class Period:
    """Аналізований період: початок і кінець задаються включно."""
    start: date
    end: date

    def __post_init__(self):
        if self.end < self.start:
            raise ValueError("Дата завершення періоду раніше за дату початку.")

    @property
    def t0(self) -> date:
        return self.start

    @property
    def t1(self) -> date:
        """T_1 - наступний день після завершення періоду (межа НЕ включається)."""
        return self.end + ONE_DAY

    @property
    def days(self) -> int:
        """H - кількість календарних днів періоду."""
        return (self.t1 - self.t0).days

    def contains(self, day: date) -> bool:
        return self.t0 <= day < self.t1

    def label(self) -> str:
        return f"{self.start:%d.%m.%Y} – {self.end:%d.%m.%Y}"