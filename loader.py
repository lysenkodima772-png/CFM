"""Завантаження таблиць договорів і страхових випадків (CSV / XLSX) та їх перевірка."""
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from .models import Claim, Contract

DEFAULT_RATE = 0.165


class DataError(ValueError):
    """Помилка у вхідних даних; текст призначений для показу користувачеві."""


@dataclass
class Dataset:
    contracts: list
    claims: list                      # прийняті випадки (прив'язані до договорів)
    rejected: list = field(default_factory=list)   # (Claim, причина)
    warnings: list = field(default_factory=list)
    source: str = "демонстраційні дані"
    default_rate: float = DEFAULT_RATE

    def group_of(self, claim: Claim) -> Optional[int]:
        for c in self.contracts:
            if c.id == claim.contract_id:
                return c.group
        return None


# ---------------------------------------------------------------- читання таблиць

CONTRACT_COLS = {
    "id": {"id", "contract_id", "id_договору", "id договору", "договір"},
    "group": {"group", "g", "g_i", "група", "тип"},
    "start": {"start", "s", "s_i", "початок", "дата_початку"},
    "end": {"end", "t", "t_i", "кінець", "дата_завершення"},
    "premium": {"premium", "p", "p_i", "премія"},
    "commission": {"commission", "c", "c_i", "комісія", "комісійні"},
}
CLAIM_COLS = {
    "id": {"id", "id_j", "claim_id", "id випадку", "випадок"},
    "contract_id": {"contract_id", "i(j)", "i_j", "id_договору", "id договору", "договір"},
    "date": {"date", "tau", "τ", "τ_j", "дата"},
    "paid": {"paid", "s", "s_j", "виплата"},
    "reserve": {"reserve", "r_j", "резерв"},
    "rate": {"rate", "r", "ставка"},
}
CONTRACT_REQUIRED = ["id", "group", "start", "end", "premium", "commission"]
CLAIM_REQUIRED = ["id", "contract_id", "date", "paid", "reserve"]


def _norm_header(h) -> str:
    h = re.sub(r"[\$\{\}\*\\]", "", str(h)).lower().strip()
    return re.sub(r",?\s*грн\.?$", "", h).strip()


def read_table(source, filename: str) -> pd.DataFrame:
    """Читає CSV (роздільник визначається автоматично) або XLSX."""
    ext = Path(filename).suffix.lower()
    try:
        if ext in (".xlsx", ".xlsm"):
            return pd.read_excel(source, dtype=object)
        if ext in (".csv", ".txt"):
            raw = source.read() if hasattr(source, "read") else Path(source).read_bytes()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1251")
            from io import StringIO
            return pd.read_csv(StringIO(text), sep=None, engine="python", dtype=str)
    except Exception as exc:
        raise DataError(f"Не вдалося прочитати файл «{filename}»: {exc}")
    raise DataError(f"Формат файлу «{filename}» не підтримується (потрібні .csv або .xlsx).")


def _map_columns(df: pd.DataFrame, spec: dict, required: list, title: str) -> pd.DataFrame:
    """Знаходить колонки за назвами; якщо не вийшло - бере їх за порядком."""
    by_name = {}
    for col in df.columns:
        key = _norm_header(col)
        for field_name, aliases in spec.items():
            if key in aliases and field_name not in by_name:
                by_name[field_name] = col
    if all(f in by_name for f in required):
        picked = {f: by_name[f] for f in spec if f in by_name}
    elif df.shape[1] >= len(required):
        order = list(spec)
        picked = {f: df.columns[i] for i, f in enumerate(order) if i < df.shape[1]}
    else:
        raise DataError(f"{title}: потрібно щонайменше {len(required)} колонок, знайдено {df.shape[1]}.")
    out = df[list(picked.values())].copy()
    out.columns = list(picked)
    return out.dropna(how="all")


# ---------------------------------------------------------------- розбір значень

def _empty(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or str(v).strip() == ""


def parse_number(v) -> float:
    if _empty(v):
        raise ValueError("порожнє значення")
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("\u00a0", "").replace(" ", "").replace(",", ".")
    return float(s)


def parse_rate(v) -> Optional[float]:
    """Ставка: 0,165 / 16,5 / 16,5% - усе перетворюється на десятковий дріб."""
    if _empty(v):
        return None
    s = str(v).strip()
    pct = s.endswith("%")
    x = parse_number(s.rstrip("%"))
    return x / 100 if pct or x > 1 else x


def parse_date(v) -> date:
    if _empty(v):
        raise ValueError("порожня дата")
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip().split(" ")[0]
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"невідомий формат дати «{v}»")


def parse_id(v) -> str:
    if _empty(v):
        raise ValueError("порожній ідентифікатор")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    s = str(v).strip()
    return s[:-2] if re.fullmatch(r"\d+\.0", s) else s


def parse_group(v) -> int:
    s = str(v).strip().lower()
    names = {"осцпв": 1, "осago": 1, "каско": 2}
    if s in names:
        return names[s]
    return int(parse_number(v))


# ---------------------------------------------------------------- побудова наборів

def build_contracts(df: pd.DataFrame) -> list:
    df = _map_columns(df, CONTRACT_COLS, CONTRACT_REQUIRED, "Таблиця договорів")
    errors, result, seen = [], [], set()
    for n, row in enumerate(df.itertuples(index=False), start=2):
        try:
            c = Contract(parse_id(row.id), parse_group(row.group), parse_date(row.start),
                         parse_date(row.end), parse_number(row.premium),
                         parse_number(row.commission))
            if c.end < c.start:
                raise ValueError("дата завершення раніше за дату початку")
            if c.premium < 0 or c.commission < 0:
                raise ValueError("премія та комісія не можуть бути від'ємними")
            if c.id in seen:
                raise ValueError(f"ідентифікатор {c.id} повторюється")
            seen.add(c.id)
            result.append(c)
        except (ValueError, TypeError) as exc:
            errors.append(f"Договори, рядок {n}: {exc}")
    if errors:
        raise DataError("\n".join(errors[:10]))
    if not result:
        raise DataError("Таблиця договорів порожня.")
    return result


def build_claims(df: pd.DataFrame) -> list:
    df = _map_columns(df, CLAIM_COLS, CLAIM_REQUIRED, "Таблиця страхових випадків")
    has_rate = "rate" in df.columns
    errors, result, seen = [], [], set()
    for n, row in enumerate(df.to_dict("records"), start=2):
        try:
            cl = Claim(parse_id(row["id"]), parse_id(row["contract_id"]), parse_date(row["date"]),
                       parse_number(row["paid"]), parse_number(row["reserve"]),
                       parse_rate(row["rate"]) if has_rate else None)
            if cl.paid < 0 or cl.reserve < 0:
                raise ValueError("суми не можуть бути від'ємними")
            if cl.id in seen:
                raise ValueError(f"ідентифікатор {cl.id} повторюється")
            seen.add(cl.id)
            result.append(cl)
        except (ValueError, TypeError) as exc:
            errors.append(f"Випадки, рядок {n}: {exc}")
    if errors:
        raise DataError("\n".join(errors[:10]))
    return result


def link_claims(contracts: list, claims: list):
    """Зв'язує випадки з договорами за ID та враховує період дії договору."""
    by_id = {c.id: c for c in contracts}
    accepted, rejected = [], []
    for cl in claims:
        c = by_id.get(cl.contract_id)
        if c is None:
            rejected.append((cl, f"договору {cl.contract_id} немає в таблиці договорів"))
        elif not (c.start <= cl.date <= c.end):
            rejected.append((cl, "дата випадку поза строком дії договору"))
        else:
            accepted.append(cl)
    return accepted, rejected


def build_dataset(contracts_df, claims_df, source: str) -> Dataset:
    contracts = build_contracts(contracts_df)
    claims = build_claims(claims_df)
    accepted, rejected = link_claims(contracts, claims)
    warnings = [f"Випадок {cl.id} не враховано: {why}." for cl, why in rejected]
    rates = [cl.rate for cl in claims if cl.rate is not None]
    rate = sum(rates) / len(rates) if rates else DEFAULT_RATE
    return Dataset(contracts, accepted, rejected, warnings, source, rate)


def load_files(contracts_file, claims_file) -> Dataset:
    """contracts_file / claims_file - об'єкти FileStorage (мають .filename та .stream)."""
    return build_dataset(
        read_table(contracts_file.stream, contracts_file.filename),
        read_table(claims_file.stream, claims_file.filename),
        f"{contracts_file.filename} + {claims_file.filename}")


def load_demo(folder: Path) -> Dataset:
    return build_dataset(
        read_table(folder / "contracts.csv", "contracts.csv"),
        read_table(folder / "claims.csv", "claims.csv"),
        "демонстраційні дані")

