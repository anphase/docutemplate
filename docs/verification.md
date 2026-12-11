# Verification

docutemplate is a Python library and command line tool. It has no server, no sign-in and no
stored data, so there is nothing to seed: every test builds its AcroForm PDFs in memory
(`tests/conftest.py`, via reportlab) and nothing is downloaded or checked in.

## The one headless command

```sh
scripts/e2e.sh
```

It runs the real `docutemplate` command (`python -m docutemplate`) in subprocesses: `inspect`,
`fill` from JSON and CSV, `--flatten`, `--no-strict`, and the error paths. It needs no network
and takes a few seconds. Set `PYTHON=/path/to/python` if `python` is not on the path or a
`.venv` is not present. `scripts/check.sh` runs lint, types and the whole suite with the
coverage floor.

## What only a person can check

- **How a filled form looks in a PDF viewer.** Tests read field values back with pypdf, but
  appearance streams (font, wrapping, checkbox marks) render differently in Acrobat, Preview and
  browsers. Open a filled output in each viewer you support.
- **Real-world forms.** Government and vendor PDFs use quirks the generated fixtures do not.
  Only someone holding the real form can confirm it fills correctly.
