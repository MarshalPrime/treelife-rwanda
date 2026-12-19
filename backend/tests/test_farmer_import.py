"""Tests for farmer supplier fields, template download, and strict Excel/CSV import."""

from app.services.farmer_import import TEMPLATE_HEADERS, build_farmer_template_xlsx
from tests.conftest import auth, make_species


def test_manual_farmer_saves_supplier_type_species_area_and_trees(client, accounts):
    created = client.post(
        "/api/v1/farmers",
        json={
            "display_name": "SYNTHETIC Bugesera Growers",
            "phone": "0788666215",
            "supplier_type": "Cooperative",
            "species_name": "Avocado",
            "variety_name": "Hass",
            "area_hectares": 4.5,
            "healthy_tree_count": 1200,
            "province": "Eastern",
            "district": "Bugesera",
            "sector": "Mayange",
            "client_request_id": "farmer-supplier-0001",
        },
        headers=auth(accounts),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["supplier_type"] == "cooperative"
    assert body["species_name"] == "Avocado"
    assert body["variety_name"] == "Hass"
    assert body["area_hectares"] == 4.5
    assert body["healthy_tree_count"] == 1200


def test_farmer_template_download_and_strict_xlsx_import(client, accounts):
    make_species(client, accounts, scientific_name="Persea americana", common_name="Avocado")
    headers = auth(accounts)

    tpl = client.get("/api/v1/farmers/template", headers=headers)
    assert tpl.status_code == 200
    assert "spreadsheetml.sheet" in tpl.headers["content-type"]

    xlsx_bytes = build_farmer_template_xlsx(
        sample_rows=[
            [
                "COCFM(HAVUGABAGABO Felicien)",
                788666215,
                "Individual Farmer",
                "Avocado",
                "hass",
                None,
                10000,
                None,
                "Bugesera",
                "Mayange",
                None,
                None,
            ],
            [
                None,
                None,
                "Cooperative",
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            ],
        ]
    )

    preview = client.post(
        "/api/v1/farmers/import/preview",
        files={
            "file": (
                "farmers.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert preview.status_code == 200, preview.text
    pdata = preview.json()
    assert pdata["total_rows"] == 2
    assert pdata["valid_count"] == 1
    assert pdata["invalid_count"] == 1
    row1 = pdata["rows"][0]
    assert row1["valid"] is True
    assert row1["display_name"] == "COCFM(HAVUGABAGABO Felicien)"
    assert row1["phone"] == "788666215"
    assert row1["supplier_type"] == "individual"
    assert row1["species_name"] == "Avocado"
    assert row1["variety_name"] == "hass"
    assert row1["area_hectares"] is None
    assert row1["healthy_tree_count"] == 10000
    assert row1["district"] == "Bugesera"
    assert row1["sector"] == "Mayange"
    assert pdata["rows"][1]["valid"] is False
    assert "Name is required" in (pdata["rows"][1]["error"] or "")

    imported = client.post(
        "/api/v1/farmers/import",
        files={
            "file": (
                "farmers.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert imported.status_code == 201, imported.text
    idata = imported.json()
    assert idata["created_count"] == 1
    assert idata["skipped_count"] == 1
    saved = idata["created"][0]
    assert saved["data_origin"] == "imported"
    assert saved["healthy_tree_count"] == 10000
    assert saved["supplier_type"] == "individual"

    # Re-uploading flags duplicate phone
    second_preview = client.post(
        "/api/v1/farmers/import/preview",
        files={
            "file": (
                "farmers.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert second_preview.status_code == 200
    assert second_preview.json()["valid_count"] == 0
    assert "already registered" in (second_preview.json()["rows"][0]["error"] or "")


def test_farmer_import_strictly_rejects_altered_structure_or_invalid_files(client, accounts):
    headers = auth(accounts)

    # Altered column name
    bad_csv = (
        ",".join(["Full Name", *TEMPLATE_HEADERS[1:]])
        + "\nTest Farmer,788111222,Individual Farmer,Avocado,Hass,2,50,Eastern,Bugesera,Mayange,,\n"
    ).encode()
    bad_header = client.post(
        "/api/v1/farmers/import/preview",
        files={"file": ("altered.csv", bad_csv, "text/csv")},
        headers=headers,
    )
    assert bad_header.status_code == 422
    assert "Invalid document structure" in bad_header.json()["detail"]

    # Missing column
    short_csv = (
        ",".join(TEMPLATE_HEADERS[:-1]) + "\nA,1,Cooperative,Avocado,Hass,1,10,E,B,M,C\n"
    ).encode()
    short_resp = client.post(
        "/api/v1/farmers/import/preview",
        files={"file": ("short.csv", short_csv, "text/csv")},
        headers=headers,
    )
    assert short_resp.status_code == 422
    assert "expected exactly 12 columns" in short_resp.json()["detail"]

    # Corrupted xlsx
    corrupt = client.post(
        "/api/v1/farmers/import/preview",
        files={"file": ("fake.xlsx", b"not-a-zip-file", "application/octet-stream")},
        headers=headers,
    )
    assert corrupt.status_code == 422

    # Valid CSV works
    valid_csv = (
        ",".join(TEMPLATE_HEADERS)
        + "\nKigali Co-op,0788222333,Cooperative,Mango,Kent,3.2,400,Kigali,Gasabo,Kimironko,,\n"
    ).encode()
    ok = client.post(
        "/api/v1/farmers/import",
        files={"file": ("farmers.csv", valid_csv, "text/csv")},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["created_count"] == 1
    assert ok.json()["created"][0]["supplier_type"] == "cooperative"
    assert ok.json()["created"][0]["area_hectares"] == 3.2

    # Case-insensitive headers (uppercase/lowercase/legacy spelling) are still accepted
    mixed_csv = (
        b"NAME,PHONE,type of supplier,SPECIES,variety,Area(Ha),Number of health trees,"
        b"province,district,sector,cell,village\n"
        b"Mixed Case Farmer,0788333444,individual farmer,Avocado,hass,1.5,250,Eastern,Bugesera,Mayange,,\n"
    )
    mixed_ok = client.post(
        "/api/v1/farmers/import/preview",
        files={"file": ("mixed.csv", mixed_csv, "text/csv")},
        headers=headers,
    )
    assert mixed_ok.status_code == 200, mixed_ok.text
    assert mixed_ok.json()["valid_count"] == 1
