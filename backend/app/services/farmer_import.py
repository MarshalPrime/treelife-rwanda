"""Strict Excel (.xlsx) and CSV farmer document parser, template builder, and importer."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.errors import DomainError
from app.models.entities import DataOrigin, Farmer, Species, User
from app.schemas.valuechain import FarmerImportRowRead, normalize_supplier_type
from app.services.common import allocate_code, utcnow, write_audit
from app.services.registration import _commit
from app.services.valuechain import _phone_key

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_IMPORT_ROWS = 2000

TEMPLATE_HEADERS = [
    "Name",
    "Phone",
    "Type of Supplier",
    "Species",
    "Variety",
    "Area (Ha)",
    "Number of Healthy Trees",
    "Province",
    "District",
    "Sector",
    "Cell",
    "Village",
]

_EXPECTED_NORMALIZED = [
    {"name"},
    {"phone"},
    {"type of supplier"},
    {"species"},
    {"variety"},
    {"area(ha)"},
    {"number of health trees", "number of healthy trees"},
    {"province"},
    {"district"},
    {"sector"},
    {"cell"},
    {"village"},
]

_COL_REF_RE = re.compile(r"^([A-Za-z]+)")


def _normalize_header(raw: str) -> str:
    cleaned = raw.lstrip("\ufeff").strip().lower()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = re.sub(r"\s*\(\s*", "(", cleaned)
    cleaned = re.sub(r"\s*\)", ")", cleaned)
    return cleaned


def _col_index(cell_ref: str) -> int:
    match = _COL_REF_RE.match(cell_ref or "")
    if not match:
        return -1
    index = 0
    for ch in match.group(1).upper():
        index = index * 26 + (ord(ch) - ord("A") + 1)
    return index - 1


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _read_zip_member(archive: zipfile.ZipFile, name: str) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > MAX_UNCOMPRESSED_BYTES:
        raise DomainError("The uploaded spreadsheet is too large to process.", status_code=422)
    return archive.read(info)


def _find_first_sheet_path(archive: zipfile.ZipFile) -> str:
    names = set(archive.namelist())
    if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
        try:
            wb_root = ET.fromstring(_read_zip_member(archive, "xl/workbook.xml"))
            rels_root = ET.fromstring(_read_zip_member(archive, "xl/_rels/workbook.xml.rels"))
            rel_targets: dict[str, str] = {}
            for rel in rels_root:
                if _strip_ns(rel.tag) == "Relationship":
                    rid = rel.attrib.get("Id")
                    target = rel.attrib.get("Target")
                    if rid and target:
                        rel_targets[rid] = target
            for elem in wb_root.iter():
                if _strip_ns(elem.tag) == "sheet":
                    rid = next(
                        (val for key, val in elem.attrib.items() if _strip_ns(key) == "id"),
                        None,
                    )
                    if rid and rid in rel_targets:
                        target = rel_targets[rid].lstrip("/")
                        if not target.startswith("xl/"):
                            target = f"xl/{target}"
                        if target in names:
                            return target
        except ET.ParseError:
            pass
    for candidate in ("xl/worksheets/sheet1.xml",):
        if candidate in names:
            return candidate
    sheets = sorted(name for name in names if name.startswith("xl/worksheets/sheet"))
    if not sheets:
        raise DomainError(
            "Invalid Excel file: no worksheet was found. Download and use the TreeLife template.",
            status_code=422,
        )
    return sheets[0]


def _parse_xlsx_rows(raw_bytes: bytes) -> list[tuple[int, list[str]]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise DomainError(
            "Invalid Excel file. Upload a valid .xlsx or .csv document using the TreeLife template.",
            status_code=422,
        ) from exc

    with archive:
        total_uncompressed = sum(info.file_size for info in archive.infolist())
        if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
            raise DomainError("The uploaded spreadsheet is too large to process.", status_code=422)

        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            try:
                ss_root = ET.fromstring(_read_zip_member(archive, "xl/sharedStrings.xml"))
            except ET.ParseError as exc:
                raise DomainError("Invalid Excel shared strings table.", status_code=422) from exc
            for si in ss_root:
                if _strip_ns(si.tag) != "si":
                    continue
                parts = [elem.text or "" for elem in si.iter() if _strip_ns(elem.tag) == "t"]
                shared_strings.append("".join(parts))

        sheet_path = _find_first_sheet_path(archive)
        try:
            sheet_root = ET.fromstring(_read_zip_member(archive, sheet_path))
        except ET.ParseError as exc:
            raise DomainError("Invalid Excel worksheet XML.", status_code=422) from exc

        rows: list[tuple[int, list[str]]] = []
        seq_row = 0
        for elem in sheet_root.iter():
            if _strip_ns(elem.tag) != "row":
                continue
            seq_row += 1
            row_attr = elem.attrib.get("r")
            row_num = int(row_attr) if row_attr and row_attr.isdigit() else seq_row
            values: list[str] = []
            next_col = 0
            for cell in elem:
                if _strip_ns(cell.tag) != "c":
                    continue
                ref = cell.attrib.get("r", "")
                idx = _col_index(ref)
                if idx < 0:
                    idx = next_col
                next_col = idx + 1
                while len(values) <= idx:
                    values.append("")

                cell_type = cell.attrib.get("t", "")
                text = ""
                if cell_type == "s":
                    v_el = next((c for c in cell if _strip_ns(c.tag) == "v"), None)
                    if v_el is not None and v_el.text and v_el.text.strip().isdigit():
                        s_idx = int(v_el.text.strip())
                        if 0 <= s_idx < len(shared_strings):
                            text = shared_strings[s_idx]
                elif cell_type == "inlineStr":
                    parts = [sub.text or "" for sub in cell.iter() if _strip_ns(sub.tag) == "t"]
                    text = "".join(parts)
                else:
                    v_el = next((c for c in cell if _strip_ns(c.tag) == "v"), None)
                    if v_el is not None and v_el.text is not None:
                        text = v_el.text
                values[idx] = text
            rows.append((row_num, values))
        return rows


def _parse_csv_rows(raw_bytes: bytes) -> list[tuple[int, list[str]]]:
    try:
        decoded = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded = raw_bytes.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise DomainError("Could not read the CSV file encoding.", status_code=422) from exc

    sample = "\n".join(decoded.splitlines()[:5])
    delimiter = ","
    if "\t" in sample and sample.count("\t") >= sample.count(","):
        delimiter = "\t"
    elif ";" in sample and sample.count(";") > sample.count(","):
        delimiter = ";"

    reader = csv.reader(io.StringIO(decoded), delimiter=delimiter)
    return [(idx, row) for idx, row in enumerate(reader, start=1)]


def _read_spreadsheet(filename: str, raw_bytes: bytes) -> list[tuple[int, list[str]]]:
    if not raw_bytes:
        raise DomainError("The uploaded file is empty.", status_code=422)
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise DomainError("Choose a spreadsheet smaller than 5 MB.", status_code=422)

    lower = (filename or "").strip().lower()
    if lower.endswith(".xlsx"):
        return _parse_xlsx_rows(raw_bytes)
    if lower.endswith(".csv"):
        return _parse_csv_rows(raw_bytes)
    raise DomainError(
        "Unsupported file format. Upload an Excel (.xlsx) or CSV (.csv) document.",
        status_code=422,
    )


def _validate_headers(rows: list[tuple[int, list[str]]]) -> list[tuple[int, list[str]]]:
    non_empty = [(num, cells) for num, cells in rows if any(c.strip() for c in cells)]
    if not non_empty:
        raise DomainError("The uploaded document has no header row or data.", status_code=422)

    _, header_cells = non_empty[0]
    trimmed = list(header_cells)
    while trimmed and not trimmed[-1].strip():
        trimmed.pop()

    expected_list = ", ".join(TEMPLATE_HEADERS)
    if len(trimmed) != len(TEMPLATE_HEADERS):
        raise DomainError(
            f"Invalid document structure: expected exactly {len(TEMPLATE_HEADERS)} columns "
            f"({expected_list}), but found {len(trimmed)}. Download the template and keep the "
            "columns unchanged.",
            status_code=422,
        )

    mismatches: list[str] = []
    for idx, (actual, allowed) in enumerate(zip(trimmed, _EXPECTED_NORMALIZED, strict=True)):
        if _normalize_header(actual) not in allowed:
            mismatches.append(
                f"column {idx + 1} expected '{TEMPLATE_HEADERS[idx]}' but found '{actual.strip()}'"
            )

    if mismatches:
        raise DomainError(
            "Invalid document structure — columns were changed or out of order: "
            + "; ".join(mismatches[:4])
            + f". Required columns: {expected_list}.",
            status_code=422,
        )

    return non_empty[1:]


def _clean_cell(cells: list[str], index: int) -> str | None:
    if index >= len(cells):
        return None
    text = cells[index].strip()
    return text or None


def _clean_phone(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if re.fullmatch(r"\d+\.0+", cleaned):
        cleaned = cleaned.split(".", 1)[0]
    return cleaned[:30] or None


def _parse_float(raw: str | None, label: str) -> tuple[float | None, str | None]:
    if raw is None:
        return None, None
    cleaned = raw.replace(",", "").strip()
    try:
        val = float(cleaned)
    except ValueError:
        return None, f"{label} must be a number."
    if val < 0 or val > 100000:
        return None, f"{label} must be between 0 and 100,000."
    return round(val, 4), None


def _parse_int(raw: str | None, label: str) -> tuple[int | None, str | None]:
    if raw is None:
        return None, None
    cleaned = raw.replace(",", "").strip()
    if re.fullmatch(r"\d+\.0+", cleaned):
        cleaned = cleaned.split(".", 1)[0]
    if not re.fullmatch(r"\d+", cleaned):
        return None, f"{label} must be a whole number."
    val = int(cleaned)
    if val < 0 or val > 10_000_000:
        return None, f"{label} must be between 0 and 10,000,000."
    return val, None


@dataclass
class _ParsedRow:
    read: FarmerImportRowRead
    phone_key: str | None


def _parse_and_validate_rows(
    db: Session,
    filename: str,
    raw_bytes: bytes,
) -> list[_ParsedRow]:
    raw_rows = _read_spreadsheet(filename, raw_bytes)
    data_rows = _validate_headers(raw_rows)
    if len(data_rows) > MAX_IMPORT_ROWS:
        raise DomainError(
            f"Too many rows ({len(data_rows)}). Upload at most {MAX_IMPORT_ROWS} rows per file.",
            status_code=422,
        )

    existing_phones = {
        key
        for phone in db.scalars(select(Farmer.phone).where(Farmer.phone.is_not(None))).all()
        if (key := _phone_key(phone)) is not None
    }
    species_lookup = {
        sp.common_name.strip().casefold(): sp.common_name
        for sp in db.scalars(select(Species)).all()
    }

    seen_phones: set[str] = set()
    parsed: list[_ParsedRow] = []

    for row_num, cells in data_rows:
        if len(cells) > len(TEMPLATE_HEADERS) and any(
            c.strip() for c in cells[len(TEMPLATE_HEADERS) :]
        ):
            parsed.append(
                _ParsedRow(
                    read=FarmerImportRowRead(
                        row_number=row_num,
                        display_name=_clean_cell(cells, 0),
                        valid=False,
                        error="Row has unexpected data outside the 12 template columns.",
                    ),
                    phone_key=None,
                )
            )
            continue

        name = _clean_cell(cells, 0)
        phone = _clean_phone(_clean_cell(cells, 1))
        supplier_raw = _clean_cell(cells, 2)
        species_raw = _clean_cell(cells, 3)
        variety_raw = _clean_cell(cells, 4)
        area_raw = _clean_cell(cells, 5)
        trees_raw = _clean_cell(cells, 6)
        province = _clean_cell(cells, 7)
        district = _clean_cell(cells, 8)
        sector = _clean_cell(cells, 9)
        cell_name = _clean_cell(cells, 10)
        village = _clean_cell(cells, 11)

        errors: list[str] = []
        if not name:
            errors.append("Name is required.")
        elif len(name) > 200:
            errors.append("Name must be 200 characters or fewer.")

        supplier_type: str | None = None
        if supplier_raw is not None:
            try:
                supplier_type = normalize_supplier_type(supplier_raw)
            except ValueError as exc:
                errors.append(str(exc))

        area_val, area_err = _parse_float(area_raw, "Area(Ha)")
        if area_err:
            errors.append(area_err)

        trees_val, trees_err = _parse_int(trees_raw, "Number of Healthy Trees")
        if trees_err:
            errors.append(trees_err)

        species_name = (
            species_lookup.get(species_raw.casefold(), species_raw) if species_raw else None
        )
        variety_name = variety_raw[:200] if variety_raw else None

        phone_key = _phone_key(phone)
        if phone_key is not None:
            if phone_key in existing_phones:
                errors.append("A farmer with this phone number is already registered.")
            elif phone_key in seen_phones:
                errors.append("Duplicate phone number in this file.")

        valid = len(errors) == 0
        if valid and phone_key is not None:
            seen_phones.add(phone_key)

        parsed.append(
            _ParsedRow(
                read=FarmerImportRowRead(
                    row_number=row_num,
                    display_name=name,
                    phone=phone,
                    supplier_type=supplier_type,
                    species_name=species_name[:200] if species_name else None,
                    variety_name=variety_name,
                    area_hectares=area_val,
                    healthy_tree_count=trees_val,
                    province=province[:120] if province else None,
                    district=district[:120] if district else None,
                    sector=sector[:120] if sector else None,
                    cell=cell_name[:120] if cell_name else None,
                    village=village[:120] if village else None,
                    valid=valid,
                    error=" ".join(errors) if errors else None,
                ),
                phone_key=phone_key,
            )
        )

    return parsed


def preview_farmer_document(
    db: Session, filename: str, raw_bytes: bytes
) -> list[FarmerImportRowRead]:
    return [item.read for item in _parse_and_validate_rows(db, filename, raw_bytes)]


def import_farmer_document(
    db: Session,
    user: User,
    filename: str,
    raw_bytes: bytes,
) -> tuple[list[Farmer], list[FarmerImportRowRead]]:
    parsed = _parse_and_validate_rows(db, filename, raw_bytes)
    created: list[Farmer] = []
    skipped: list[FarmerImportRowRead] = []

    for item in parsed:
        row = item.read
        if not row.valid or not row.display_name:
            skipped.append(row)
            continue
        farmer = Farmer(
            public_code=allocate_code(db, Farmer, "FARM"),
            display_name=row.display_name,
            phone=row.phone,
            supplier_type=row.supplier_type,
            species_name=row.species_name,
            variety_name=row.variety_name,
            area_hectares=row.area_hectares,
            healthy_tree_count=row.healthy_tree_count,
            province=row.province,
            district=row.district,
            sector=row.sector,
            cell=row.cell,
            village=row.village,
            data_origin=DataOrigin.imported.value,
            registered_by=user.id,
            registered_at=utcnow(),
        )
        db.add(farmer)
        db.flush()
        write_audit(
            db,
            user,
            "create",
            "farmer",
            farmer.id,
            ["display_name", "phone", "supplier_type", "species_name", "district"],
        )
        created.append(farmer)

    if created:
        _commit(db)
    return created, skipped


def _col_letter(index: int) -> str:
    letters = ""
    current = index + 1
    while current > 0:
        current, rem = divmod(current - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def _build_sheet_xml(rows: list[list[str | int | float | None]]) -> str:
    row_xml_parts: list[str] = []
    for row_idx, row in enumerate(rows, start=1):
        cell_parts: list[str] = []
        for col_idx, val in enumerate(row):
            if val is None or val == "":
                continue
            ref = f"{_col_letter(col_idx)}{row_idx}"
            if isinstance(val, (int, float)):
                cell_parts.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                cell_parts.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>'
                )
        row_xml_parts.append(f'<row r="{row_idx}">{"".join(cell_parts)}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(row_xml_parts)}</sheetData>"
        "</worksheet>"
    )


def build_farmer_template_xlsx(
    sample_rows: list[list[str | int | float | None]] | None = None,
) -> bytes:
    """Generate a valid OOXML .xlsx template with the strict 12-column structure."""
    rows: list[list[str | int | float | None]] = [list(TEMPLATE_HEADERS)]
    if sample_rows is None:
        rows.append(
            [
                "Example Farmer Name",
                "0788000000",
                "Individual Farmer",
                "Avocado",
                "Hass",
                2.5,
                150,
                "Eastern",
                "Bugesera",
                "Mayange",
                "",
                "",
            ]
        )
    else:
        rows.extend(sample_rows)

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Farmers" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        archive.writestr("xl/worksheets/sheet1.xml", _build_sheet_xml(rows))
    return buffer.getvalue()
