---
name: verify
description: Verify a docutemplate change by running the real command line against generated PDF forms.
---

1. Run `scripts/e2e.sh` (set `PYTHON=` if there is no `.venv`). It must pass.
2. Drive the changed behaviour by hand where it matters: build a form with the `make_pdf`
   fixture idea in `tests/conftest.py`, then run
   `python -m docutemplate inspect form.pdf` and `python -m docutemplate fill form.pdf data.json -o out.pdf`
   and read the fields back with pypdf.
3. Run `scripts/check.sh` for lint, types and coverage.
4. Report PASS, FAIL or BLOCKED with the command output. Items only a person can check
   are listed in `docs/verification.md`.
