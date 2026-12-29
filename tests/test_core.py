import faulthandler
from io import BytesIO
from types import MappingProxyType

import pytest
from pypdf import PdfReader, PdfWriter, apply_configuration
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    StreamObject,
    TextStringObject,
)
from PyPDFForm import Fields, PdfWrapper

from docutemplate import FieldError, PDFError, __version__, core, fill, inspect


def fields(pdf):
    return PdfReader(BytesIO(pdf)).get_fields()


def test_fill_all_types(make_pdf, data):
    original = make_pdf()
    result = fill(original, data)
    values = fields(result)
    assert result.startswith(b"%PDF-")
    assert values["full_name"]["/V"] == "Ada Lovelace"
    assert values["filtered"]["/V"] == "ADA"
    assert values["plain"]["/V"] == "original"
    assert values["untouched"]["/V"] == "keep me"
    assert values["consent"]["/V"] != "/Off"
    assert values["contact"]["/V"] == "/post"
    assert values["country"]["/V"] == "AU"
    assert fields(original)["full_name"]["/V"] == ""
    assert __version__ == "0.1.0"


def test_paths_streams_and_fallback(make_pdf, data, tmp_path):
    path = tmp_path / "form.pdf"
    path.write_bytes(make_pdf())
    data.update(plain="new", untouched=None)
    result = fill(path, data)
    assert fields(result)["plain"]["/V"] == "new"
    assert fields(result)["untouched"]["/V"] == ""
    assert inspect(str(path)) == inspect(BytesIO(path.read_bytes()))
    with path.open("rb") as stream:
        assert fields(fill(stream, data))["full_name"]["/V"] == "Ada Lovelace"


def test_inspect(make_pdf):
    info = {field["name"]: field for field in inspect(make_pdf())}
    assert info["full_name"] == {
        "name": "full_name",
        "type": "text",
        "template": "{{ first }} {{ last }}",
        "options": [],
    }
    assert info["plain"]["template"] is None
    assert info["consent"]["type"] == "checkbox"
    assert info["contact"]["options"] == ["email", "post"]
    assert info["country"]["options"] == ["NZ", "AU"]


def test_missing_strict_and_lax(make_pdf, data):
    pdf = make_pdf({"filtered": "{{ absent }}"})
    with pytest.raises(FieldError, match="filtered.*absent") as error:
        fill(pdf, data)
    assert error.value.field == "filtered"
    assert fields(fill(pdf, data, strict=False))["filtered"]["/V"] == ""


@pytest.mark.parametrize("source", ["{{ first", "{% if first %}"])
def test_syntax_error(make_pdf, data, source):
    with pytest.raises(FieldError, match="filtered"):
        fill(make_pdf({"filtered": source}), data)


def test_sandbox(make_pdf, data):
    with pytest.raises(FieldError, match="filtered.*unsafe"):
        fill(make_pdf({"filtered": "{{ first.__class__.__mro__ }}"}), data)


def test_blocks_comments_filters_autoescape(make_pdf, data):
    data["first"] = "<Ada>"
    pdf = make_pdf(
        {
            "full_name": "{% if agreed %}{{ first }}{% else %}no{% endif %}",
            "filtered": "{# note #}{{ missing | default('fallback') }}",
        }
    )
    values = fields(fill(pdf, data))
    assert values["full_name"]["/V"] == "<Ada>"
    assert values["filtered"]["/V"] == "fallback"


@pytest.mark.parametrize(
    "value,checked",
    [
        (True, True),
        (False, False),
        (1, True),
        (0, False),
        ("true", True),
        (" yes ", True),
        ("FALSE", False),
        ("0", False),
        ("no", False),
        ("off", False),
        ("None", False),
        ("null", False),
        ("", False),
    ],
)
def test_checkbox(make_pdf, data, value, checked):
    data["agreed"] = value
    assert (fields(fill(make_pdf(), data))["consent"]["/V"] != "/Off") == checked


def test_checkbox_without_template(make_pdf, data):
    pdf = make_pdf({"consent": "Tick to agree"})
    data["consent"] = False
    assert fields(fill(pdf, data))["consent"]["/V"] == "/Off"


def test_invalid_radio(make_pdf, data):
    data["contact_method"] = "unknown"
    with pytest.raises(FieldError, match="contact.*unknown.*email.*post"):
        fill(make_pdf(), data)


def test_flatten(make_pdf, data):
    result = fill(make_pdf(), data, flatten=True)
    reader = PdfReader(BytesIO(result))
    assert not reader.get_fields()
    assert all(not page.get("/Annots") for page in reader.pages)
    assert "Ada Lovelace" in reader.pages[0].extract_text()
    assert "keep me" in reader.pages[0].extract_text()


def test_invalid_pdf_and_missing_file(tmp_path):
    with pytest.raises(PDFError, match="Cannot read PDF"):
        inspect(b"not a PDF")
    with pytest.raises(FileNotFoundError):
        fill(tmp_path / "missing.pdf", {})


def test_blank_and_encrypted_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    output = BytesIO()
    writer.write(output)
    assert inspect(output.getvalue()) == []
    assert fill(output.getvalue(), {}).startswith(b"%PDF-")
    writer.encrypt("secret")
    output = BytesIO()
    writer.write(output)
    with pytest.raises(PDFError, match="Encrypted"):
        fill(output.getvalue(), {})


def test_choice_without_export_values():
    assert core._field_info("x", {"/FT": "/Ch", "/Opt": ["one", "two"]})["options"] == [
        "one",
        "two",
    ]
    assert core._field_info("x", {"/FT": "/Other"})["type"] == "unknown"


def image_form(photo="{{ picture }}"):
    blank = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.write(blank)
    form = PdfWrapper(blank.getvalue())
    form.create_field(
        Fields.ImageField(
            name="photo", page_number=1, x=50, y=500, tooltip=photo, width=100, height=80
        )
    )
    form.create_field(
        Fields.SignatureField(
            name="signature",
            page_number=1,
            x=50,
            y=300,
            tooltip="{{ signing }}",
            width=100,
            height=50,
        )
    )
    return form.read()


def png():
    from PIL import Image

    output = BytesIO()
    Image.new("RGB", (12, 8), color="blue").save(output, format="PNG")
    return output.getvalue()


@pytest.mark.parametrize("mode", ["bytes", "path", "string", "lookup"])
def test_images_and_signatures(tmp_path, mode):
    pdf = image_form()
    info = {entry["name"]: entry for entry in inspect(pdf)}
    assert info["photo"]["type"] == "image"
    assert info["signature"]["type"] == "signature"
    image = tmp_path / "stamp.png"
    image.write_bytes(png())
    value = {"bytes": png(), "path": image, "string": str(image), "lookup": "asset"}[mode]
    result = fill(pdf, {"picture": value, "signing": value, "asset": png()})
    page = PdfReader(BytesIO(result)).pages[0]
    assert len(page.images) >= 1


def test_image_errors_and_empty():
    pdf = image_form()
    with pytest.raises(FieldError, match="photo.*path or image bytes"):
        fill(pdf, {"picture": 7, "signing": None})
    with pytest.raises(FieldError, match="photo.*picture"):
        fill(pdf, {})
    assert fill(pdf, {}, strict=False).startswith(b"%PDF-")
    assert fill(pdf, {"picture": None, "signing": ""}).startswith(b"%PDF-")
    with pytest.raises(FieldError, match="photo"):
        fill(pdf, {"picture": b"invalid image", "signing": None})


def test_image_complex_template():
    env = core._Environment(autoescape=False)
    source = "{% if enabled %}asset{% endif %}"
    assert core._render(env, source, {"enabled": True}, image=True) == "asset"
    assert (
        core._value(
            {"name": "x", "type": "choice", "template": None, "options": []}, None, {}, set()
        )
        == ""
    )


def test_backend_failure(make_pdf, data, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("backend failed")

    monkeypatch.setattr(core, "PdfWrapper", broken)
    with pytest.raises(PDFError, match="Cannot fill PDF.*backend failed"):
        fill(make_pdf(), data)


def test_hierarchical_names(make_pdf, data):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf())))
    root = writer.root_object["/AcroForm"].get_object()
    original = root["/Fields"][0].get_object()
    parent = DictionaryObject(
        {
            NameObject("/T"): TextStringObject("person"),
            NameObject("/Kids"): ArrayObject([original.indirect_reference]),
        }
    )
    ref = writer._add_object(parent)
    original[NameObject("/Parent")] = ref
    original[NameObject("/T")] = TextStringObject("name")
    root["/Fields"][0] = ref
    output = BytesIO()
    writer.write(output)
    assert "person.name" in {entry["name"] for entry in inspect(output.getvalue())}
    data.update(first="Grace", last="Hopper")
    result = fill(output.getvalue(), data)
    assert fields(result)["person.name"]["/V"] == "Grace Hopper"


def test_multi_select_value_is_preserved(make_pdf, data):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf())))
    for ref in writer.root_object["/AcroForm"]["/Fields"]:
        field = ref.get_object()
        if field.get("/T") == "country":
            field[NameObject("/TU")] = TextStringObject("Ordinary help")
            field[NameObject("/Ff")] = NumberObject(1 << 21)
            field[NameObject("/V")] = ArrayObject([TextStringObject("NZ"), TextStringObject("AU")])
    output = BytesIO()
    writer.write(output)
    result = fill(output.getvalue(), data)
    assert fields(result)["country"]["/V"] == ["NZ", "AU"]


def test_both_images_are_stamped_and_flattened():
    result = fill(image_form(), {"picture": png(), "signing": png()}, flatten=True)
    page = PdfReader(BytesIO(result)).pages[0]
    assert page.get_contents().get_data().count(b" Do") == 2
    assert not page.get("/Annots")


def test_direct_image_data_and_whitespace_template():
    writer = PdfWriter(clone_from=PdfReader(BytesIO(image_form())))
    for ref in writer.pages[0]["/Annots"]:
        field = ref.get_object()
        field[NameObject("/TU")] = TextStringObject(
            "Help text" if field["/T"] == "photo" else "  {{ signing }}  "
        )
    output = BytesIO()
    writer.write(output)
    result = fill(output.getvalue(), {"photo": png(), "signing": png()})
    assert PdfReader(BytesIO(result)).pages[0].get_contents().get_data().count(b" Do") == 2


def test_invalid_image_path():
    with pytest.raises(FieldError, match="photo"):
        fill(image_form(), {"picture": "/does-not-exist/stamp.png", "signing": None})


def test_backend_assignment_error(make_pdf, data, monkeypatch):
    class UnsupportedForm:
        widgets = {}

    monkeypatch.setattr(core, "PdfWrapper", lambda *a, **kw: UnsupportedForm())
    with pytest.raises(FieldError, match="full_name.*cannot fill"):
        fill(make_pdf(), data)


def test_module_main_in_process(monkeypatch):
    import runpy

    from docutemplate import cli

    monkeypatch.setattr(cli, "main", lambda: 0)
    with pytest.raises(SystemExit) as error:
        runpy.run_module("docutemplate", run_name="__main__")
    assert error.value.code == 0


def test_appearances_show_values_and_choice_labels(make_pdf, data):
    result = fill(make_pdf(), data)
    reader = PdfReader(BytesIO(result))
    annotations = {
        ref.get_object().get("/T"): ref.get_object() for ref in reader.pages[0]["/Annots"]
    }
    assert b"Ada Lovelace" in annotations["full_name"]["/AP"]["/N"].get_data()
    assert b"Australia" in annotations["country"]["/AP"]["/N"].get_data()
    radio = reader.get_fields()["contact"]
    assert [ref.get_object()["/AS"] for ref in radio["/Kids"]] == ["/Off", "/post"]
    flattened = PdfReader(BytesIO(fill(make_pdf(), data, flatten=True)))
    assert "Australia" in flattened.pages[0].extract_text()


def pdf_bytes(writer):
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize("option", ["email", "post"])
def test_radio_with_reordered_kids(make_pdf, data, option):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf())))
    radio = writer.get_fields()["contact"]
    # Change the real field dictionary, not get_fields()'s extracted copy.
    owner = radio.indirect_reference.get_object()
    owner[NameObject("/Kids")] = ArrayObject(reversed(owner["/Kids"]))
    original = pdf_bytes(writer)
    assert next(info for info in inspect(original) if info["name"] == "contact")["options"] == [
        "post",
        "email",
    ]
    data["contact_method"] = option
    result = fields(fill(original, data))["contact"]
    assert result["/V"] == f"/{option}"
    for ref in result["/Kids"]:
        widget = ref.get_object()
        expected = f"/{option}" if f"/{option}" in widget["/AP"]["/N"] else "/Off"
        assert widget["/AS"] == expected


def split_checkbox(writer):
    roots = writer.root_object["/AcroForm"]["/Fields"]
    for index, ref in enumerate(roots):
        widget = ref.get_object()
        if widget.get("/T") == "consent":
            owner = DictionaryObject({NameObject("/Kids"): ArrayObject([ref])})
            for key in ("/T", "/FT", "/Ff", "/TU", "/V", "/DV"):
                if key in widget:
                    owner[NameObject(key)] = widget.pop(key)
            owner_ref = writer._add_object(owner)
            widget[NameObject("/Parent")] = owner_ref
            roots[index] = owner_ref
            return owner, widget
    raise AssertionError("checkbox fixture missing")


@pytest.mark.parametrize("checked", [True, False])
def test_checkbox_parent_owns_value(make_pdf, data, checked):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf())))
    owner, widget = split_checkbox(writer)
    initial = NameObject("/Off" if checked else "/Yes")
    owner[NameObject("/V")] = initial
    widget[NameObject("/AS")] = initial
    data["agreed"] = checked
    result = fields(fill(pdf_bytes(writer), data))["consent"]
    expected = "/Yes" if checked else "/Off"
    assert result["/V"] == expected
    assert result["/Kids"][0].get_object()["/AS"] == expected


def test_hierarchical_inherited_type_and_tooltip(make_pdf, data):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf())))
    roots = writer.root_object["/AcroForm"]["/Fields"]
    child = roots[0].get_object()
    parent = DictionaryObject(
        {
            NameObject("/T"): TextStringObject("person"),
            NameObject("/FT"): child.pop("/FT"),
            NameObject("/TU"): child.pop("/TU"),
            NameObject("/Kids"): ArrayObject([roots[0]]),
        }
    )
    roots[0] = writer._add_object(parent)
    child[NameObject("/Parent")] = roots[0]
    child[NameObject("/T")] = TextStringObject("name")
    original = pdf_bytes(writer)
    info = {entry["name"]: entry for entry in inspect(original)}
    assert "person" not in info
    assert info["person.name"]["template"] == "{{ first }} {{ last }}"
    result = fill(original, data)
    assert fields(result)["person.name"]["/V"] == "Ada Lovelace"
    widget = PdfReader(BytesIO(result)).pages[0]["/Annots"][0].get_object()
    assert b"Ada Lovelace" in widget["/AP"]["/N"].get_data()
    flattened = PdfReader(BytesIO(fill(original, data, flatten=True)))
    assert "Ada Lovelace" in flattened.pages[0].extract_text()
    assert not flattened.get_fields()


@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("checked", [True, False])
def test_checkbox_custom_on_state(make_pdf, data, split, checked):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf())))
    widget = next(
        ref.get_object()
        for ref in writer.pages[0]["/Annots"]
        if ref.get_object().get("/T") == "consent"
    )
    for appearances in widget["/AP"].values():
        appearances = appearances.get_object()
        appearances[NameObject("/Accepted")] = appearances.pop("/Yes")
    widget[NameObject("/V")] = NameObject("/Accepted")
    widget[NameObject("/AS")] = NameObject("/Accepted")
    if split:
        split_checkbox(writer)
    original = pdf_bytes(writer)
    assert next(info for info in inspect(original) if info["name"] == "consent")["type"] == (
        "checkbox"
    )
    data["agreed"] = checked
    result = fill(original, data)
    expected = "/Accepted" if checked else "/Off"
    assert fields(result)["consent"]["/V"] == expected
    widget = next(
        ref.get_object()
        for ref in PdfReader(BytesIO(result)).pages[0]["/Annots"]
        if core._ancestry(ref.get_object())[0] == "consent"
    )
    assert widget["/AS"] == expected
    assert "/Yes" not in widget["/AP"]["/N"]
    # A second fill must also work when the custom checkbox starts unchecked.
    data["agreed"] = not checked
    assert fields(fill(result, data))["consent"]["/V"] == ("/Off" if checked else "/Accepted")


@pytest.mark.parametrize("flatten", [False, True])
def test_ordinary_pushbutton_image(flatten):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    button = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/FT"): NameObject("/Btn"),
            NameObject("/Ff"): NumberObject(1 << 16),
            NameObject("/T"): TextStringObject("photo"),
            NameObject("/TU"): TextStringObject("{{ picture }}"),
            NameObject("/Rect"): ArrayObject(map(NumberObject, [50, 500, 150, 580])),
        }
    )
    ref = writer._add_object(button)
    page[NameObject("/Annots")] = ArrayObject([ref])
    writer.root_object[NameObject("/AcroForm")] = DictionaryObject(
        {NameObject("/Fields"): ArrayObject([ref])}
    )
    original = pdf_bytes(writer)
    assert inspect(original)[0]["type"] == "image"
    result = fill(original, {"picture": png()}, flatten=flatten)
    page = PdfReader(BytesIO(result)).pages[0]
    assert len(page.images) == 1
    assert page.get_contents().get_data().count(b" Do") == 1


@pytest.mark.parametrize("flatten", [False, True])
def test_xfa_hybrid_form_drops_xfa(make_pdf, data, flatten):
    # IRS-style hybrid forms carry an XFA copy of the data that Acrobat prefers
    # over the AcroForm values, so a filled form would still show blanks.
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf())))
    writer.root_object["/AcroForm"][NameObject("/XFA")] = ArrayObject(
        [TextStringObject("template"), writer._add_object(DictionaryObject())]
    )
    buffer = BytesIO()
    writer.write(buffer)
    out = PdfReader(BytesIO(fill(buffer.getvalue(), data, flatten=flatten)))
    acroform = out.trailer["/Root"].get("/AcroForm", {})
    assert "/XFA" not in acroform
    if not flatten:
        assert out.get_fields()["full_name"]["/V"] == "Ada Lovelace"


def test_fill_many_isolates_row_errors(make_pdf, data):
    rows = [data, {"first": "only"}, {**data, "first": "Grace"}]
    results = core.fill_many(make_pdf(), rows)
    assert [type(item) for item in results] == [bytes, FieldError, bytes]
    assert fields(results[2])["filtered"]["/V"] == "GRACE"
    assert results[1].field == "full_name"
    assert core.fill_many(make_pdf(), []) == []


@pytest.mark.parametrize(
    "template,row",
    [("{{ total / count }}", {"total": 1, "count": 0}), ("{{ 2.0 ** size }}", {"size": 10000})],
)
def test_fill_many_isolates_arithmetic_row_errors(make_pdf, data, template, row):
    pdf = make_pdf({"filtered": template})
    good = {**data, "total": 4, "count": 2, "size": 2}
    first, error, last = core.fill_many(pdf, [good, {**data, **row}, good])
    assert fields(first)["filtered"]["/V"] == fields(last)["filtered"]["/V"]
    assert isinstance(error, FieldError)
    assert error.field == "filtered"


def test_fill_many_matches_fill(make_pdf, data):
    assert core.fill_many(make_pdf(), [data], flatten=True) == [
        fill(make_pdf(), data, flatten=True)
    ]


def test_fill_many_bad_pdf_raises():
    with pytest.raises(PDFError):
        core.fill_many(b"not a pdf", [{}])


def test_schema(make_pdf):
    result = core.schema(make_pdf())
    assert result["type"] == "object"
    assert result["required"] == ["agreed", "contact_method", "country_code", "first", "last"]
    props = result["properties"]
    assert props["plain"] == {"type": "string"}
    assert props["first"] == {}
    assert "full_name" not in props
    assert core.schema(make_pdf({"consent": "yes"}))["required"] == [
        "contact_method",
        "country_code",
        "first",
        "last",
    ]


def test_schema_types_untemplated_fields(make_pdf):
    plain = {k: "help" for k in ("full_name", "filtered", "consent", "contact", "country")}
    result = core.schema(make_pdf(plain))
    assert result["required"] == []
    props = result["properties"]
    assert props["consent"] == {"type": "boolean"}
    assert props["contact"] == {"enum": ["email", "post"]}
    assert props["country"] == {"type": "string"}


def test_schema_keeps_field_constraints_for_a_required_variable(make_pdf):
    # A tooltip that reads an untemplated radio field keeps that field's options.
    tooltips = {k: "help" for k in ("filtered", "consent", "contact", "country")}
    result = core.schema(make_pdf({**tooltips, "full_name": "{{ contact }}"}))
    assert result["required"] == ["contact"]
    assert result["properties"]["contact"] == {"enum": ["email", "post"]}


class _Node(dict):
    """A dictionary standing in for a pypdf object, with a budget of dereferences."""

    budget = 50

    def get_object(self):
        _Node.budget -= 1
        assert _Node.budget > 0, "parent chain was followed without end"
        return self


def test_owner_stops_on_a_parent_cycle():
    _Node.budget = 50
    first, second = _Node(), _Node()
    first["/Parent"], second["/Parent"] = second, first
    assert core._owner(first) is second
    alone = _Node()
    alone["/Parent"] = alone
    assert core._owner(alone) is alone
    named = _Node({"/T": "group"})
    child = _Node({"/Parent": named})
    assert core._owner(child) is named


def _cyclic_parent_form(*, self_parent):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    widget = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Widget"),
                NameObject("/Rect"): ArrayObject([NumberObject(0)] * 4),
            }
        )
    )
    parent = widget if self_parent else writer._add_object(DictionaryObject())
    widget.get_object()[NameObject("/Parent")] = parent
    parent.get_object()[NameObject("/Parent")] = widget
    page[NameObject("/Annots")] = ArrayObject([widget])
    return pdf_bytes(writer)


@pytest.mark.parametrize("self_parent", [True, False])
def test_fill_terminates_on_a_cyclic_parent_chain(self_parent):
    pdf = _cyclic_parent_form(self_parent=self_parent)
    faulthandler.dump_traceback_later(20, exit=True)  # a hang fails the run, not stalls it
    try:
        assert inspect(pdf) == []
        assert fill(pdf, {}).startswith(b"%PDF-")
    finally:
        faulthandler.cancel_dump_traceback_later()


@pytest.mark.parametrize(
    "tooltip",
    ["{{{{ '{path}' }}}}", "{{{{ folder }}}}/private.png", "{{{{ folder ~ '/private.png' }}}}"],
)
def test_template_cannot_name_an_image_file(tmp_path, tooltip):
    image = tmp_path / "private.png"
    image.write_bytes(png())
    pdf = image_form(photo=tooltip.format(path=image))
    with pytest.raises(FieldError, match="photo.*template cannot name an image file"):
        fill(pdf, {"folder": str(tmp_path), "signing": None})


def test_template_may_select_an_image_path_held_in_the_data(tmp_path):
    image = tmp_path / "stamp.png"
    image.write_bytes(png())
    pdf = image_form(photo="{% if picture %}{{ picture }}{% endif %}")
    result = fill(pdf, {"picture": str(image), "signing": None})
    assert len(PdfReader(BytesIO(result)).pages[0].images) == 1
    assert fill(pdf, {"picture": "", "signing": None}).startswith(b"%PDF-")


def test_template_may_select_an_image_path_nested_in_the_data(tmp_path):
    image = tmp_path / "stamp.png"
    image.write_bytes(png())
    pdf = image_form(photo="{{ customer.photos[0] }}")
    result = fill(pdf, {"customer": {"photos": [str(image)]}, "signing": None})
    assert len(PdfReader(BytesIO(result)).pages[0].images) == 1
    result = fill(pdf, {"customer": {"photos": (str(image),)}, "signing": None})
    assert len(PdfReader(BytesIO(result)).pages[0].images) == 1


def test_template_may_select_a_path_object_held_in_the_data(tmp_path):
    image = tmp_path / "stamp.png"
    image.write_bytes(png())
    pdf = image_form(photo="{% if picture %}{{ picture }}{% endif %}")
    result = fill(pdf, {"picture": image, "signing": None})
    assert len(PdfReader(BytesIO(result)).pages[0].images) == 1


def test_template_cannot_derive_an_image_path_from_a_path_object(tmp_path):
    (tmp_path / "private.png").write_bytes(png())
    held = tmp_path / "stamp.png"
    held.write_bytes(png())
    pdf = image_form(photo="{{ folder / 'private.png' }}")
    with pytest.raises(FieldError, match="photo.*template cannot name an image file"):
        fill(pdf, {"picture": held, "folder": tmp_path, "signing": None})
    result = fill(image_form(photo="{{ picture }}"), {"picture": held, "signing": None})
    assert len(PdfReader(BytesIO(result)).pages[0].images) == 1


@pytest.mark.parametrize(
    "template",
    [
        "{{ picture.parent.joinpath('private.png').read_bytes() }}",
        "{{ picture.with_name('private.png').read_bytes() }}",
        "{{ (folder / 'private.png').read_bytes() }}",
        "{{ (picture | attr('read_bytes'))() }}",
        "{{ ([picture] | map(attribute='read_bytes') | first)() }}",
    ],
)
@pytest.mark.parametrize("strict", [True, False])
def test_template_cannot_use_a_path_object_to_reach_files(tmp_path, template, strict):
    (tmp_path / "private.png").write_bytes(png())
    held = tmp_path / "stamp.png"
    held.write_bytes(png())
    data = {"picture": held, "folder": tmp_path, "signing": None}
    with pytest.raises(FieldError, match="photo"):
        fill(image_form(photo=template), data, strict=strict)


def test_template_cannot_read_a_file_into_a_text_field(make_pdf, data, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("classified")
    pdf = make_pdf({"filtered": "{{ note.read_text() }}"})
    with pytest.raises(FieldError, match="filtered.*unsafe"):
        fill(pdf, {**data, "note": secret})
    printed = fill(make_pdf({"filtered": "{{ note }}"}), {**data, "note": secret})
    assert fields(printed)["filtered"]["/V"] == str(secret)


def test_self_referencing_data_does_not_break_image_selection(tmp_path):
    image = tmp_path / "stamp.png"
    image.write_bytes(png())
    loop: dict[str, object] = {}
    loop["self"] = loop
    pdf = image_form(photo="{% if picture %}{{ picture }}{% endif %}")
    result = fill(pdf, {"loop": loop, "picture": str(image), "signing": None})
    assert len(PdfReader(BytesIO(result)).pages[0].images) == 1


@pytest.mark.parametrize(
    "template",
    [
        "{% set ignored = allowed.append(folder ~ '/private.png') %}{{ folder }}/private.png",
        "{% set ignored = nested.update(extra=folder ~ '/private.png') %}{{ nested.extra }}",
        "{% set ignored = nested.update(extra=folder ~ '/private.png') %}extra",
    ],
)
def test_template_cannot_widen_the_data_to_name_an_image_file(tmp_path, template):
    (tmp_path / "private.png").write_bytes(png())
    data = {"folder": str(tmp_path), "allowed": [], "nested": {}, "signing": None}
    with pytest.raises(FieldError, match="photo"):
        fill(image_form(photo=template), data)
    assert data["allowed"] == []
    assert data["nested"] == {}


def test_fill_many_refuses_image_paths_missing_from_a_row(tmp_path):
    image = tmp_path / "stamp.png"
    image.write_bytes(png())
    pdf = image_form(photo="{{ '" + str(image) + "' }}")
    filled, error = core.fill_many(pdf, [{"asset": image, "signing": None}, {"signing": None}])
    assert isinstance(filled, bytes)
    assert len(PdfReader(BytesIO(filled)).pages[0].images) == 1
    assert isinstance(error, FieldError)
    assert error.field == "photo"
    assert "a template cannot name an image file; pass its path in the data" in str(error)


def test_schema_environment_blocks_path_attributes(make_pdf, monkeypatch, tmp_path):
    find_undeclared_variables = core.meta.find_undeclared_variables

    def check_environment(tree):
        # Schema parses tooltips without rendering them. Check the parser's environment.
        result = tree.environment.getattr(tmp_path, "name")
        assert isinstance(result, core.Undefined)
        return find_undeclared_variables(tree)

    monkeypatch.setattr(core.meta, "find_undeclared_variables", check_environment)
    assert "note" in core.schema(make_pdf({"filtered": "{{ note.name }}"}))["required"]


@pytest.mark.parametrize("template", ["{{ customer.name }}", "{{ first }}"])
def test_mapping_proxy_data_renders(make_pdf, data, template):
    row = MappingProxyType({**data, "customer": MappingProxyType({"name": "Ada"})})
    result = fill(make_pdf({"filtered": template}), row)
    assert fields(result)["filtered"]["/V"] == "Ada"


def test_fill_many_isolates_mapping_proxy_row_errors(make_pdf, data):
    pdf = make_pdf({"filtered": "{{ customer.name }}"})
    rows = [
        {**data, "customer": MappingProxyType({"name": "Ada"})},
        {**data, "customer": MappingProxyType({})},
        {**data, "customer": MappingProxyType({"name": "Grace"})},
    ]
    first, error, last = core.fill_many(pdf, iter(rows))
    assert fields(first)["filtered"]["/V"] == "Ada"
    assert isinstance(error, FieldError)
    assert error.field == "filtered"
    assert "name" in str(error)
    assert fields(last)["filtered"]["/V"] == "Grace"


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    "container,mutation",
    [([], "names.append(first)"), ({}, "names.update(name=first)"), (set(), "names.add(first)")],
)
def test_fill_many_refuses_container_mutation(make_pdf, data, container, mutation, strict):
    pdf = make_pdf({"filtered": "{% set ignored = " + mutation + " %}{{ names | length }}"})
    row = {**data, "names": container}
    results = core.fill_many(pdf, [row, row], strict=strict)
    assert all(isinstance(item, FieldError) and item.field == "filtered" for item in results)
    assert all("unsafe" in str(item) for item in results)
    assert not container


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    ("template", "message"),
    [
        ("{{ folder }}/private.png", "template cannot name an image file"),
        ("{{ picture.with_name('private.png').read_bytes() }}", "is unsafe"),
        (
            "{% set ignored = allowed.append(folder ~ '/private.png') %}{{ folder }}/private.png",
            "is unsafe",
        ),
        (
            "{% set ignored = nested.update(extra=folder ~ '/private.png') %}{{ nested.extra }}",
            "is unsafe",
        ),
        (
            "{% set ignored = nested.update(extra=folder ~ '/private.png') %}extra",
            "is unsafe",
        ),
    ],
)
def test_fill_many_preserves_image_security(tmp_path, template, message, strict):
    private = tmp_path / "private.png"
    private.write_bytes(png())
    held = tmp_path / "stamp.png"
    held.write_bytes(png())
    row = {
        "folder": str(tmp_path),
        "picture": held,
        "allowed": [],
        "nested": {},
        "signing": None,
    }
    results = core.fill_many(image_form(photo=template), [row, row], strict=strict)
    assert len(results) == 2
    for item in results:
        assert isinstance(item, FieldError) and item.field == "photo"
        assert message in str(item)
    assert row["allowed"] == [] and row["nested"] == {}


@pytest.mark.parametrize("flatten", [True, False])
def test_fill_many_image_allowlist_is_per_row(tmp_path, flatten):
    private = tmp_path / "private.png"
    private.write_bytes(png())
    pdf = image_form(photo="{{ folder }}/private.png")
    rows = [
        {"folder": str(tmp_path), "picture": private, "signing": png()},
        {"folder": str(tmp_path), "signing": None},
        {"folder": str(tmp_path), "picture": str(private), "signing": private},
    ]
    first, error, last = core.fill_many(BytesIO(pdf), iter(rows), flatten=flatten)
    assert isinstance(error, FieldError)
    assert "template cannot name an image file" in str(error)
    for result in (first, last):
        page = PdfReader(BytesIO(result)).pages[0]
        assert page.get_contents().get_data().count(b" Do") == 2
        if flatten:
            assert not page.get("/Annots")


def test_schema_does_not_execute_image_templates(monkeypatch):
    pdf = image_form(photo="{{ picture.with_name('private.png').read_bytes() }}")

    def unexpected(*args, **kwargs):
        raise AssertionError("schema must not evaluate templates or read image files")

    monkeypatch.setattr(core, "_render", unexpected)
    monkeypatch.setattr(core.Path, "read_bytes", unexpected)
    result = core.schema(pdf)
    assert result["required"] == ["picture", "signing"]
    assert result["properties"] == {"picture": {}, "signing": {}}


EPS = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n%%EndComments\nshowpage\n%%EOF\n"


def iptc(payload):
    """Wrap an image in an IPTC file, which Pillow unwraps and opens on load."""
    fields = [
        (3, 60, b"\x01\x00"),
        (3, 20, b"\x0a"),
        (3, 30, b"\x0a"),
        (3, 120, b"\x05"),
        (8, 10, payload),
    ]
    return b"".join(
        bytes([0x1C, record, tag]) + len(body).to_bytes(2, "big") + body
        for record, tag, body in fields
    )


@pytest.mark.parametrize("image", [EPS, iptc(EPS)], ids=["eps", "iptc-wrapped-eps"])
@pytest.mark.parametrize("source", ["tooltip", "data"])
def test_image_never_reaches_ghostscript(monkeypatch, image, source):
    from PIL import EpsImagePlugin

    # Pillow runs the external gs program to draw PostScript. A tooltip can spell
    # out image bytes itself, so an untrusted form alone could start it.
    commands = []
    monkeypatch.setattr(EpsImagePlugin, "gs_binary", "gs")
    monkeypatch.setattr("subprocess.check_call", lambda command, **_: commands.append(command))
    literal = "".join(f"\\x{byte:02x}" for byte in image)
    photo = "{{ '" + literal + "'.encode('latin-1') }}" if source == "tooltip" else "{{ picture }}"
    bad = {"picture": image, "signing": None}
    result = core.fill_many(image_form(photo=photo), [bad])[0]
    assert commands == []
    assert isinstance(result, FieldError)
    assert result.field == "photo"
    assert "cannot identify image file" in str(result)


@pytest.mark.parametrize("name", ["AVIF", "BMP", "GIF", "JPEG", "JPEG2000", "PPM", "TIFF", "WEBP"])
def test_raster_image_formats_are_stamped(name):
    from PIL import Image, features

    codec = {"AVIF": "avif", "JPEG2000": "jpg_2000", "WEBP": "webp"}.get(name)
    if codec and not features.check(codec):
        pytest.skip(f"this Pillow build has no {name} codec")
    output = BytesIO()
    Image.new("RGB", (12, 8), color="blue").save(output, format=name)
    result = fill(image_form(), {"picture": output.getvalue(), "signing": None})
    assert len(PdfReader(BytesIO(result)).pages[0].images) == 1


def disguised_form(make_pdf, template, disguise):
    """Return a form whose text field PyPDFForm would build as an image widget."""
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf({"filtered": template}))))
    page = writer.pages[0]
    widget = next(ref for ref in page["/Annots"] if ref.get_object().get("/T") == "filtered")
    if disguise == "image-action":
        widget.get_object()[NameObject("/A")] = DictionaryObject(
            {NameObject("/JS"): TextStringObject("event.target.buttonImportIcon();")}
        )
    else:
        # PyPDFForm drops a parent's name when it equals the child's, so this
        # signature "filtered.filtered" takes over the text field "filtered".
        signature = {NameObject("/FT"): NameObject("/Sig")}
        name = {NameObject("/T"): TextStringObject("filtered")}
        parent = writer._add_object(DictionaryObject(signature | name))
        child = DictionaryObject(widget.get_object() | signature | {NameObject("/Parent"): parent})
        del child["/TU"]
        page["/Annots"].append(writer._add_object(child))
    return pdf_bytes(writer)


@pytest.mark.parametrize("disguise", ["image-action", "same-name-signature"])
def test_disguised_text_field_cannot_embed_a_local_file(make_pdf, data, tmp_path, disguise):
    private = tmp_path / "private.png"
    private.write_bytes(png())
    pdf = disguised_form(make_pdf, "{{ '" + str(private) + "' }}", disguise)
    result = fill(pdf, data)
    page = PdfReader(BytesIO(result)).pages[0]
    assert not page.images
    widgets = [ref.get_object() for ref in page["/Annots"]]
    assert str(private) in [widget.get("/V") for widget in widgets if widget.get("/FT") == "/Tx"]


def jbig2_catalog():
    """Return a PDF whose catalog sits in a JBIG2 object stream, decoded on opening."""
    out = bytearray(b"%PDF-1.5\n")
    offsets = []
    catalog = b"1 0 <</Type/Catalog/Pages 2 0 R>>"
    for body in [
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n",
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]>>endobj\n",
        b"4 0 obj<</Type/ObjStm/N 1/First 4/Filter/JBIG2Decode/Length %d>>stream\n%s\n"
        b"endstream endobj\n" % (len(catalog), catalog),
    ]:
        offsets.append(len(out))
        out += body
    start = len(out)
    entries = [(0, 0), (2, 4), *((1, offset) for offset in [*offsets, start])]
    table = b"".join(bytes([kind]) + at.to_bytes(3, "big") + b"\0" for kind, at in entries)
    out += b"5 0 obj<</Type/XRef/Size 6/Root 1 0 R/W[1 3 1]/Length %d>>stream\n" % len(table)
    return bytes(out + table + b"\nendstream endobj\nstartxref\n%d\n%%%%EOF" % start)


def with_jbig2(pdf, place):
    """Add a JBIG2 stream to the first page, as its content or as a scanned image."""
    writer = PdfWriter(clone_from=PdfReader(BytesIO(pdf)))
    page = writer.pages[0]
    stream = StreamObject()
    stream._data = b"scan"
    stream[NameObject("/Filter")] = NameObject("/JBIG2Decode")
    if place == "content":
        page[NameObject("/Contents")] = writer._add_object(stream)
    else:
        stream[NameObject("/Type")] = NameObject("/XObject")
        stream[NameObject("/Subtype")] = NameObject("/Image")
        resources = page.setdefault(NameObject("/Resources"), DictionaryObject()).get_object()
        xobjects = resources.setdefault(NameObject("/XObject"), DictionaryObject()).get_object()
        xobjects[NameObject("/Scan")] = writer._add_object(stream)
    return pdf_bytes(writer)


@pytest.fixture
def commands(monkeypatch):
    """Record external programs pypdf starts, with its JBIG2 decoder installed."""
    started = []

    def run(command, **_):
        started.append(command)
        raise OSError("external program started")

    monkeypatch.setattr("subprocess.run", run)
    with apply_configuration(jbig2dec_binary="jbig2dec"):
        yield started


@pytest.mark.parametrize(
    "call",
    [
        lambda: inspect(jbig2_catalog()),
        lambda: core.schema(jbig2_catalog()),
        lambda: fill(jbig2_catalog(), {}),
        lambda: core.fill_many(jbig2_catalog(), [{}]),
        lambda: fill(with_jbig2(image_form(), "content"), {"picture": png(), "signing": None}),
        lambda: core.fill_many(
            with_jbig2(image_form(), "content"), [{"picture": png(), "signing": None}]
        )[0],
    ],
    ids=["inspect", "schema", "fill", "fill_many", "fill-stamp", "fill_many-stamp"],
)
def test_pdf_never_reaches_the_jbig2_program(commands, call):
    try:
        result = call()
    except PDFError as exc:
        result = exc
    assert commands == []
    assert isinstance(result, PDFError)


@pytest.mark.parametrize("flatten", [False, True])
def test_form_with_a_jbig2_scan_still_fills(commands, flatten):
    pdf = with_jbig2(image_form(), "image")
    result = fill(pdf, {"picture": png(), "signing": None}, flatten=flatten)
    resources = PdfReader(BytesIO(result)).pages[0]["/Resources"]["/XObject"]
    scans = [ref.get_object() for ref in resources.values()]
    assert b"scan" in [item._data for item in scans if item.get("/Filter") == "/JBIG2Decode"]
    assert commands == []


def test_oversized_font_character_map_is_refused(make_pdf, data):
    # CVE-2026-150312: a few kilobytes of PDF unpack to a character map that older
    # pypdf releases split into millions of parts while drawing the field's text.
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf())))
    stream = DecodedStreamObject()
    stream.set_data(b"<" * 300_000)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/ToUnicode"): writer._add_object(stream.flate_encode()),
        }
    )
    form = writer.root_object["/AcroForm"].get_object()
    form[NameObject("/DR")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/Big"): writer._add_object(font)})}
    )
    widget = writer.pages[0]["/Annots"][0].get_object()
    widget[NameObject("/DA")] = TextStringObject("/Big 12 Tf 0 g")
    with pytest.raises(PDFError, match="ToUnicode"):
        fill(pdf_bytes(writer), data)


@pytest.mark.parametrize("flatten", [False, True])
def test_stamping_keeps_links_and_unfilled_image_fields(flatten):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(image_form())))
    link = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Link"),
            NameObject("/Rect"): ArrayObject(map(NumberObject, [50, 100, 150, 120])),
            NameObject("/T"): TextStringObject("photo"),  # an author, not a field name
        }
    )
    writer.pages[0]["/Annots"].append(writer._add_object(link))
    result = fill(pdf_bytes(writer), {"picture": png(), "signing": None}, flatten=flatten)
    page = PdfReader(BytesIO(result)).pages[0]
    assert len(page.images) == 1
    kept = [ref.get_object() for ref in page["/Annots"]]
    assert [item["/Subtype"] for item in kept if item["/Subtype"] == "/Link"] == ["/Link"]
    widgets = [item["/T"] for item in kept if item["/Subtype"] == "/Widget"]
    assert "photo" not in [field["name"] for field in inspect(result)]
    assert widgets == ([] if flatten else ["signature"])


def test_images_are_stamped_on_their_own_page_and_place():
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.append(PdfReader(BytesIO(image_form())))
    result = fill(pdf_bytes(writer), {"picture": png(), "signing": png()})
    first, second = PdfReader(BytesIO(result)).pages
    assert not first.images
    drawn = second.get_contents().get_data()
    # The photo fills its 100 x 80 box; the 12 x 8 signature keeps its proportions.
    assert b"100 0 0 80 50 500 cm" in drawn
    assert b"75 0 0 50 62.5 300 cm" in drawn


@pytest.mark.parametrize("shared", ["resources", "xobjects", "contents", "content array"])
def test_a_stamped_image_stays_off_pages_that_share_objects(shared):
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.append(PdfReader(BytesIO(image_form())))
    stream = DecodedStreamObject()
    stream.set_data(b"0 0 10 10 re f")
    xobjects = writer._add_object(DictionaryObject())
    contents = writer._add_object(stream)
    value = {
        "resources": writer._add_object(DictionaryObject({NameObject("/XObject"): xobjects})),
        "xobjects": DictionaryObject({NameObject("/XObject"): xobjects}),
        "contents": contents,
        "content array": writer._add_object(ArrayObject([contents])),
    }[shared]
    key = "/Resources" if shared in {"resources", "xobjects"} else "/Contents"
    for page in writer.pages:
        page[NameObject(key)] = value
    result = fill(pdf_bytes(writer), {"picture": png(), "signing": png()})
    first, second = PdfReader(BytesIO(result)).pages
    assert not first.images
    assert second.images
    assert b" Do" not in (first.get_contents().get_data() if "/Contents" in first else b"")


def test_flattened_values_stay_off_pages_that_share_resources(make_pdf, data):
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.append(PdfReader(BytesIO(make_pdf())))
    shared = writer._add_object(DictionaryObject({NameObject("/XObject"): DictionaryObject()}))
    for page in writer.pages:
        page[NameObject("/Resources")] = shared
    result = fill(pdf_bytes(writer), data, flatten=True)
    first = PdfReader(BytesIO(result)).pages[0]
    assert not first["/Resources"]["/XObject"]


def nested_image_form(*nested):
    """Move the named fields under one parent, "group", which holds the signature type."""
    writer = PdfWriter(clone_from=PdfReader(BytesIO(image_form())))
    refs = {ref.get_object()["/T"]: ref for ref in writer.pages[0]["/Annots"]}
    kids = [refs[name] for name in nested]
    group = DictionaryObject(
        {
            NameObject("/T"): TextStringObject("group"),
            NameObject("/FT"): NameObject("/Sig"),
            NameObject("/Kids"): ArrayObject(kids),
        }
    )
    parent = writer._add_object(group)
    for kid in kids:
        kid.get_object()[NameObject("/Parent")] = parent
    refs["signature"].get_object().pop("/FT")
    others = [ref for name, ref in refs.items() if name not in nested]
    writer.root_object[NameObject("/AcroForm")] = DictionaryObject(
        {NameObject("/Fields"): ArrayObject([parent, *others])}
    )
    return pdf_bytes(writer)


def test_stamped_fields_leave_the_form():
    both = nested_image_form("photo", "signature")
    result = fill(both, {"picture": None, "signing": png()})
    assert [field["name"] for field in inspect(result)] == ["group.photo"]
    # The signature inherits its type, so its image still keeps its proportions.
    drawn = PdfReader(BytesIO(result)).pages[0].get_contents().get_data()
    assert b"75 0 0 50 62.5 300 cm" in drawn
    for pdf in [both, nested_image_form("signature"), image_form()]:
        assert inspect(fill(pdf, {"picture": png(), "signing": png()})) == []


def test_detach_removes_only_emptied_parents():
    def node(*kids):
        return DictionaryObject({NameObject("/Kids"): ArrayObject(kids)})

    first, second, other = node(), node(), node()
    group = node(first, second)
    top = node(group, other)
    for child, parent in [(first, group), (second, group), (group, top), (other, top)]:
        child[NameObject("/Parent")] = parent
    core._detach(first)
    assert [kid is second for kid in group["/Kids"]] == [True]
    assert len(top["/Kids"]) == 2
    core._detach(second)
    assert [kid is other for kid in top["/Kids"]] == [True]


def test_detach_stops_on_a_parent_cycle():
    widget = DictionaryObject()
    widget[NameObject("/Parent")] = widget
    widget[NameObject("/Kids")] = ArrayObject([widget])
    faulthandler.dump_traceback_later(10, exit=True)
    try:
        core._detach(widget)
    finally:
        faulthandler.cancel_dump_traceback_later()
    assert widget["/Kids"] == []


def test_signature_type_on_a_parent_keeps_the_image_proportions():
    writer = PdfWriter(clone_from=PdfReader(BytesIO(image_form())))
    ref = writer.pages[0]["/Annots"][1]
    widget = ref.get_object()
    parent = DictionaryObject({NameObject("/Kids"): ArrayObject([ref])})
    for key in ("/T", "/TU", "/FT"):
        parent[NameObject(key)] = widget.pop(key)
    widget[NameObject("/Parent")] = writer._add_object(parent)
    result = fill(pdf_bytes(writer), {"picture": None, "signing": png()})
    drawn = PdfReader(BytesIO(result)).pages[0].get_contents().get_data()
    assert b"75 0 0 50 62.5 300 cm" in drawn
