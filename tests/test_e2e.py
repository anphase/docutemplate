"""End-to-end: drive the real command line in a subprocess, as a user would."""

import json
import subprocess
import sys
from io import BytesIO

from pypdf import PdfReader


def run(*args):
    return subprocess.run(
        [sys.executable, "-m", "docutemplate", *map(str, args)],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_inspect_then_fill_then_flatten(make_pdf, data, tmp_path):
    form, source = tmp_path / "form.pdf", tmp_path / "data.json"
    form.write_bytes(make_pdf())
    source.write_text(json.dumps(data))

    inspected = run("inspect", form)
    assert inspected.returncode == 0, inspected.stderr
    assert "full_name" in {field["name"] for field in json.loads(inspected.stdout)}

    filled = tmp_path / "filled.pdf"
    result = run("fill", form, source, "-o", filled)
    assert result.returncode == 0, result.stderr
    fields = PdfReader(BytesIO(filled.read_bytes())).get_fields()
    assert fields["full_name"]["/V"] == "Ada Lovelace"
    assert fields["filtered"]["/V"] == "ADA"
    assert fields["plain"]["/V"] == "original"

    flat = tmp_path / "flat.pdf"
    assert run("fill", form, source, "-o", flat, "--flatten").returncode == 0
    assert not PdfReader(flat).get_fields()


def test_missing_variable_fails_unless_no_strict(make_pdf, data, tmp_path):
    form, source, output = tmp_path / "form.pdf", tmp_path / "data.json", tmp_path / "out.pdf"
    form.write_bytes(make_pdf())
    source.write_text(json.dumps({k: v for k, v in data.items() if k != "last"}))
    strict = run("fill", form, source, "-o", output)
    assert strict.returncode != 0
    assert not output.exists()
    assert run("fill", form, source, "-o", output, "--no-strict").returncode == 0
    assert output.exists()


def test_unsupported_data_format_is_a_clean_error(make_pdf, tmp_path):
    form, source = tmp_path / "form.pdf", tmp_path / "data.txt"
    form.write_bytes(make_pdf())
    source.write_text("x")
    result = run("fill", form, source, "-o", tmp_path / "out.pdf")
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
