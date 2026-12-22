"""Role-based data isolation across farmers, field officers, and administrators.

Access rules:
- Farmer: sees and edits only their own household's plantings, forests, and activities.
- Field officer: sees and edits only farmers, plantings, forests, and activities they registered.
- Admin: sees all records across the platform for government oversight.
"""

from __future__ import annotations

from tests.conftest import auth, make_species


def _register_and_login(client, *, email: str, full_name: str, role: str) -> dict[str, str]:
    password = "test-password-123"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": full_name, "password": password, "role": role},
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _forest_payload(species_id: str, name: str, req_id: str) -> dict:
    return {
        "name": name,
        "species_id": species_id,
        "estimated_trees": 250,
        "distribution": "clusters",
        "status": "surviving",
        "district": "Bugesera",
        "boundary": [
            {"longitude": 30.05, "latitude": -1.95},
            {"longitude": 30.07, "latitude": -1.95},
            {"longitude": 30.07, "latitude": -1.93},
            {"longitude": 30.05, "latitude": -1.93},
        ],
        "client_request_id": req_id,
    }


def _seed_two_tenants(client, accounts):
    species = make_species(client, accounts)
    admin_h = auth(accounts, "admin")
    officer1_h = auth(accounts, "field_officer")
    officer2_h = _register_and_login(
        client,
        email="officer2@test.treelife.local",
        full_name="Officer Two",
        role="field_officer",
    )

    # Officer 1 registers Farmer A and opens a login for Farmer A
    r = client.post(
        "/api/v1/farmers",
        json={
            "display_name": "Farmer Alpha",
            "district": "Bugesera",
            "phone": "0788111111",
            "client_request_id": "scoping-farmer-a",
        },
        headers=officer1_h,
    )
    assert r.status_code == 201, r.text
    farmer_a = r.json()

    r = client.post(
        f"/api/v1/farmers/{farmer_a['id']}/login",
        json={"email": "farmer-a@test.treelife.local", "password": "test-password-123"},
        headers=officer1_h,
    )
    assert r.status_code == 201, r.text
    farmer_a_h = {
        "Authorization": (
            f"Bearer {client.post('/api/v1/auth/login', json={'email': 'farmer-a@test.treelife.local', 'password': 'test-password-123'}).json()['access_token']}"
        )
    }

    # Officer 2 registers Farmer B and opens a login for Farmer B
    r = client.post(
        "/api/v1/farmers",
        json={
            "display_name": "Farmer Beta",
            "district": "Kicukiro",
            "phone": "0788222222",
            "client_request_id": "scoping-farmer-b",
        },
        headers=officer2_h,
    )
    assert r.status_code == 201, r.text
    farmer_b = r.json()

    r = client.post(
        f"/api/v1/farmers/{farmer_b['id']}/login",
        json={"email": "farmer-b@test.treelife.local", "password": "test-password-123"},
        headers=officer2_h,
    )
    assert r.status_code == 201, r.text
    farmer_b_h = {
        "Authorization": (
            f"Bearer {client.post('/api/v1/auth/login', json={'email': 'farmer-b@test.treelife.local', 'password': 'test-password-123'}).json()['access_token']}"
        )
    }

    # Officer 1 plants a tree, batch, and forest for Farmer A
    t1 = client.post(
        "/api/v1/trees",
        json={
            "farmer_id": farmer_a["id"],
            "species_id": species["id"],
            "category": "fruit",
            "planting_date": "2024-03-01",
            "district": "Bugesera",
            "latitude": -2.1,
            "longitude": 30.1,
            "notes": "Officer 1 tree for Alpha",
            "client_request_id": "scoping-tree-1",
        },
        headers=officer1_h,
    )
    assert t1.status_code == 201, t1.text
    tree_a_officer = t1.json()

    # Farmer A also plants their own tree and forest directly
    t1_self = client.post(
        "/api/v1/trees",
        json={
            "species_id": species["id"],
            "category": "fruit",
            "planting_date": "2024-04-01",
            "district": "Bugesera",
            "latitude": -2.11,
            "longitude": 30.11,
            "notes": "Farmer Alpha self tree",
            "client_request_id": "scoping-tree-1-self",
        },
        headers=farmer_a_h,
    )
    assert t1_self.status_code == 201, t1_self.text
    tree_a_self = t1_self.json()

    b1 = client.post(
        "/api/v1/batches",
        json={
            "farmer_id": farmer_a["id"],
            "species_id": species["id"],
            "category": "fruit",
            "quantity": 15,
            "planting_date": "2024-03-05",
            "district": "Bugesera",
            "latitude": -2.12,
            "longitude": 30.12,
            "client_request_id": "scoping-batch-1",
        },
        headers=officer1_h,
    )
    assert b1.status_code == 201, b1.text
    batch_a = b1.json()

    f1 = client.post(
        "/api/v1/forests",
        json=_forest_payload(species["id"], "Alpha Stand", "scoping-forest-a"),
        headers=farmer_a_h,
    )
    assert f1.status_code == 201, f1.text
    forest_a = f1.json()

    f_off1 = client.post(
        "/api/v1/forests",
        json=_forest_payload(species["id"], "Officer 1 Stand", "scoping-forest-off1"),
        headers=officer1_h,
    )
    assert f_off1.status_code == 201, f_off1.text
    forest_off1 = f_off1.json()

    # Officer 2 plants a tree, batch, and forest for Farmer B
    t2 = client.post(
        "/api/v1/trees",
        json={
            "farmer_id": farmer_b["id"],
            "species_id": species["id"],
            "category": "fruit",
            "planting_date": "2024-03-10",
            "district": "Kicukiro",
            "latitude": -1.98,
            "longitude": 30.15,
            "notes": "Officer 2 tree for Beta",
            "client_request_id": "scoping-tree-2",
        },
        headers=officer2_h,
    )
    assert t2.status_code == 201, t2.text
    tree_b = t2.json()

    b2 = client.post(
        "/api/v1/batches",
        json={
            "farmer_id": farmer_b["id"],
            "species_id": species["id"],
            "category": "fruit",
            "quantity": 20,
            "planting_date": "2024-03-12",
            "district": "Kicukiro",
            "latitude": -1.99,
            "longitude": 30.16,
            "client_request_id": "scoping-batch-2",
        },
        headers=officer2_h,
    )
    assert b2.status_code == 201, b2.text
    batch_b = b2.json()

    f2 = client.post(
        "/api/v1/forests",
        json=_forest_payload(species["id"], "Officer 2 Stand", "scoping-forest-off2"),
        headers=officer2_h,
    )
    assert f2.status_code == 201, f2.text
    forest_off2 = f2.json()

    # Activities on Alpha's and Beta's trees
    m_a = client.post(
        "/api/v1/maintenance",
        json={
            "tree_id": tree_a_officer["id"],
            "activity_type": "watering",
            "performed_on": "2024-05-01",
            "notes": "Watered Alpha tree",
            "client_request_id": "scoping-maint-a",
        },
        headers=farmer_a_h,
    )
    assert m_a.status_code == 201, m_a.text

    m_b = client.post(
        "/api/v1/maintenance",
        json={
            "tree_id": tree_b["id"],
            "activity_type": "pruning",
            "performed_on": "2024-05-02",
            "notes": "Pruned Beta tree",
            "client_request_id": "scoping-maint-b",
        },
        headers=officer2_h,
    )
    assert m_b.status_code == 201, m_b.text

    g_a = client.post(
        "/api/v1/growth",
        json={
            "tree_id": tree_a_officer["id"],
            "measured_on": "2024-05-05",
            "height_m": 1.8,
            "dbh_cm": 5.0,
            "client_request_id": "scoping-growth-a",
        },
        headers=officer1_h,
    )
    assert g_a.status_code == 201, g_a.text

    g_b = client.post(
        "/api/v1/growth",
        json={
            "tree_id": tree_b["id"],
            "measured_on": "2024-05-06",
            "height_m": 2.4,
            "dbh_cm": 7.0,
            "client_request_id": "scoping-growth-b",
        },
        headers=officer2_h,
    )
    assert g_b.status_code == 201, g_b.text

    e_a = client.post(
        "/api/v1/events",
        json={
            "tree_id": tree_a_officer["id"],
            "event_type": "survival_check",
            "event_date": "2024-05-10",
            "status_after": "surviving",
            "notes": "Alpha check",
            "client_request_id": "scoping-event-a",
        },
        headers=officer1_h,
    )
    assert e_a.status_code == 201, e_a.text

    e_b = client.post(
        "/api/v1/events",
        json={
            "tree_id": tree_b["id"],
            "event_type": "survival_check",
            "event_date": "2024-05-11",
            "status_after": "surviving",
            "notes": "Beta check",
            "client_request_id": "scoping-event-b",
        },
        headers=officer2_h,
    )
    assert e_b.status_code == 201, e_b.text

    h_a = client.post(
        "/api/v1/harvests",
        json={
            "tree_id": tree_a_officer["id"],
            "harvested_on": "2024-06-01",
            "quantity": 12.0,
            "unit": "kg",
            "client_request_id": "scoping-harvest-a",
        },
        headers=farmer_a_h,
    )
    assert h_a.status_code == 201, h_a.text
    harvest_a = h_a.json()

    h_b = client.post(
        "/api/v1/harvests",
        json={
            "tree_id": tree_b["id"],
            "harvested_on": "2024-06-02",
            "quantity": 30.0,
            "unit": "kg",
            "client_request_id": "scoping-harvest-b",
        },
        headers=officer2_h,
    )
    assert h_b.status_code == 201, h_b.text
    harvest_b = h_b.json()

    s_a = client.post(
        "/api/v1/sales",
        json={
            "harvest_id": harvest_a["id"],
            "sold_on": "2024-06-03",
            "quantity": 10.0,
            "amount_rwf": 15000,
            "purpose": "sold",
            "buyer_name": "Alpha Market",
            "client_request_id": "scoping-sale-a",
        },
        headers=farmer_a_h,
    )
    assert s_a.status_code == 201, s_a.text

    s_b = client.post(
        "/api/v1/sales",
        json={
            "harvest_id": harvest_b["id"],
            "sold_on": "2024-06-04",
            "quantity": 25.0,
            "amount_rwf": 40000,
            "purpose": "sold",
            "buyer_name": "Beta Market",
            "client_request_id": "scoping-sale-b",
        },
        headers=officer2_h,
    )
    assert s_b.status_code == 201, s_b.text

    fb_a = client.post(
        "/api/v1/harvest-feedback",
        json={
            "harvest_id": harvest_a["id"],
            "kind": "experience",
            "body": "Good avocado season for Alpha.",
            "client_request_id": "scoping-fb-a",
        },
        headers=farmer_a_h,
    )
    assert fb_a.status_code == 201, fb_a.text

    fb_b = client.post(
        "/api/v1/harvest-feedback",
        json={
            "harvest_id": harvest_b["id"],
            "kind": "observation",
            "body": "Officer 2 verified Beta harvest.",
            "client_request_id": "scoping-fb-b",
        },
        headers=officer2_h,
    )
    assert fb_b.status_code == 201, fb_b.text

    return {
        "species": species,
        "admin_h": admin_h,
        "officer1_h": officer1_h,
        "officer2_h": officer2_h,
        "farmer_a_h": farmer_a_h,
        "farmer_b_h": farmer_b_h,
        "farmer_a": farmer_a,
        "farmer_b": farmer_b,
        "tree_a_officer": tree_a_officer,
        "tree_a_self": tree_a_self,
        "tree_b": tree_b,
        "batch_a": batch_a,
        "batch_b": batch_b,
        "forest_a": forest_a,
        "forest_off1": forest_off1,
        "forest_off2": forest_off2,
        "harvest_a": harvest_a,
        "harvest_b": harvest_b,
    }


def test_farmer_sees_only_own_plantings_and_activities(client, accounts):
    data = _seed_two_tenants(client, accounts)
    farmer_a_h = data["farmer_a_h"]

    # Trees: Farmer A sees officer-registered Alpha tree + self-registered tree, NOT Beta's tree
    trees = client.get("/api/v1/trees", headers=farmer_a_h)
    assert trees.status_code == 200
    tree_ids = {row["id"] for row in trees.json()["items"]}
    assert tree_ids == {data["tree_a_officer"]["id"], data["tree_a_self"]["id"]}
    assert data["tree_b"]["id"] not in tree_ids

    # Batches: only Alpha's batch
    batches = client.get("/api/v1/batches", headers=farmer_a_h)
    assert batches.status_code == 200
    assert {row["id"] for row in batches.json()["items"]} == {data["batch_a"]["id"]}

    # Forests: only Alpha's own forest, NOT Officer 1's or Officer 2's
    forests = client.get("/api/v1/forests", headers=farmer_a_h)
    assert forests.status_code == 200
    assert {row["id"] for row in forests.json()["items"]} == {data["forest_a"]["id"]}

    # Farmers list: only Alpha's own record
    farmers = client.get("/api/v1/farmers", headers=farmer_a_h)
    assert farmers.status_code == 200
    assert {row["id"] for row in farmers.json()} == {data["farmer_a"]["id"]}

    # Maintenance, growth, events, harvests, sales, overview, feedback
    maint = client.get("/api/v1/maintenance", headers=farmer_a_h).json()
    assert len(maint) == 1
    assert maint[0]["tree_id"] == data["tree_a_officer"]["id"]

    growth = client.get("/api/v1/growth", headers=farmer_a_h).json()
    assert len(growth) == 1
    assert growth[0]["tree_id"] == data["tree_a_officer"]["id"]

    events = client.get("/api/v1/events", headers=farmer_a_h).json()["items"]
    assert len(events) == 1
    assert events[0]["tree_id"] == data["tree_a_officer"]["id"]

    harvests = client.get("/api/v1/harvests", headers=farmer_a_h).json()
    assert {row["id"] for row in harvests} == {data["harvest_a"]["id"]}

    sales = client.get("/api/v1/sales", headers=farmer_a_h).json()
    assert len(sales) == 1
    assert sales[0]["harvest_id"] == data["harvest_a"]["id"]

    overview = client.get("/api/v1/harvests/overview", headers=farmer_a_h).json()
    assert overview["harvested_kg"] == 12.0
    assert overview["sales_rwf"] == 15000.0

    feedback = client.get("/api/v1/harvest-feedback", headers=farmer_a_h).json()
    assert len(feedback) == 1
    assert feedback[0]["harvest_id"] == data["harvest_a"]["id"]

    # Map & dashboard map: never leak Beta's tree/batch or other forests
    for endpoint in ("/api/v1/map", "/api/v1/dashboard/map"):
        features = client.get(endpoint, headers=farmer_a_h).json()["features"]
        feature_ids = {f["properties"]["id"] for f in features}
        assert data["tree_b"]["id"] not in feature_ids
        assert data["batch_b"]["id"] not in feature_ids
        assert data["forest_off1"]["id"] not in feature_ids
        assert data["forest_off2"]["id"] not in feature_ids
        assert data["tree_a_officer"]["id"] in feature_ids
        assert data["forest_a"]["id"] in feature_ids

    # Direct access / mutation of Farmer B's records is rejected with 404/403
    assert (
        client.get(f"/api/v1/trees/{data['tree_b']['id']}", headers=farmer_a_h).status_code == 404
    )
    assert (
        client.get(
            f"/api/v1/trees/{data['tree_b']['id']}/biography", headers=farmer_a_h
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/trees/{data['tree_b']['id']}",
            json={"notes": "Tamper"},
            headers=farmer_a_h,
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/batches/{data['batch_b']['id']}", headers=farmer_a_h).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/forests/{data['forest_off2']['id']}", headers=farmer_a_h).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/maintenance",
            json={
                "tree_id": data["tree_b"]["id"],
                "activity_type": "watering",
                "performed_on": "2024-05-20",
            },
            headers=farmer_a_h,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/growth",
            json={
                "tree_id": data["tree_b"]["id"],
                "measured_on": "2024-05-20",
                "height_m": 2.0,
            },
            headers=farmer_a_h,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/harvests",
            json={
                "tree_id": data["tree_b"]["id"],
                "harvested_on": "2024-06-10",
                "quantity": 5.0,
                "unit": "kg",
            },
            headers=farmer_a_h,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/sales",
            json={
                "harvest_id": data["harvest_b"]["id"],
                "sold_on": "2024-06-10",
                "quantity": 1.0,
                "amount_rwf": 1000,
                "purpose": "sold",
                "buyer_name": "Unauthorized Buyer",
            },
            headers=farmer_a_h,
        ).status_code
        == 404
    )


def test_field_officer_sees_only_own_farmers_and_records(client, accounts):
    data = _seed_two_tenants(client, accounts)
    officer1_h = data["officer1_h"]

    # Farmers: Officer 1 sees Farmer A, NOT Farmer B
    farmers = client.get("/api/v1/farmers", headers=officer1_h).json()
    assert {row["id"] for row in farmers} == {data["farmer_a"]["id"]}

    # Trees: Officer 1 sees tree they registered, NOT Officer 2's tree
    trees = client.get("/api/v1/trees", headers=officer1_h).json()["items"]
    assert {row["id"] for row in trees} == {data["tree_a_officer"]["id"]}

    # Batches: only Officer 1's batch
    batches = client.get("/api/v1/batches", headers=officer1_h).json()["items"]
    assert {row["id"] for row in batches} == {data["batch_a"]["id"]}

    # Forests: only Officer 1's stand, NOT Officer 2's stand
    forests = client.get("/api/v1/forests", headers=officer1_h).json()["items"]
    assert {row["id"] for row in forests} == {data["forest_off1"]["id"]}

    # Maintenance, growth, events, harvests, sales, overview, feedback exclude Officer 2
    maint = client.get("/api/v1/maintenance", headers=officer1_h).json()
    assert {row["tree_id"] for row in maint} == {data["tree_a_officer"]["id"]}

    growth = client.get("/api/v1/growth", headers=officer1_h).json()
    assert {row["tree_id"] for row in growth} == {data["tree_a_officer"]["id"]}

    events = client.get("/api/v1/events", headers=officer1_h).json()["items"]
    assert {row["tree_id"] for row in events} == {data["tree_a_officer"]["id"]}

    harvests = client.get("/api/v1/harvests", headers=officer1_h).json()
    assert {row["id"] for row in harvests} == {data["harvest_a"]["id"]}

    overview = client.get("/api/v1/harvests/overview", headers=officer1_h).json()
    assert overview["harvested_kg"] == 12.0
    assert overview["sales_rwf"] == 15000.0

    # Officer 1 cannot access, update, or attach Officer 2's farmer, tree, batch, or forest
    assert (
        client.patch(
            f"/api/v1/farmers/{data['farmer_b']['id']}",
            json={"notes": "Cross-officer tamper"},
            headers=officer1_h,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/trees",
            json={
                "farmer_id": data["farmer_b"]["id"],
                "species_id": data["species"]["id"],
                "category": "fruit",
                "planting_date": "2024-05-01",
                "district": "Kicukiro",
            },
            headers=officer1_h,
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/trees/{data['tree_b']['id']}", headers=officer1_h).status_code == 404
    )
    assert (
        client.patch(
            f"/api/v1/trees/{data['tree_b']['id']}",
            json={"notes": "Cross-officer tamper"},
            headers=officer1_h,
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/forests/{data['forest_off2']['id']}", headers=officer1_h).status_code
        == 404
    )


def test_admin_sees_all_records_across_officers_and_farmers(client, accounts):
    data = _seed_two_tenants(client, accounts)
    admin_h = data["admin_h"]

    farmers = client.get("/api/v1/farmers", headers=admin_h).json()
    assert {row["id"] for row in farmers} == {data["farmer_a"]["id"], data["farmer_b"]["id"]}

    trees = client.get("/api/v1/trees", headers=admin_h).json()["items"]
    assert {row["id"] for row in trees} == {
        data["tree_a_officer"]["id"],
        data["tree_a_self"]["id"],
        data["tree_b"]["id"],
    }

    batches = client.get("/api/v1/batches", headers=admin_h).json()["items"]
    assert {row["id"] for row in batches} == {data["batch_a"]["id"], data["batch_b"]["id"]}

    forests = client.get("/api/v1/forests", headers=admin_h).json()["items"]
    assert {row["id"] for row in forests} == {
        data["forest_a"]["id"],
        data["forest_off1"]["id"],
        data["forest_off2"]["id"],
    }

    maint = client.get("/api/v1/maintenance", headers=admin_h).json()
    assert len(maint) == 2

    growth = client.get("/api/v1/growth", headers=admin_h).json()
    assert len(growth) == 2

    events = client.get("/api/v1/events", headers=admin_h).json()["items"]
    assert len(events) == 2

    harvests = client.get("/api/v1/harvests", headers=admin_h).json()
    assert {row["id"] for row in harvests} == {data["harvest_a"]["id"], data["harvest_b"]["id"]}

    overview = client.get("/api/v1/harvests/overview", headers=admin_h).json()
    assert overview["harvested_kg"] == 42.0
    assert overview["sales_rwf"] == 55000.0

    feedback = client.get("/api/v1/harvest-feedback", headers=admin_h).json()
    assert len(feedback) == 2

    # Admin map includes records from every officer and farmer
    features = client.get("/api/v1/map", headers=admin_h).json()["features"]
    feature_ids = {f["properties"]["id"] for f in features}
    assert {
        data["tree_a_officer"]["id"],
        data["tree_a_self"]["id"],
        data["tree_b"]["id"],
        data["batch_a"]["id"],
        data["batch_b"]["id"],
        data["forest_a"]["id"],
        data["forest_off1"]["id"],
        data["forest_off2"]["id"],
    }.issubset(feature_ids)


def test_admin_sees_agent_and_self_registered_farmers_and_agent_farmer_counts(client, accounts):
    data = _seed_two_tenants(client, accounts)
    admin_h = data["admin_h"]

    # Add a self-registered farmer and an agent who only registered a farmer (no trees yet)
    _register_and_login(
        client,
        email="self-grower@test.treelife.local",
        full_name="Self Grower",
        role="farmer",
    )
    officer3_h = _register_and_login(
        client,
        email="officer3@test.treelife.local",
        full_name="Officer Three",
        role="field_officer",
    )
    extra = client.post(
        "/api/v1/farmers",
        json={
            "display_name": "Officer Three Farmer",
            "district": "Huye",
            "species_name": "Avocado",
            "variety_name": "Hass",
            "healthy_tree_count": 200,
            "client_request_id": "scoping-off3-farmer",
        },
        headers=officer3_h,
    )
    assert extra.status_code == 201, extra.text

    nursery = client.post(
        "/api/v1/sites",
        json={
            "name": "Huye Fruit Nursery",
            "site_type": "nursery_holding",
            "contact_person": "Eric Ndayisaba",
            "contact": "0788555666",
            "district": "Huye",
            "client_request_id": "scoping-off3-nursery",
        },
        headers=officer3_h,
    )
    assert nursery.status_code == 201, nursery.text

    farmers = client.get("/api/v1/farmers", headers=admin_h).json()
    by_name = {row["display_name"]: row for row in farmers}
    assert by_name["Self Grower"]["self_registered"] is True
    assert by_name["Farmer Alpha"]["self_registered"] is False
    assert by_name["Farmer Alpha"]["registered_by_name"] == "Test Officer"
    assert by_name["Farmer Alpha"]["trees"][0]["category"] == "fruit"
    assert by_name["Officer Three Farmer"]["self_registered"] is False
    assert by_name["Officer Three Farmer"]["registered_by_name"] == "Officer Three"

    board = client.get("/api/v1/agents/board", headers=admin_h).json()
    agents_by_name = {row["name"]: row for row in board["agents"]}
    assert agents_by_name["Test Officer"]["farmers_registered"] == 1
    assert agents_by_name["Test Officer"]["nurseries_registered"] == 0
    assert agents_by_name["Officer Two"]["farmers_registered"] == 1
    assert agents_by_name["Officer Three"]["farmers_registered"] == 1
    assert agents_by_name["Officer Three"]["nurseries_registered"] == 1
    assert agents_by_name["Officer Three"]["trees_registered"] == 0
