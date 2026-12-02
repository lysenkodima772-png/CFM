"""Форматування чисел у стилі документа: пробіл між розрядами, кома як десятковий роздільник."""


def num(x, digits: int = 2) -> str:
    if x is None:
        return "—"
    return f"{x:,.{digits}f}".replace(",", "\u00a0").replace(".", ",")


def money(x) -> str:
    return num(x, 2)


def pct(x, digits: int = 2) -> str:
    return "—" if x is None else num(x, digits) + "%"