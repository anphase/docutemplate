# Changelog

All notable changes to this project are documented here, in the
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format.

## [Unreleased]

### Added
- `fill_many` (batch fill that reads the form once and returns a result or error per row) and
  `schema` (JSON Schema of the data a form accepts), for Doculate's template hub. (2026-11-12)
- `docs/quality/baseline.md` records coverage (98%) and cyclomatic-complexity (Ruff C901 max 22)
  baselines; `scripts/ci-local.sh` gates both and only ratchets upward. (2026-11-09)
- `docs/compatibility.md`: results from filling the IRS W-9 and Form 1040.

### Removed
- Internal architecture notes (`docs/internal/`) from the repository. (2026-11-12)

### Fixed
- In a fresh checkout with neither `.venv` nor an active virtual environment, `scripts/check.sh`
  and `scripts/ci-local.sh` use uv, if installed, to run with the locked dependencies.
  (2026-12-30)
- Image and signature stamping works with pypdf 7. Stamping an image now removes only the fields
  it fills: links and unfilled image fields used to disappear from the form too. (2026-12-30)
- Filling a hybrid XFA/AcroForm PDF (such as IRS forms) now removes the XFA data, so Acrobat
  shows the filled values instead of the stale XFA copy. (2026-11-09)

### Security
- Require pypdf 7.4.2 or later. Older versions can use large amounts of memory and time on a small
  form with an oversized font character map (CVE-2026-150312); such a form now raises `PDFError`.
  (2026-12-30)
- When pages of a form share content or resources, a stamped image or a flattened value now stays
  on its own page. A page could show, or carry, what was filled into another. (2026-12-30)
- The command line escapes control characters that come from a form, so a crafted form cannot send
  commands to the terminal through `inspect` output or an error message. (2026-12-30)
- Reading or filling a form no longer starts the external `jbig2dec` program, which pypdf runs
  when it is installed and a PDF holds JBIG2 data it must decode. Such a form now raises
  `PDFError`; a form that only contains JBIG2 scans still fills. (2026-12-23)
- A form could present a text field that PyPDFForm treats as an image field, and so embed any
  image file named in its tooltip in the output. Such a field is now filled as text. (2026-12-23)
- Accept only PNG, JPEG, GIF, BMP, TIFF, WebP, PPM, JPEG 2000 and AVIF images. Pillow draws EPS
  by running Ghostscript, and a tooltip can contain EPS data, so a form from someone else could
  start that program with its own PostScript. EPS and other formats now raise `FieldError`.
  (2026-12-23)
- Any error a template raises (such as dividing by zero for one row's data) is now a
  `FieldError` for its field, so `fill_many` reports it for that row instead of stopping the
  batch, and the CLI prints an error rather than a traceback. (2026-12-16)
- Render templates with copies of caller data, block access to path object attributes, and
  restrict image reads to paths supplied in the original data. Stop at cycles in PDF field parents.
- README: the template sandbox is the immutable one, and a template from an untrusted PDF can
  use unbounded CPU and memory, so run fills of untrusted forms in a worker with time and memory
  limits. (2026-11-25)

## [0.1.0]

### Added
- Fill PDF forms from Jinja templates stored in field tooltips: `fill` and `inspect` API,
  `docutemplate` CLI with JSON and CSV data, checkboxes, radios, choices, hierarchical
  fields, image stamping and flattening.
