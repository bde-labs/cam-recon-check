from decimal import Decimal
from typing import List, Tuple

from .calc import Computed, compute, gross, share
from .model import CENT, CTX, Case, Stated, cents, money

Row = Tuple[str, str, str, str]


def differs(left: Decimal, right: Decimal) -> bool:
    return abs(left - right) > CENT


def near(left: Decimal, right: Decimal) -> bool:
    return abs(left - right) <= CENT


def lease_rows(case: Case) -> List[Row]:
    lease = case.lease
    rows: List[Row] = []
    if lease.stated_share_pct is not None:
        exact = CTX.divide(Decimal(lease.tenant_rsf * 100), Decimal(lease.building_rsf))
        expected = exact.quantize(Decimal(1).scaleb(-lease.share_decimals), context=CTX)
        if expected != lease.stated_share_pct:
            rows.append(("lease", "share", "warning", "stated share %s%% but %d / %d gives %s%% at %d decimals; charges use the full ratio"
                         % (lease.stated_share_pct, lease.tenant_rsf, lease.building_rsf, expected, lease.share_decimals)))
    for name in ("taxes", "insurance"):
        if name in lease.variable:
            rows.append(("lease", "gross-up", "warning", "%s is listed as occupancy-variable: allowed if the lease says so; a common dispute point" % name))
    return rows


def line_cause(case: Case, index: int, name: str, stated: Stated) -> str:
    lease, year = case.lease, case.years[index]
    actual, value = year.expenses[name], stated.grossed[name]
    forced = gross(actual, lease.target, year.occupied_rsf, lease.building_rsf)
    if name not in lease.variable and near(value, forced):
        return " (a fixed line was grossed up)"
    if name in lease.variable and index == 0 and lease.mode == "base_year" and near(value, actual):
        return " (the base year was left un-grossed)"
    if name in lease.variable and lease.target is not None and Decimal(year.occupied_rsf) >= lease.target * lease.building_rsf and value > actual:
        return " (a gross-up was applied at or above the target)"
    if name in lease.variable and stated.denominator != lease.building_rsf and near(value, gross(actual, lease.target, year.occupied_rsf, stated.denominator)):
        return " (grossed on the stated occupancy denominator)"
    return ""


def year_rows(case: Case, index: int, done: Computed, stated: Stated) -> List[Row]:
    lease, where = case.lease, str(done.year)
    rows: List[Row] = []
    if stated.denominator != lease.building_rsf:
        rows.append((where, "gross-up", "error", "occupancy denominator %d is not the building area %d" % (stated.denominator, lease.building_rsf)))
    for name in case.years[index].expenses:
        if name in stated.grossed and differs(done.lines[name], stated.grossed[name]):
            rows.append((where, "gross-up", "error", "%s: expected %s, stated %s%s"
                         % (name, money(done.lines[name]), money(stated.grossed[name]), line_cause(case, index, name, stated))))
    if differs(done.capped, stated.controllable):
        note = ""
        if done.cap is not None and near(stated.controllable, min(done.pool - done.capped + done.controllable, done.cap)):
            note = " (cap applied to non-controllable lines)"
        rows.append((where, "cap", "error", "controllable after cap: expected %s, stated %s%s" % (money(done.capped), money(stated.controllable), note)))
    if differs(done.charge, stated.charge):
        rows.append((where, "tenant-charge", "error", "expected %s, stated %s" % (money(done.charge), money(stated.charge))))
    return rows


def check_case(case: Case) -> Tuple[List[Row], List[Computed]]:
    computed = compute(case)
    rows = lease_rows(case)
    for index, done in enumerate(computed):
        for stated in case.statements:
            if stated.year == done.year:
                rows.extend(year_rows(case, index, done, stated))
    return rows, computed
