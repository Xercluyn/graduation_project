"""HTTP API: students, validation messages, settings, groupings and the groups.json export."""

import json
import re

import pytest

from attention.classlevel import seating
from backend.app.main import create_app
from backend.app.schemas import (MSG_DIAGNOSIS, MSG_DUPLICATE_ID, MSG_GROUP_SIZE, MSG_NAME, MSG_NOT_FOUND,
                                 MSG_SCORES, MSG_STUDENT_ID, MSG_TOO_FEW)
from backend.app.seed import SAMPLE_NAMES

from .conftest import SCORES, add_student, logged_in, pseudo_id


def error(res, status, message):
    assert res.status_code == status, res.text
    assert res.json() == {"detail": message}


# ---------------------------------------------------------------- state and seed

def test_empty_state(client):
    assert client.get("/api/state").json() == {"groupSize": 5, "students": [], "history": []}


def test_seeded_state_matches_sample_data(seeded_client):
    state = seeded_client.get("/api/state").json()
    assert state["groupSize"] == 5
    students = state["students"]
    assert [s["name"] for s in students] == SAMPLE_NAMES
    assert [s["id"] for s in students] == [str(251001 + i) for i in range(40)]
    assert sum(s["registered"] for s in students) == 16
    assert all(s["registered"] == (i < 16) for i, s in enumerate(students))
    assert students[0]["scores"] == {"E": 2.5, "A": 3.0, "C": 2.5, "N": 2.0, "O": 3.0}
    assert students[1]["scores"] == {"E": 3.8, "A": 4.7, "C": 3.6, "N": 3.9, "O": 4.5}
    assert students[16]["scores"] is None
    assert [h["id"] for h in state["history"]] == ["hist-init-1"]
    assert [len(g["members"]) for g in state["history"][0]["groups"]] == [5, 5, 5]


def test_seed_runs_only_once(db_path):
    with logged_in(create_app(db_path=db_path, seed=True, serve_frontend=False)) as c:
        c.delete("/api/students/251001")
    with logged_in(create_app(db_path=db_path, seed=True, serve_frontend=False)) as c:
        ids = [s["id"] for s in c.get("/api/state").json()["students"]]
    assert len(ids) == 39 and "251001" not in ids


def test_env_variables(tmp_path, monkeypatch):
    path = tmp_path / "env.db"
    monkeypatch.setenv("TIPI_DB_PATH", str(path))
    monkeypatch.setenv("TIPI_SEED", "0")
    with logged_in(create_app(serve_frontend=False)) as c:
        assert c.get("/api/state").json()["students"] == []
    assert path.exists()


# ---------------------------------------------------------------- students CRUD

def test_create_update_delete(client):
    res = add_student(client, "251001", "山田 太郎")
    assert res.status_code == 200
    assert res.json() == {"id": "251001", "name": "山田 太郎", "registered": False, "scores": None}

    res = add_student(client, "251002", "  佐藤 花子  ", SCORES)
    assert res.json() == {"id": "251002", "name": "佐藤 花子", "registered": True, "scores": SCORES}

    res = client.put("/api/students/251001", json={"id": "251001", "name": "山田 一郎",
                                                   "registered": True, "scores": SCORES})
    assert res.status_code == 200
    assert res.json() == {"id": "251001", "name": "山田 一郎", "registered": True, "scores": SCORES}

    res = client.put("/api/students/251002", json={"id": "251002", "name": "佐藤 花子", "registered": False,
                                                   "scores": SCORES})
    assert res.json()["scores"] is None and res.json()["registered"] is False

    assert client.delete("/api/students/251001").status_code == 204
    assert [s["id"] for s in client.get("/api/state").json()["students"]] == ["251002"]
    error(client.delete("/api/students/251001"), 404, MSG_NOT_FOUND)


def test_numeric_id_is_accepted(client):
    assert add_student(client, 251001).json()["id"] == "251001"


@pytest.mark.parametrize("sid", ["", "12345", "1234567", "abcdef", "25100a", "１２３４５６", None, "251001\n1"])
def test_bad_student_id(client, sid):
    error(add_student(client, sid, "名前"), 400, MSG_STUDENT_ID)


@pytest.mark.parametrize("name", ["", "   ", None])
def test_missing_name(client, name):
    res = client.post("/api/students", json={"id": "251001", "name": name, "registered": False, "scores": None})
    error(res, 400, MSG_NAME)


@pytest.mark.parametrize("scores", [
    None,
    {},
    {**SCORES, "O": 7.5},
    {**SCORES, "E": 0.9},
    {"E": 4, "A": 4, "C": 4, "N": 4},
    {**SCORES, "A": "4"},
    {**SCORES, "C": True},
    [4, 4, 4, 4, 4],
])
def test_bad_scores(client, scores):
    error(add_student(client, "251001", "名前", scores, registered=True), 400, MSG_SCORES)


def test_body_errors_become_400(client):
    error(client.post("/api/students", json=[1, 2]), 400, MSG_STUDENT_ID)
    error(client.post("/api/students", content=b"{not json", headers={"content-type": "application/json"}),
          400, MSG_STUDENT_ID)
    error(client.put("/api/settings/group-size", json=[5]), 400, MSG_GROUP_SIZE)
    add_student(client, "251001")
    error(client.put("/api/students/251001/scores", json="x"), 400, MSG_DIAGNOSIS)


def test_duplicate_id(client):
    add_student(client, "251001")
    add_student(client, "251002")
    error(add_student(client, "251001"), 409, MSG_DUPLICATE_ID)
    res = client.put("/api/students/251002", json={"id": "251001", "name": "x", "registered": False})
    error(res, 409, MSG_DUPLICATE_ID)
    # keeping one's own id is not a duplicate
    res = client.put("/api/students/251002", json={"id": "251002", "name": "y", "registered": False})
    assert res.status_code == 200


def test_update_missing_student(client):
    res = client.put("/api/students/251009", json={"id": "251009", "name": "x", "registered": False})
    error(res, 404, MSG_NOT_FOUND)


def test_validation_order_matches_store(client):
    add_student(client, "251001")
    # id before name, name before duplicate, duplicate before scores
    error(add_student(client, "1", ""), 400, MSG_STUDENT_ID)
    res = client.post("/api/students", json={"id": "251001", "name": "", "registered": False})
    error(res, 400, MSG_NAME)
    error(add_student(client, "251001", "x", {"E": 9}, registered=True), 409, MSG_DUPLICATE_ID)


def test_rename_keeps_pseudo_id_and_position(client, db_path):
    add_student(client, "251001")
    add_student(client, "251002")
    assert pseudo_id(db_path, "251001") == "s001"
    res = client.put("/api/students/251001", json={"id": "251010", "name": "改名", "registered": False})
    assert res.status_code == 200 and res.json()["id"] == "251010"
    assert pseudo_id(db_path, "251010") == "s001"
    assert pseudo_id(db_path, "251001") is None
    assert [s["id"] for s in client.get("/api/state").json()["students"]] == ["251010", "251002"]


def test_pseudo_ids_are_never_reused(client, db_path):
    add_student(client, "251001")
    add_student(client, "251002")
    client.delete("/api/students/251002")
    add_student(client, "251003")
    assert pseudo_id(db_path, "251003") == "s003"
    # a rejected insert does not use up a number
    add_student(client, "251003")
    add_student(client, "251004")
    assert pseudo_id(db_path, "251004") == "s004"


# ---------------------------------------------------------------- scores

def test_set_scores(client):
    add_student(client, "251001")
    res = client.put("/api/students/251001/scores", json={"scores": SCORES})
    assert res.status_code == 200
    assert res.json() == {"id": "251001", "name": "生徒251001", "registered": True, "scores": SCORES}
    assert client.get("/api/state").json()["students"][0]["registered"] is True


@pytest.mark.parametrize("body", [{"scores": None}, {"scores": {**SCORES, "N": 8}}, {}, {"scores": [1, 2]}])
def test_set_bad_scores(client, body):
    add_student(client, "251001")
    error(client.put("/api/students/251001/scores", json=body), 400, MSG_DIAGNOSIS)


def test_set_scores_unknown_student(client):
    error(client.put("/api/students/251099/scores", json={"scores": SCORES}), 404, MSG_NOT_FOUND)


# ---------------------------------------------------------------- next id and settings

def test_next_id(client):
    assert client.get("/api/students/next-id").json() == {"id": "251001"}
    add_student(client, "251005")
    add_student(client, "251003")
    assert client.get("/api/students/next-id").json() == {"id": "251006"}


def test_next_id_seeded(seeded_client):
    assert seeded_client.get("/api/students/next-id").json() == {"id": "251041"}


@pytest.mark.parametrize("raw,expected", [(2, 2), (7, 7), (10, 10), ("4", 4), (6.0, 6)])
def test_group_size(client, raw, expected):
    res = client.put("/api/settings/group-size", json={"groupSize": raw})
    assert res.status_code == 200 and res.json() == {"groupSize": expected}
    assert client.get("/api/state").json()["groupSize"] == expected


@pytest.mark.parametrize("raw", [1, 11, 2.5, "abc", "", None, True, -3])
def test_bad_group_size(client, raw):
    error(client.put("/api/settings/group-size", json={"groupSize": raw}), 400, MSG_GROUP_SIZE)
    assert client.get("/api/state").json()["groupSize"] == 5


# ---------------------------------------------------------------- groupings

def register(client, n):
    for i in range(n):
        scores = {k: 1.0 + ((i * (j + 2) * 0.7) % 6.0) for j, k in enumerate("EACNO")}
        assert add_student(client, str(251001 + i), f"生徒{i}", scores).status_code == 200


@pytest.mark.parametrize("n", [0, 1])
def test_too_few_registered(client, n):
    register(client, n)
    add_student(client, "251100")  # unregistered students do not count
    error(client.post("/api/groupings", json={"groupSize": 5}), 400, MSG_TOO_FEW)
    assert client.get("/api/state").json()["history"] == []


def test_grouping_bad_size(seeded_client):
    for raw in (1, 11, "x", 3.5):
        error(seeded_client.post("/api/groupings", json={"groupSize": raw}), 400, MSG_GROUP_SIZE)


def test_grouping_seeded_16_by_5(seeded_client):
    res = seeded_client.post("/api/groupings", json={"groupSize": 5})
    assert res.status_code == 200, res.text
    rec = res.json()
    assert re.fullmatch(r"hist-\d+", rec["id"])
    assert re.fullmatch(r"\d{4}/\d{2}/\d{2} \d{2}:\d{2}", rec["createdAt"])
    assert rec["groupSize"] == 5 and rec["memberCount"] == 16
    assert rec["layoutId"].startswith("layout-")
    assert [len(g["members"]) for g in rec["groups"]] == [4, 4, 4, 4]
    assert [g["letter"] for g in rec["groups"]] == ["A", "B", "C", "D"]
    assert [g["name"] for g in rec["groups"]] == ["グループA", "グループB", "グループC", "グループD"]
    state = seeded_client.get("/api/state").json()
    registered = {s["id"]: s for s in state["students"] if s["registered"]}
    seen = [m["id"] for g in rec["groups"] for m in g["members"]]
    assert sorted(seen) == sorted(registered)
    for g in rec["groups"]:
        assert g["tier"] in (1, 2, 3)
        for k in ("score", "expected", "risk_tier3"):
            assert 0 <= g[k] <= 1
        for m in g["members"]:
            assert set(m) == {"id", "name", "scores"}
            assert m["name"] == registered[m["id"]]["name"]
            assert m["scores"] == registered[m["id"]]["scores"]


def test_grouping_7_by_3(client):
    register(client, 7)
    rec = client.post("/api/groupings", json={"groupSize": 3}).json()
    sizes = [len(g["members"]) for g in rec["groups"]]
    assert len(sizes) == 3 and sum(sizes) == 7 and max(sizes) - min(sizes) <= 1


def test_grouping_saves_group_size(seeded_client):
    seeded_client.post("/api/groupings", json={"groupSize": 3})
    assert seeded_client.get("/api/state").json()["groupSize"] == 3


def test_grouping_without_body_uses_setting(seeded_client):
    seeded_client.put("/api/settings/group-size", json={"groupSize": 4})
    rec = seeded_client.post("/api/groupings").json()
    assert rec["groupSize"] == 4 and [len(g["members"]) for g in rec["groups"]] == [4, 4, 4, 4]


def test_groups_json_is_pseudonymous(seeded_client):
    rec = seeded_client.post("/api/groupings", json={"groupSize": 5}).json()
    res = seeded_client.get(f"/api/groupings/{rec['id']}/groups.json")
    assert res.status_code == 200
    disposition = res.headers["content-disposition"]
    assert "attachment" in disposition and f"groups-{rec['layoutId']}.json" in disposition
    text = res.content.decode("utf-8")
    data = json.loads(text)
    seating.validate_groups(data)
    assert data["layout_id"] == rec["layoutId"]
    assert set(data["groups"]) == {"A", "B", "C", "D"}
    assert all(info["section"] == "treatment" for info in data["groups"].values())
    for s in seeded_client.get("/api/state").json()["students"]:
        assert s["id"] not in text
        assert s["name"] not in text
    for key in ('"scores"', '"E"', '"name"', "extraversion"):
        assert key not in text
    ids = [m["student_id"] for info in data["groups"].values() for m in info["members"]]
    assert len(ids) == 16 and all(re.fullmatch(r"s\d{3}", i) for i in ids)
    # group numbers in the record are the export's
    for g in rec["groups"]:
        info = data["groups"][g["letter"]]
        assert (g["tier"], g["score"], g["expected"], g["risk_tier3"]) == \
               (info["tier"], info["score"], info["expected"], info["risk_tier3"])
        assert len(g["members"]) == info["size"]


def test_groups_json_missing(seeded_client):
    assert seeded_client.get("/api/groupings/hist-0/groups.json").status_code == 404
    # the demo record was made by the old JS grouping and has no groups.json
    assert seeded_client.get("/api/groupings/hist-init-1/groups.json").status_code == 404


def test_history_persisted_newest_first(db_path):
    with logged_in(create_app(db_path=db_path, seed=True, serve_frontend=False)) as c:
        first = c.post("/api/groupings", json={"groupSize": 5}).json()
        second = c.post("/api/groupings", json={"groupSize": 4}).json()
        assert first["id"] != second["id"] and first["layoutId"] != second["layoutId"]
        assert c.get(f"/api/groupings/{first['id']}").json() == first
        error(c.get("/api/groupings/hist-0"), 404, "対象のグループ分けが見つかりません")
    with logged_in(create_app(db_path=db_path, seed=True, serve_frontend=False)) as c:
        history = c.get("/api/state").json()["history"]
    assert [h["id"] for h in history] == [second["id"], first["id"], "hist-init-1"]
    assert history[0] == second


def test_history_keeps_names_after_student_deleted(seeded_client):
    rec = seeded_client.post("/api/groupings", json={"groupSize": 5}).json()
    seeded_client.delete("/api/students/251001")
    assert seeded_client.get(f"/api/groupings/{rec['id']}").json() == rec


def test_cors_for_vite_dev_server(client):
    res = client.options("/api/state", headers={"Origin": "http://localhost:5173",
                                                "Access-Control-Request-Method": "GET"})
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
