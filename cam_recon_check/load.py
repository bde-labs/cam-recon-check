import json
from decimal import Decimal
from typing import Any, Dict, List, NoReturn, Optional, Tuple

from .model import FORMULAS, MODES, Cap, Case, InputError, Lease, Stated, Year

Obj = Dict[str, Any]


def refuse_constant(name: str) -> NoReturn:
    raise InputError("invalid JSON constant")


def refuse_float(text: str) -> NoReturn:
    raise InputError("a number with a fraction or exponent is not allowed; amounts are strings")


def parse_json(text: str) -> Any:
    try:
        return json.loads(text, parse_constant=refuse_constant, parse_float=refuse_float)
    except (ValueError, RecursionError):
        raise InputError("invalid JSON")


def need(node: Any, key: str, where: str) -> Any:
    if not isinstance(node, dict):
        raise InputError("%s must be an object" % where)
    if key not in node:
        raise InputError("%s is missing %s" % (where, key))
    return node[key]


def whole(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < low or value > high:
        raise InputError("%s must be a whole number from %d to %d" % (name, low, high))
    return value


def decimal_text(value: Any, name: str, places: int, whole_digits: int) -> Decimal:
    if not isinstance(value, str) or value == "":
        raise InputError("%s must be a string such as 12.50" % name)
    head, dot, tail = value.partition(".")
    digits = head + tail
    if head == "" or (dot == "." and tail == "") or not digits.isascii() or not digits.isdigit() or "." in tail:
        raise InputError("%s must be a string such as 12.50" % name)
    if len(head) > whole_digits or len(tail) > places:
        raise InputError("%s has too many digits" % name)
    return Decimal(value)


def amount(value: Any, name: str) -> Decimal:
    return decimal_text(value, name, 2, 12)


def fraction(value: Any, name: str, allow_zero: bool) -> Decimal:
    found = decimal_text(value, name, 4, 1)
    if found > 1 or (found == 0 and not allow_zero):
        raise InputError("%s must be between 0 and 1" % name)
    return found


def category(value: Any, name: str) -> str:
    if not isinstance(value, str) or value == "" or len(value) > 40 or not value.isprintable() or " " in value:
        raise InputError("%s must be a short word without spaces" % name)
    return value


def names(value: Any, name: str) -> Tuple[str, ...]:
    if not isinstance(value, list) or len(value) > 40:
        raise InputError("%s must be a list of at most 40 names" % name)
    found = tuple(category(item, name) for item in value)
    if len(set(found)) != len(found):
        raise InputError("%s repeats a name" % name)
    return found


def load_lease(node: Any) -> Lease:
    building = whole(need(node, "building_rsf", "lease"), "building_rsf", 1, 10000000)
    tenant = whole(need(node, "tenant_rsf", "lease"), "tenant_rsf", 1, building)
    stated: Optional[Decimal] = None
    decimals = 2
    if node.get("stated_share_pct") is not None:
        stated = decimal_text(node["stated_share_pct"], "stated_share_pct", 6, 3)
        decimals = whole(need(node, "share_decimals", "lease"), "share_decimals", 0, 6)
    mode = need(node, "mode", "lease")
    if mode not in MODES:
        raise InputError("mode must be base_year or full_pass_through")
    raw_target = need(node, "gross_up_target", "lease")
    target = None if raw_target is None else fraction(raw_target, "gross_up_target", False)
    capnode = need(node, "cap", "lease")
    formula = need(capnode, "formula", "cap")
    if formula not in FORMULAS:
        raise InputError("unknown cap formula")
    rate = Decimal(0) if formula == "none" else fraction(need(capnode, "rate", "cap"), "rate", True)
    return Lease(tenant, building, stated, decimals, mode, target,
                 names(need(node, "variable_categories", "lease"), "variable_categories"),
                 names(need(node, "controllable_categories", "lease"), "controllable_categories"), Cap(formula, rate))


def load_years(node: Any, building: int, formula: str = "none") -> List[Year]:
    if not isinstance(node, list) or not 1 <= len(node) <= 30:
        raise InputError("years must be a list of 1 to 30 entries")
    found: List[Year] = []
    for item in node:
        year = whole(need(item, "year", "a year entry"), "year", 1990, 2100)
        where = "year %d" % year
        if found and year <= found[-1].year:
            raise InputError("years must be in increasing order")
        if found and formula in ("prior_actual", "prior_capped") and year != found[-1].year + 1:
            raise InputError("years must be consecutive for %s cap formula" % formula)
        raw = need(item, "expenses", where)
        if not isinstance(raw, dict) or not 1 <= len(raw) <= 40:
            raise InputError("%s expenses must be an object with 1 to 40 categories" % where)
        expenses = {category(k, where + " category"): amount(v, where + " expense") for k, v in raw.items()}
        if found and set(expenses) != set(found[0].expenses):
            raise InputError("%s must list the same categories as the first year" % where)
        occupied = whole(need(item, "occupied_rsf", where), "occupied_rsf", 1, 10000000)
        if occupied > building:
            raise InputError("%s occupied_rsf is above building_rsf" % where)
        days = whole(need(item, "year_days", where), "year_days", 365, 366)
        found.append(Year(year, expenses, occupied, whole(need(item, "term_days", where), "term_days", 1, days), days))
    return found


def load_statements(node: Any, years: List[Year]) -> List[Stated]:
    if not isinstance(node, list) or len(node) > 30:
        raise InputError("statement must be a list of at most 30 entries")
    found: List[Stated] = []
    for item in node:
        year = whole(need(item, "year", "a statement entry"), "year", 1990, 2100)
        where = "statement %d" % year
        match = [y for y in years if y.year == year]
        if not match or any(s.year == year for s in found):
            raise InputError("%s has no matching year or repeats one" % where)
        raw = need(item, "grossed", where)
        if not isinstance(raw, dict):
            raise InputError("%s grossed must be an object" % where)
        grossed = {category(k, where + " category"): amount(v, where + " line") for k, v in raw.items()}
        if any(k not in match[0].expenses for k in grossed):
            raise InputError("%s grossed has a category that is not in expenses" % where)
        if any(k not in grossed for k in match[0].expenses):
            raise InputError("%s grossed is missing an expense category" % where)
        found.append(Stated(year, whole(need(item, "occupancy_denominator_rsf", where), "occupancy_denominator_rsf", 1, 100000000),
                            grossed, amount(need(item, "controllable_after_cap", where), "controllable_after_cap"),
                            amount(need(item, "tenant_charge", where), "tenant_charge")))
    return found


def load_case(text: str) -> Case:
    root = parse_json(text)
    lease = load_lease(need(root, "lease", "the file"))
    years = load_years(need(root, "years", "the file"), lease.building_rsf, lease.cap.formula)
    categories = set(years[0].expenses)
    if any(name not in categories for name in lease.variable):
        raise InputError("lease variable_categories has a category that is not in expenses")
    if any(name not in categories for name in lease.controllable):
        raise InputError("lease controllable_categories has a category that is not in expenses")
    return Case(lease, years, load_statements(need(root, "statement", "the file"), years))
