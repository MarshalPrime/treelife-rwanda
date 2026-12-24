"""A forest stand is saved as one boundary with a calculated area."""

from tests.conftest import auth, make_species


def _boundary():
    return [
        {"longitude": 30.05, "latitude": -1.95},
        {"longitude": 30.07, "latitude": -1.95},
        {"longitude": 30.07, "latitude": -1.93},
        {"longitude": 30.05, "latitude": -1.93},
    ]


def _payload(species_id: str, **overrides):
    body = {
        "name": "SYNTHETIC Test stand",
        "species_id": species_id,
        "estimated_trees": 400,
        "distribution": "clusters",
        "status": "surviving",
        "description": "SYNTHETIC DEMONSTRATION RECORD.",
        "district": "Bugesera",
        "boundary": _boundary(),
        "client_request_id": "forest-request-0001",
    }
    body.update(overrides)
    return body


def test_officer_saves_a_forest_and_the_map_shades_it(client, accounts):
    species = make_species(client, accounts)
    created = client.post(
        "/api/v1/forests",
        json=_payload(species["id"]),
        headers=auth(accounts),
    )
    assert created.status_code == 201, created.text
    forest = created.json()
    assert forest["public_code"].startswith("FOREST-")
    assert forest["area_hectares"] > 100
    assert forest["estimated_trees"] == 400
    assert len(forest["boundary"]) == 4

    replay = client.post(
        "/api/v1/forests",
        json=_payload(species["id"]),
        headers=auth(accounts),
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == forest["id"]

    viewer = client.post(
        "/api/v1/forests",
        json=_payload(species["id"], client_request_id="forest-request-0002"),
        headers=auth(accounts, "viewer"),
    )
    assert viewer.status_code == 403

    listed = client.get("/api/v1/forests?distribution=clusters", headers=auth(accounts, "viewer"))
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    mapped = client.get("/api/v1/map?kind=forest", headers=auth(accounts, "viewer"))
    assert mapped.status_code == 200, mapped.text
    features = mapped.json()["features"]
    assert len(features) == 1
    assert features[0]["geometry"]["type"] == "Polygon"
    assert features[0]["properties"]["estimated_trees"] == 400
    assert features[0]["properties"]["area_hectares"] == forest["area_hectares"]

    updated = client.put(
        f"/api/v1/forests/{forest['id']}",
        json=_payload(
            species["id"],
            name="SYNTHETIC Test stand revised",
            estimated_trees=450,
            distribution="rows",
            status="stressed",
            client_request_id=None,
            boundary=[
                {"longitude": 30.05, "latitude": -1.95},
                {"longitude": 30.09, "latitude": -1.95},
                {"longitude": 30.09, "latitude": -1.93},
                {"longitude": 30.05, "latitude": -1.93},
            ],
        ),
        headers=auth(accounts, "admin"),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "SYNTHETIC Test stand revised"
    assert updated.json()["area_hectares"] > forest["area_hectares"]
    assert updated.json()["distribution"] == "rows"

    registered = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "SYNTHETIC Forest Farmer",
            "email": "forest-farmer@test.treelife.local",
            "password": "farmer-password-123",
            "role": "farmer",
        },
    )
    assert registered.status_code == 201, registered.text
    signed_in = client.post(
        "/api/v1/auth/login",
        json={"email": "forest-farmer@test.treelife.local", "password": "farmer-password-123"},
    )
    assert signed_in.status_code == 200, signed_in.text
    farmer_headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}
    farmer_created = client.post(
        "/api/v1/forests",
        json=_payload(
            species["id"],
            name="SYNTHETIC Farmer woodlot",
            client_request_id="forest-request-farmer",
        ),
        headers=farmer_headers,
    )
    assert farmer_created.status_code == 201, farmer_created.text
    assert farmer_created.json()["name"] == "SYNTHETIC Farmer woodlot"


def test_a_boundary_needs_three_corners(client, accounts):
    species = make_species(
        client, accounts, scientific_name="Grevillea robusta", common_name="Grevillea"
    )
    response = client.post(
        "/api/v1/forests",
        json=_payload(
            species["id"],
            client_request_id="forest-request-short",
            boundary=[
                {"longitude": 30.05, "latitude": -1.95},
                {"longitude": 30.06, "latitude": -1.95},
            ],
        ),
        headers=auth(accounts),
    )
    assert response.status_code == 422


def test_forest_trees_are_counted_for_farmers_officers_and_admin(client, accounts):
    species = make_species(
        client, accounts, scientific_name="Eucalyptus grandis", common_name="Eucalyptus"
    )
    # Register a farmer and add a 10,000-tree forest stand under their account.
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "SYNTHETIC Forest Counter Farmer",
            "email": "forest-count-farmer@test.treelife.local",
            "password": "farmer-password-123",
            "role": "farmer",
            "district": "Bugesera",
        },
    )
    assert registered.status_code == 201, registered.text
    signed_in = client.post(
        "/api/v1/auth/login",
        json={
            "email": "forest-count-farmer@test.treelife.local",
            "password": "farmer-password-123",
        },
    )
    assert signed_in.status_code == 200, signed_in.text
    farmer_headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}

    farmer_forest = client.post(
        "/api/v1/forests",
        json=_payload(
            species["id"],
            name="SYNTHETIC Rwankuba forest",
            estimated_trees=10_000,
            status="surviving",
            district="Bugesera",
            client_request_id="forest-count-farmer-1",
        ),
        headers=farmer_headers,
    )
    assert farmer_forest.status_code == 201, farmer_forest.text

    # Add a 2,500-tree forest stand under the field officer account.
    officer_forest = client.post(
        "/api/v1/forests",
        json=_payload(
            species["id"],
            name="SYNTHETIC Officer stand",
            estimated_trees=2_500,
            status="stressed",
            district="Rwamagana",
            client_request_id="forest-count-officer-1",
        ),
        headers=auth(accounts),
    )
    assert officer_forest.status_code == 201, officer_forest.text

    # Farmer sees their own 10,000 trees across dashboard, stats, overview, and farmer profile.
    f_dash = client.get("/api/v1/dashboard", headers=farmer_headers)
    assert f_dash.status_code == 200, f_dash.text
    f_summary = f_dash.json()["summary"]
    assert f_summary["recorded_trees"] == 10_000
    assert f_summary["standing_trees"] == 10_000
    assert f_summary["healthy_trees"] == 10_000
    assert f_summary["checked_trees"] == 10_000
    assert f_summary["surviving_trees"] == 10_000
    assert f_summary["survival_percent"] == 100

    f_stats = client.get("/api/v1/stats", headers=farmer_headers)
    assert f_stats.status_code == 200, f_stats.text
    assert f_stats.json()["forests"] == 1
    assert f_stats.json()["total_trees"] == 10_000

    f_overview = client.get("/api/v1/overview/mine", headers=farmer_headers)
    assert f_overview.status_code == 200, f_overview.text
    assert f_overview.json()["recorded_trees"] == 10_000
    assert f_overview.json()["surviving_trees"] == 10_000

    f_me = client.get("/api/v1/farmers/me", headers=farmer_headers)
    assert f_me.status_code == 200, f_me.text
    assert f_me.json()["forest_trees"] == 10_000
    assert f_me.json()["total_trees"] == 10_000

    # Field officer sees their own 2,500 trees across dashboard, stats, overview, and analytics.
    o_dash = client.get("/api/v1/dashboard", headers=auth(accounts))
    assert o_dash.status_code == 200, o_dash.text
    assert o_dash.json()["summary"]["recorded_trees"] == 2_500
    assert o_dash.json()["summary"]["moderate_trees"] == 2_500

    o_stats = client.get("/api/v1/stats", headers=auth(accounts))
    assert o_stats.status_code == 200, o_stats.text
    assert o_stats.json()["forests"] == 1
    assert o_stats.json()["total_trees"] == 2_500

    o_overview = client.get("/api/v1/overview/officer", headers=auth(accounts))
    assert o_overview.status_code == 200, o_overview.text
    assert o_overview.json()["recorded_trees"] == 2_500

    # Admin sees all 12,500 forest trees across dashboard, stats, analytics, agents board, and farmers.
    a_dash = client.get("/api/v1/dashboard", headers=auth(accounts, "admin"))
    assert a_dash.status_code == 200, a_dash.text
    assert a_dash.json()["summary"]["recorded_trees"] == 12_500
    assert a_dash.json()["summary"]["healthy_trees"] == 10_000
    assert a_dash.json()["summary"]["moderate_trees"] == 2_500

    a_stats = client.get("/api/v1/stats", headers=auth(accounts, "admin"))
    assert a_stats.status_code == 200, a_stats.text
    assert a_stats.json()["forests"] == 2
    assert a_stats.json()["total_trees"] == 12_500

    a_analytics = client.get("/api/v1/analytics", headers=auth(accounts, "admin"))
    assert a_analytics.status_code == 200, a_analytics.text
    assert a_analytics.json()["recorded_trees"] == 12_500

    a_board = client.get("/api/v1/agents/board", headers=auth(accounts, "admin"))
    assert a_board.status_code == 200, a_board.text
    board_by_name = {row["name"]: row["trees_registered"] for row in a_board.json()["agents"]}
    board_by_id = {row["id"]: row["trees_registered"] for row in a_board.json()["agents"]}
    assert board_by_name["SYNTHETIC Forest Counter Farmer"] == 10_000
    assert board_by_id[accounts["field_officer"]["id"]] == 2_500

    a_farmers = client.get("/api/v1/farmers", headers=auth(accounts, "admin"))
    assert a_farmers.status_code == 200, a_farmers.text
    farmer_row = next(
        row for row in a_farmers.json() if row["display_name"] == "SYNTHETIC Forest Counter Farmer"
    )
    assert farmer_row["forest_trees"] == 10_000
    assert farmer_row["total_trees"] == 10_000

    # Country overview also includes all forest trees.
    country = client.get("/api/v1/overview/country", headers=auth(accounts, "viewer"))
    assert country.status_code == 200, country.text
    assert country.json()["recorded_trees"] == 12_500
