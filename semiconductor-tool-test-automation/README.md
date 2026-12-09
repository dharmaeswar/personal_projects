# Semiconductor Tool Test Automation

A test-automation harness for semiconductor equipment software — the
work a Software Engineer on a tool-software team does every day:
checking MATLAB control scripts before they reach a tool, running
seeded regression suites against a chamber model, building a
versioned installation kit, and triaging equipment debug logs.

Built as the role project for an **Applied Materials — Software
Engineer, New College Grad (R2635328, Santa Clara)** application,
whose posting calls for requirement analysis, MATLAB coding, test
automation, installation-kit creation, debugging, and maintenance and
support of the software system.

All data is synthetic and seeded. No Applied Materials code, tool
data, or proprietary material is used. Standard library only at
runtime (pytest is the only dev dependency).

## What it does

- **MATLAB script check** (`tool_test_automation/matlab_check.py`)
  — parses `.m` files: matches `function` / `if` / `for` / `while` /
  `switch` / `try` blocks with their `end`, flags `eval(` calls and
  `clear all` inside functions, and flags identifiers that are used
  but never assigned. Reports findings with line numbers and severity.
- **Regression suite** (`tool_test_automation/regression.py`) — a
  deterministic chamber model (temperature, pressure, valve,
  interlock) driven by scripted recipe steps (`heat_to`, `pump_to`,
  `wait`, `open_valve`, `close_valve`); each step's expectations are
  checked and the run reports pass/fail per step and per scenario.
- **Installation kit** (`tool_test_automation/install_kit.py`) —
  builds a versioned kit manifest (file list with SHA-256 checksums
  and sizes), renders a Bash install script that verifies every
  checksum before copying, and verifies an installed kit against its
  manifest, reporting missing or corrupted files.
- **Debug-log triage** (`tool_test_automation/log_debug.py`) —
  parses equipment debug logs (`timestamp [LEVEL] module: message`),
  counts by level and module, and ranks error signatures (messages
  with numbers normalised away) so the most frequent failure stands
  out first.
- **Reporting** (`tool_test_automation/report.py`) — writes the
  regression results as JSON and CSV pass/fail summaries.
- **CLI** (`run_automation.py`) — runs every stage end to end over
  the seeded examples and prints one summary; exits non-zero when
  any stage fails.

## Project structure

```
semiconductor-tool-test-automation/
├── examples/
│   ├── control_script.m      # seeded MATLAB control script (2 findings)
│   ├── recipe_spec.json      # seeded regression scenarios
│   └── debug.log             # seeded equipment debug log
├── tool_test_automation/
│   ├── __init__.py
│   ├── matlab_check.py       # .m static checks
│   ├── regression.py         # chamber model + suite runner
│   ├── install_kit.py        # kit manifest + install script + verify
│   ├── log_debug.py          # debug-log parsing + triage
│   └── report.py             # JSON / CSV pass-fail summaries
├── tests/
│   ├── test_matlab_check.py
│   ├── test_regression.py
│   ├── test_install_kit.py
│   ├── test_log_debug.py
│   └── test_report.py
├── run_automation.py         # CLI: full run over examples/
└── requirements.txt
```

## Run it

```bash
python -m pytest -q            # 33 tests
python run_automation.py       # full seeded run; prints a summary
python run_automation.py --matlab examples/control_script.m \
    --spec examples/recipe_spec.json --log examples/debug.log
```

The seeded run checks the example MATLAB script (2 findings: one
`eval(` call and one never-assigned variable), runs 3 regression
scenarios (9 steps, all passing), builds a kit manifest for the
example files, and triages 9 log lines (2 errors, both the same
`heater timeout` signature).
