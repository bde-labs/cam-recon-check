# cam-recon-check

Offline recheck of a synthetic commercial lease CAM reconciliation.

[![Checks](https://github.com/bde-labs/cam-recon-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/cam-recon-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own file
uvx --from git+https://github.com/bde-labs/cam-recon-check cam-recon-check path/to/statement.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/cam-recon-check
cam-recon-check path/to/statement.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/cam-recon-check.git && cd cam-recon-check
python3 -B -m cam_recon_check samples/valid.json
```

The bundled sample exits 0:

```
samples/valid.json:2024 charge: 0.00
samples/valid.json:2025 charge: 2505.56
files: 1, years: 2, errors: 0
```

An offline checker that redoes the year-end operating-expense ("CAM") reconciliation of one **made-up** commercial lease and lists every line where the landlord's statement does not match.

**This is an engineering demo on made-up data. It is not legal or accounting advice and it is not a lease audit.** A clean run does not mean a statement is right under a real lease.

## Run it

From this folder:

    python3 -B -m cam_recon_check [--json] FILE...
    bash check

Standard library only, Python 3.9 or later, no network. The tool only reads files.

## Input

Each file is JSON with three parts. Amounts are strings with at most two decimals, such as "12500.00"; a number with a fraction is refused.

- `lease`: `tenant_rsf`, `building_rsf`, optional `stated_share_pct` (with `share_decimals`), `mode` (`base_year` or `full_pass_through`), `gross_up_target` (a string such as "0.95", or null), `variable_categories`, `controllable_categories`, and `cap` (`formula` and `rate`).
- `years`: a list in increasing year order. The first entry is the base year. Each has `year`, `expenses` (the same categories in every year), `occupied_rsf`, `term_days` and `year_days`.
- `statement`: the landlord's figures for any of those years: `year`, `occupancy_denominator_rsf`, `grossed`, `controllable_after_cap` and `tenant_charge`.

The variable, controllable and cap settings are inputs that a person reads from the lease. The tool does not read leases.

## What it checks

1. **share**: tenant area divided by building area at full precision. A stated percentage that does not match the half-up rounding gets a warning. Charges always use the full ratio.
2. **gross-up** (every year, base year included): when occupancy is below the target, each variable line is scaled up as if the building were at the target; other lines stay as they are. Lines that differ from the statement by more than 0.01 are errors, with the likely cause named when the tool can tell. It warns when taxes or insurance are listed as variable.
3. **cap**: one of four formulas applied to the controllable subtotal only: `prior_actual`, `prior_capped`, `base_simple` or `base_compound`, or `none`. The first year is the base and is never capped.
4. **tenant-charge**: the capped controllable subtotal plus the other lines is the pool. The excess over the base-year pool (or the whole pool in `full_pass_through` mode) times the share times `term_days / year_days` is the charge, rounded half-up to the cent.

Output is one line per finding, `<file>:<year> <check> <severity>: <message>` (`lease` replaces the year for lease-wide findings), then one `charge` line per year, then a summary. Exit 1 if any finding is an error, 0 otherwise, 2 for unreadable or invalid input.

## Limits

- One `occupied_rsf` per year (an annual average). Monthly occupancy is not modelled.
- Whether a lease's "prior year" means the actual or the capped amount is a lease-reading question. The tool makes it an explicit formula choice.
- Rentable-area measurement (BOMA) is not checked. Step rents, CPI escalations, other expense stops, management-fee percentages and audit deadlines are out of scope.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/cam-recon-check/issues) or start a [discussion](https://github.com/bde-labs/cam-recon-check/discussions). Run `bash check` from the repository root to verify all tests offline.
