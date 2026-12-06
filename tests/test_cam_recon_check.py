import copy
import io
import json
import os
import unittest
from decimal import Decimal
from typing import Any, Dict, List, Tuple, Union

from cam_recon_check.calc import compute, share
from cam_recon_check.cli import main
from cam_recon_check.load import load_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
NL = chr(10)
Doc = Dict[str, Any]


def sample(name: str) -> Doc:
    with open(os.path.join(SAMPLES, name), "r", encoding="utf-8") as handle:
        found: Doc = json.load(handle)
    return found


def run(source: Union[Doc, str, bytes], *flags: str) -> Tuple[int, str, str]:
    if isinstance(source, dict):
        source = json.dumps(source)
    data = source if isinstance(source, bytes) else source.encode("utf-8")
    out, err = io.StringIO(), io.StringIO()
    code = main(list(flags) + ["t.json"], out, err, lambda path: data)
    return code, out.getvalue(), err.getvalue()


def has(out: str, where: str, check: str, severity: str, fragment: str = "") -> bool:
    prefix = "t.json:%s %s %s: " % (where, check, severity)
    return any(row.startswith(prefix) and fragment in row for row in out.split(NL))


def count(out: str, check: str, severity: str) -> int:
    return sum(1 for row in out.split(NL) if (" %s %s: " % (check, severity)) in row)


def charges(doc: Doc) -> List[Decimal]:
    return [item.charge for item in compute(load_case(json.dumps(doc)))]


def cap_doc(formula: str, values: List[str], rate: str = "0.05") -> Doc:
    lease = {"tenant_rsf": 10000, "building_rsf": 200000, "mode": "base_year", "gross_up_target": None, "variable_categories": [],
             "controllable_categories": ["pool"], "cap": {"formula": formula, "rate": rate}}
    years = [{"year": 2024 + i, "expenses": {"pool": v}, "occupied_rsf": 190000, "term_days": 365, "year_days": 365} for i, v in enumerate(values)]
    return {"lease": lease, "years": years, "statement": []}


class CamReconTests(unittest.TestCase):
    def test_valid_sample_exits_zero_and_charges_2505_56(self) -> None:
        code, out, _ = run(sample("valid.json"))
        self.assertEqual(code, 0)
        self.assertIn("t.json:2025 charge: 2505.56", out)
        self.assertIn("files: 1, years: 2, errors: 0", out)

    def test_base_year_has_no_charge_in_base_year_mode(self) -> None:
        self.assertEqual(charges(sample("valid.json"))[0], Decimal("0.00"))

    def test_share_is_full_precision_ratio(self) -> None:
        doc = sample("valid.json")
        lease = load_case(json.dumps(doc)).lease
        self.assertEqual(share(lease), Decimal("0.05"))

    def test_gross_up_lines_and_pool_match_goal(self) -> None:
        base, later = compute(load_case(json.dumps(sample("valid.json"))))
        self.assertEqual(format(base.lines["janitorial"], "f"), "380000.00")
        self.assertEqual(format(base.lines["utilities"], "f"), "506666.67")
        self.assertEqual(format(base.pool, "f"), "1586666.67")
        self.assertEqual(format(later.lines["janitorial"], "f"), "348333.33")
        self.assertEqual(format(later.lines["utilities"], "f"), "464444.44")
        self.assertEqual(format(later.pool, "f"), "1636777.77")
        self.assertEqual(format(later.excess, "f"), "50111.10")

    def test_cap_does_not_bind_on_valid_sample(self) -> None:
        later = compute(load_case(json.dumps(sample("valid.json"))))[1]
        self.assertEqual(format(later.cap, "f"), "504000.00")
        self.assertEqual(later.capped, later.controllable)

    def test_fixed_grossed_sample_gives_three_line_errors_and_charge_error(self) -> None:
        code, out, _ = run(sample("fixed-grossed.json"))
        self.assertEqual(code, 1)
        self.assertEqual(count(out, "gross-up", "error"), 3)
        self.assertTrue(has(out, "2025", "gross-up", "error", "management: expected 104000.00, stated 109777.78 (a fixed line was grossed up)"))
        self.assertTrue(has(out, "2025", "tenant-charge", "error", "expected 2505.56, stated 4794.44"))

    def test_denominator_sample_flags_denominator_lines_and_charge(self) -> None:
        code, out, _ = run(sample("denominator.json"))
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "2025", "gross-up", "error", "occupancy denominator 205000 is not the building area 200000"))
        self.assertTrue(has(out, "2025", "gross-up", "error", "janitorial: expected 348333.33, stated 357041.67 (grossed on the stated occupancy denominator)"))
        self.assertTrue(has(out, "2025", "gross-up", "error", "utilities: expected 464444.44, stated 476055.56"))
        self.assertTrue(has(out, "2025", "tenant-charge", "error", "stated 3521.53"))

    def test_base_year_left_ungrossed_is_named(self) -> None:
        code, out, _ = run(sample("base-not-grossed.json"))
        self.assertEqual(code, 1)
        self.assertEqual(count(out, "gross-up", "error"), 2)
        self.assertTrue(has(out, "2024", "gross-up", "error", "janitorial: expected 380000.00, stated 300000.00 (the base year was left un-grossed)"))
        self.assertTrue(has(out, "2025", "tenant-charge", "error", "stated 11838.89"))

    def test_cap_sample_binds_and_charges_5088_89(self) -> None:
        code, out, _ = run(sample("cap.json"))
        self.assertEqual(code, 0)
        later = compute(load_case(json.dumps(sample("cap.json"))))[1]
        self.assertEqual(format(later.controllable, "f"), "526222.22")
        self.assertEqual(format(later.capped, "f"), "504000.00")
        self.assertEqual(format(later.pool, "f"), "1688444.44")
        self.assertIn("t.json:2025 charge: 5088.89", out)

    def test_statement_without_cap_gives_cap_and_charge_errors(self) -> None:
        doc = sample("cap.json")
        doc["statement"][1]["controllable_after_cap"] = "526222.22"
        doc["statement"][1]["tenant_charge"] = "6200.00"
        code, out, _ = run(doc)
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "2025", "cap", "error", "expected 504000.00, stated 526222.22"))
        self.assertTrue(has(out, "2025", "tenant-charge", "error", "stated 6200.00"))

    def test_cap_on_whole_pool_is_named(self) -> None:
        doc = sample("valid.json")
        doc["lease"]["cap"]["rate"] = "0.10"
        doc["statement"][1]["controllable_after_cap"] = "528000.00"
        code, out, _ = run(doc)
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "2025", "cap", "error", "(cap applied to non-controllable lines)"))

    def test_cap_prior_actual(self) -> None:
        found = compute(load_case(json.dumps(cap_doc("prior_actual", ["100000.00", "103000.00", "112000.00", "112500.00"]))))
        self.assertEqual(format(found[2].cap, "f"), "108150.00")
        self.assertEqual(format(found[3].cap, "f"), "117600.00")

    def test_cap_prior_capped(self) -> None:
        found = compute(load_case(json.dumps(cap_doc("prior_capped", ["100000.00", "103000.00", "112000.00", "112500.00"]))))
        self.assertEqual(format(found[2].cap, "f"), "108150.00")
        self.assertEqual(format(found[3].cap, "f"), "113557.50")

    def test_cap_base_simple(self) -> None:
        found = compute(load_case(json.dumps(cap_doc("base_simple", ["100000.00", "103000.00", "112000.00", "112500.00"]))))
        self.assertEqual(format(found[2].cap, "f"), "110000.00")
        self.assertEqual(format(found[3].cap, "f"), "115000.00")

    def test_cap_base_compound(self) -> None:
        found = compute(load_case(json.dumps(cap_doc("base_compound", ["100000.00", "103000.00", "112000.00", "112500.00"]))))
        self.assertEqual(format(found[2].cap, "f"), "110250.00")
        self.assertEqual(format(found[3].cap, "f"), "115762.50")

    def test_cap_none_passes_through(self) -> None:
        found = compute(load_case(json.dumps(cap_doc("none", ["100000.00", "103000.00", "112000.00", "112500.00"]))))
        self.assertTrue(all(item.cap is None and item.capped == item.controllable for item in found))

    def test_cap_base_formulas_use_elapsed_years_across_gaps(self) -> None:
        simple = cap_doc("base_simple", ["100000.00", "120000.00"])
        simple["years"][1]["year"] = 2026
        found_simple = compute(load_case(json.dumps(simple)))
        self.assertEqual(format(found_simple[1].cap, "f"), "110000.00")
        self.assertEqual(format(found_simple[1].charge, "f"), "500.00")

        compound = cap_doc("base_compound", ["100000.00", "120000.00"])
        compound["years"][1]["year"] = 2026
        found_compound = compute(load_case(json.dumps(compound)))
        self.assertEqual(format(found_compound[1].cap, "f"), "110250.00")
        self.assertEqual(format(found_compound[1].charge, "f"), "512.50")

    def test_cap_prior_formulas_reject_year_gaps(self) -> None:
        for formula in ("prior_actual", "prior_capped"):
            doc = cap_doc(formula, ["100000.00", "120000.00"])
            doc["years"][1]["year"] = 2026
            code, out, err = run(doc)
            self.assertEqual((code, out), (2, ""))
            self.assertEqual(err, "error: t.json: years must be consecutive for %s cap formula" % formula + NL)

        uncapped = cap_doc("none", ["100000.00", "120000.00"])
        uncapped["years"][1]["year"] = 2026
        self.assertEqual(run(uncapped)[0], 0)

    def test_cap_base_compound_avoids_cumulative_rounding_drift(self) -> None:
        values = ["100000.00"] + ["200000.00"] * 6
        found = compute(load_case(json.dumps(cap_doc("base_compound", values, rate="0.05"))))
        self.assertEqual(format(found[6].cap, "f"), "134009.56")

    def test_reordered_expense_categories_accepted(self) -> None:
        doc = sample("valid.json")
        doc["years"][1]["expenses"] = dict(reversed(list(doc["years"][1]["expenses"].items())))
        code, out, err = run(doc)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("t.json:2025 charge: 2505.56", out)

        mismatched = sample("valid.json")
        del mismatched["years"][1]["expenses"]["management"]
        code, out, err = run(mismatched)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: year 2025 must list the same categories as the first year" + NL)

    def test_share_warning_when_stated_share_is_wrong(self) -> None:
        doc = sample("valid.json")
        doc["lease"].update({"tenant_rsf": 11100, "building_rsf": 256737, "stated_share_pct": "4.33", "share_decimals": 2})
        doc["years"][0]["occupied_rsf"] = doc["years"][1]["occupied_rsf"] = 250000
        doc["statement"] = []
        code, out, _ = run(doc)
        self.assertEqual(code, 0)
        self.assertTrue(has(out, "lease", "share", "warning", "stated share 4.33% but 11100 / 256737 gives 4.32% at 2 decimals"))

    def test_share_no_warning_when_stated_share_rounds_right(self) -> None:
        doc = sample("valid.json")
        doc["lease"].update({"tenant_rsf": 10705, "building_rsf": 225445, "stated_share_pct": "4.75", "share_decimals": 2})
        doc["years"][0]["occupied_rsf"] = doc["years"][1]["occupied_rsf"] = 220000
        doc["statement"] = []
        code, out, _ = run(doc)
        self.assertEqual(code, 0)
        self.assertEqual(count(out, "share", "warning"), 0)

    def test_occupancy_above_target_grosses_nothing(self) -> None:
        doc = sample("valid.json")
        doc["years"][1]["occupied_rsf"] = 192000
        later = compute(load_case(json.dumps(doc)))[1]
        self.assertEqual(later.lines["janitorial"], Decimal("330000.00"))
        self.assertEqual(later.lines["utilities"], Decimal("440000.00"))

    def test_gross_up_at_or_above_target_is_named(self) -> None:
        doc = sample("valid.json")
        doc["years"][1]["occupied_rsf"] = 192000
        doc["statement"][1]["grossed"]["janitorial"] = "348333.33"
        code, out, _ = run(doc)
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "2025", "gross-up", "error", "janitorial: expected 330000.00, stated 348333.33 (a gross-up was applied at or above the target)"))

    def test_partial_year_prorates_the_charge(self) -> None:
        doc = sample("valid.json")
        doc["years"][1]["term_days"] = 275
        self.assertEqual(charges(doc)[1], Decimal("1887.75"))

    def test_full_pass_through_charges_the_whole_pool(self) -> None:
        doc = sample("valid.json")
        doc["lease"]["mode"] = "full_pass_through"
        found = charges(doc)
        self.assertEqual(found[1], Decimal("81838.89"))
        self.assertEqual(found[0], Decimal("79333.33"))

    def test_taxes_listed_as_variable_warns(self) -> None:
        doc = sample("valid.json")
        doc["lease"]["variable_categories"].append("taxes")
        code, out, _ = run(doc)
        self.assertTrue(has(out, "lease", "gross-up", "warning", "taxes is listed as occupancy-variable"))
        self.assertEqual(code, 1)

    def test_json_output_has_summary_findings_and_charges(self) -> None:
        code, out, _ = run(sample("fixed-grossed.json"), "--json")
        found = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(found["summary"], "files: 1, years: 2, errors: 4")
        self.assertEqual(len(found["findings"]), 4)
        self.assertEqual(found["charges"][1], {"file": "t.json", "year": 2025, "charge": "2505.56"})

    def test_invalid_json_exits_two(self) -> None:
        code, out, err = run("{not json")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: invalid JSON" + NL)

    def test_missing_building_rsf_exits_two(self) -> None:
        doc = sample("valid.json")
        del doc["lease"]["building_rsf"]
        code, out, err = run(doc)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: lease is missing building_rsf" + NL)

    def test_occupancy_above_building_exits_two(self) -> None:
        doc = sample("valid.json")
        doc["years"][1]["occupied_rsf"] = 210000
        code, out, err = run(doc)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: year 2025 occupied_rsf is above building_rsf" + NL)

    def test_term_days_above_year_days_exits_two(self) -> None:
        doc = sample("valid.json")
        doc["years"][1]["term_days"] = 366
        code, out, err = run(doc)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: term_days must be a whole number from 1 to 365" + NL)

    def test_unknown_cap_formula_exits_two(self) -> None:
        doc = sample("valid.json")
        doc["lease"]["cap"]["formula"] = "cumulative"
        code, out, err = run(doc)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: unknown cap formula" + NL)

    def test_statement_category_not_in_expenses_exits_two(self) -> None:
        doc = sample("valid.json")
        doc["statement"][1]["grossed"]["parking"] = "1.00"
        code, out, err = run(doc)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: statement 2025 grossed has a category that is not in expenses" + NL)

    def test_statement_missing_grossed_category_exits_two(self) -> None:
        doc = sample("valid.json")
        del doc["statement"][1]["grossed"]["janitorial"]
        code, out, err = run(doc)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: statement 2025 grossed is missing an expense category" + NL)

        empty = sample("fixed-grossed.json")
        empty["statement"][0]["grossed"] = {}
        empty["statement"][1]["grossed"] = {}
        empty["statement"][1]["tenant_charge"] = "2505.56"
        code, out, err = run(empty)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: statement 2024 grossed is missing an expense category" + NL)

    def test_lease_unknown_category_reference_exits_two(self) -> None:
        bad_var = sample("valid.json")
        bad_var["lease"]["variable_categories"] = ["janitorial_typo", "utilities"]
        code, out, err = run(bad_var)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: lease variable_categories has a category that is not in expenses" + NL)

        bad_ctrl = sample("cap.json")
        bad_ctrl["lease"]["controllable_categories"] = ["janitorial_typo", "management"]
        code, out, err = run(bad_ctrl)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: lease controllable_categories has a category that is not in expenses" + NL)

    def test_float_nan_and_deep_nesting_exit_two(self) -> None:
        doc = sample("valid.json")
        text = json.dumps(doc).replace('"tenant_rsf": 10000', '"tenant_rsf": 10000.5')
        self.assertEqual(run(text)[0], 2)
        self.assertEqual(run('{"lease": NaN}')[0], 2)
        self.assertEqual(run("[" * 5000 + "]" * 5000)[0], 2)

    def test_empty_bad_utf8_and_oversized_files_exit_two(self) -> None:
        self.assertEqual(run("   ")[2], "error: t.json: the file is empty" + NL)
        self.assertEqual(run(b"@" + bytes([255]))[2], "error: t.json: the file is not valid UTF-8" + NL)
        self.assertEqual(run(b" " * 200001)[2], "error: t.json: the file is over 200000 bytes" + NL)

    def test_usage_errors_exit_two(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["--nope", "x.json"], out, err), 2)
        self.assertEqual(err.getvalue(), "error: expected [--json] FILE..." + NL)
        self.assertEqual(main([], io.StringIO(), io.StringIO()), 2)
        self.assertEqual(main(["--json", "--json", "x.json"], io.StringIO(), io.StringIO()), 2)

    def test_two_files_report_in_order(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        files = {"a.json": json.dumps(sample("valid.json")).encode(), "b.json": json.dumps(sample("fixed-grossed.json")).encode()}
        code = main(["a.json", "b.json"], out, err, lambda path: files[path])
        self.assertEqual(code, 1)
        self.assertTrue(out.getvalue().startswith("b.json:2025 gross-up error:"))
        self.assertLess(out.getvalue().index("a.json:2025 charge: 2505.56"), out.getvalue().index("b.json:2024 charge: 0.00"))
        self.assertTrue(out.getvalue().endswith("files: 2, years: 4, errors: 4" + NL))


if __name__ == "__main__":
    unittest.main()
