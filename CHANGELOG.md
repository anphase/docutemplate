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

### Changed
- docutemplate rejects an image template that builds a path (`{{ folder }}/photo.png`)
  unless the data also holds the finished path; pass the full path, a `Path` or the image
  bytes in the data instead. (2026-11-11)
- A template can print or pass on a `Path` from the data but can no longer read its
  attributes (`{{ picture.name }}`); pass those values in the data instead. (2026-11-11)
- Pillow is installed with the package; the `images` extra remains as an alias and
  installs the same packages. (2026-11-11)
- README: says that Pillow comes with the package and which rendered image paths
  docutemplate reads, and adds a PDF security section: what docutemplate blocks in a
  template, what it trusts in the data and which limits it leaves to the caller.
  (2027-01-02)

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
- A template can no longer make docutemplate embed a local image file the caller did not
  supply: docutemplate reads an image path only when the data holds that path, and raises
  `FieldError` for any other path a tooltip renders. (2026-11-11)
- A template can no longer read or embed a file through a `Path` in the data
  (`{{ picture.with_name('other.png').read_bytes() }}`): docutemplate blocks a template's
  access to the attributes and methods of a path object. (2026-11-11)
- A crafted PDF whose fields form a `/Parent` cycle no longer hangs `fill`. (2026-11-11)
- Require Pillow 13 or later. (2026-11-11)
- README: the template sandbox is the immutable one, and a template from an untrusted PDF can
  use unbounded CPU and memory, so run fills of untrusted forms in a worker with time and memory
  limits. (2026-11-25)

## [0.1.0]

### Added
- Fill PDF forms from Jinja templates stored in field tooltips: `fill` and `inspect` API,
  `docutemplate` CLI with JSON and CSV data, checkboxes, radios, choices, hierarchical
  fields, image stamping and flattening.
