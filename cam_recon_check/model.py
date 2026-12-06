from decimal import Context, Decimal, ROUND_HALF_UP
from typing import Dict, List, NamedTuple, Optional, Tuple

MAX_FILE_BYTES = 200000
CENT = Decimal("0.01")
CTX = Context(prec=60, rounding=ROUND_HALF_UP)
FORMULAS = ("none", "prior_actual", "prior_capped", "base_simple", "base_compound")
MODES = ("base_year", "full_pass_through")


class InputError(Exception):
    pass


class Cap(NamedTuple):
    formula: str
    rate: Decimal


class Lease(NamedTuple):
    tenant_rsf: int
    building_rsf: int
    stated_share_pct: Optional[Decimal]
    share_decimals: int
    mode: str
    target: Optional[Decimal]
    variable: Tuple[str, ...]
    controllable: Tuple[str, ...]
    cap: Cap


class Year(NamedTuple):
    year: int
    expenses: Dict[str, Decimal]
    occupied_rsf: int
    term_days: int
    year_days: int


class Stated(NamedTuple):
    year: int
    denominator: int
    grossed: Dict[str, Decimal]
    controllable: Decimal
    charge: Decimal


class Case(NamedTuple):
    lease: Lease
    years: List[Year]
    statements: List[Stated]


class Finding(NamedTuple):
    file: str
    where: str
    check: str
    severity: str
    message: str


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP, context=CTX)


def money(value: Decimal) -> str:
    return format(cents(value), "f")
