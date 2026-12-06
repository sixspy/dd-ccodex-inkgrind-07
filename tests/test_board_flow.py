from backend.cut_stubs.fineness_block_release import FinenessGateError, assert_fineness_before_release
from backend.cut_stubs.trial_batch_retail_tag import TrialRetailError, assert_trial_not_marked_retail


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["service"] == "inkgrind"


def test_login_mixer01(client):
    r = client.post("/api/auth/login", json={"username": "mixer01", "password": "mixer01"})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["username"] == "mixer01"
    assert "token" in body


def test_board_requires_auth(client):
    r = client.get("/api/board")
    assert r.status_code == 401


def test_board_seed(client, auth_headers):
    r = client.get("/api/board", headers=auth_headers)
    assert r.status_code == 200
    data = r.json()
    assert len(data["columns"]) == 4
    names = [c["name"] for c in data["columns"]]
    assert names == ["研磨中", "待色样比对", "已锁定配方", "可调度"]


def test_create_and_fineness_advance(client, auth_headers):
    create = client.post(
        "/api/lots",
        headers=auth_headers,
        json={"lot_code": "IG-TEST-99", "hue_name": "测试红", "kettle_no": 1, "trial_batch": False},
    )
    assert create.status_code == 200
    lot_id = create.json()["id"]
    fin = client.post(f"/api/lots/{lot_id}/fineness", headers=auth_headers, json={"hegman": 7.2})
    assert fin.status_code == 200
    assert fin.json()["fineness_pass"] is True
    adv = client.post(f"/api/lots/{lot_id}/advance", headers=auth_headers, json={})
    assert adv.status_code == 200
    assert adv.json()["board_column"] == "待色样比对"


def test_fineness_gate_unit():
    lot = {"lot_code": "X", "board_column": "研磨中", "fineness_pass": False}
    try:
        assert_fineness_before_release(lot, "待色样比对")
        assert False, "should raise"
    except FinenessGateError:
        pass


def test_trial_retail_gate():
    lot = {"trial_batch": True}
    try:
        assert_trial_not_marked_retail(lot, True)
        assert False
    except TrialRetailError:
        pass


def test_kettle_feed_align(client, auth_headers):
    client.post("/api/kettles/3/align", headers=auth_headers, json={"aligned": False})
    r = client.post(
        "/api/kettles/3/feed",
        headers=auth_headers,
        json={
            "lot_id": 1,
            "channel": "A",
            "wet_weight_g": 50,
            "solvent_reduction_g": 2,
            "same_pen_aligned": True,
        },
    )
    assert r.status_code == 422


def test_lab_swatch(client, auth_headers):
    r = client.post(
        "/api/lab/swatch",
        headers=auth_headers,
        json={
            "lot_id": 2,
            "target_l": 38,
            "target_a": 32,
            "target_b": -28,
            "measured_l": 38.1,
            "measured_a": 31.8,
            "measured_b": -27.9,
        },
    )
    assert r.status_code == 200
    assert "delta_e" in r.json()


def test_rules_catalog(client):
    r = client.get("/api/rules")
    assert r.status_code == 200
    assert len(r.json()["rules"]) == 15