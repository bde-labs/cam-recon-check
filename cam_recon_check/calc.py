from decimal import Decimal
from typing import Dict, List, NamedTuple, Optional

from .model import CTX, Case, InputError, Lease, Year, cents


class Computed(NamedTuple):
    year: int
    lines: Dict[str, Decimal]
    controllable: Decimal
    cap: Optional[Decimal]
    capped: Decimal
    pool: Decimal
    excess: Decimal
    charge: Decimal


def share(lease: Lease) -> Decimal:
    return CTX.divide(Decimal(lease.tenant_rsf), Decimal(lease.building_rsf))


def gross(actual: Decimal, target: Optional[Decimal], occupied: int, denominator: int) -> Decimal:
    if target is None or Decimal(occupied) >= target * denominator:
        return actual
    return cents(CTX.divide(actual * target * denominator, Decimal(occupied)))


def gross_lines(lease: Lease, year: Year) -> Dict[str, Decimal]:
    return {k: gross(v, lease.target, year.occupied_rsf, lease.building_rsf) if k in lease.variable else v
            for k, v in year.expenses.items()}


def compute(case: Case) -> List[Computed]:
    lease = case.lease
    found: List[Computed] = []
    base_c = prev_c = prev_capped = Decimal(0)
    base_year = case.years[0].year if case.years else 0
    for index, year in enumerate(case.years):
        lines = gross_lines(lease, year)
        c = sum((v for k, v in lines.items() if k in lease.controllable), Decimal(0))
        rate = lease.cap.rate
        cap: Optional[Decimal] = None
        if index > 0 and lease.cap.formula != "none":
            if lease.cap.formula in ("prior_actual", "prior_capped") and year.year != found[-1].year + 1:
                raise InputError("years must be consecutive for %s cap formula" % lease.cap.formula)
            elapsed = year.year - base_year
            if lease.cap.formula == "prior_actual":
                cap = cents(CTX.multiply(Decimal(1) + rate, prev_c))
            elif lease.cap.formula == "prior_capped":
                cap = cents(CTX.multiply(Decimal(1) + rate, prev_capped))
            elif lease.cap.formula == "base_simple":
                cap = cents(CTX.multiply(base_c, Decimal(1) + CTX.multiply(rate, Decimal(elapsed))))
            else:
                cap = cents(CTX.multiply(base_c, CTX.power(Decimal(1) + rate, elapsed)))
        capped = c if cap is None else min(c, cap)
        if index == 0:
            base_c = c
        pool = capped + sum((v for k, v in lines.items() if k not in lease.controllable), Decimal(0))
        base_pool = found[0].pool if found else pool
        excess = max(Decimal(0), pool - base_pool) if lease.mode == "base_year" else pool
        charge = cents(CTX.divide(excess * lease.tenant_rsf * year.term_days, Decimal(lease.building_rsf * year.year_days)))
        found.append(Computed(year.year, lines, c, cap, capped, pool, excess, charge))
        prev_c, prev_capped = c, capped
    return found
