
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

DAYS_IN_YEAR = 365          
ONE_DAY = timedelta(days=1)

GROUP_NAMES = {1: "ОСЦПВ", 2: "КАСКО"}


def group_name(group: int) -> str:
   
    return GROUP_NAMES.get(group, f"Група {group}")


@dataclass(frozen=True)
class Contract:
    id: str
    group: int          
    start: date         
    end: date           
    premium: float      
    commission: float   

    @property
    def full_days(self) -> int:
        
        return (self.end - self.start).days + 1


@dataclass(frozen=True)
class Claim:
    id: str
    contract_id: str    
    date: date         
    paid: float         
    reserve: float      
    rate: Optional[float] = None   
    reserve_days: Optional[int] = None   

    @property
    def loss(self) -> float:
        
        return self.paid + self.reserve


@dataclass(frozen=True)
class Period:
    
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
        
        return self.end + ONE_DAY

    @property
    def days(self) -> int:
        
        return (self.t1 - self.t0).days

    def contains(self, day: date) -> bool:

        return self.t0 <= day < self.t1

    def label(self) -> str:

        return f"{self.start:%d.%m.%Y} – {self.end:%d.%m.%Y}"