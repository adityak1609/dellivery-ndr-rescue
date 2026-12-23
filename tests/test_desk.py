from concurrent.futures import ThreadPoolExecutor

from rescue.desk import summary

HEAD = {"X-Demo-Workspace": "d" * 48, "X-Desk-Session": "1" * 48}


def open_demo(tms, **payload):
    res = tms.client.post("/api/demo/conversations", headers=HEAD, json=payload)
    assert res.status_code == 200
    cid = res.json()["conversation_id"]
    return "/api/desk/" + cid, "/api/demo/conversations/" + cid


def test_scope_and_takeover(tms):
    tms.start()
    desk, user = open_demo(tms)
    web = tms.client
    assert web.get("/api/desk").status_code == 403
    assert web.get(desk, headers={**HEAD, "X-Demo-Workspace": "c" * 48}).status_code == 404
    assert web.get("/api/desk/" + tms.url.split("/")[-1], headers=HEAD).status_code == 404
    assert (
        web.get(
            desk, headers={"X-Desk-Session": "a" * 48, "Authorization": "Bearer synthetic-ops"}
        ).status_code
        == 404
    )
    assert (
        web.post(desk + "/messages", headers=HEAD, json={"template": "desk_check"}).status_code
        == 409
    )
    other = {**HEAD, "X-Desk-Session": "2" * 48}
    with ThreadPoolExecutor(2) as pool:
        codes = list(
            pool.map(lambda h: web.post(desk + "/takeover", headers=h).status_code, [HEAD, other])
        )
    assert sorted(codes) == [200, 409]
    auth = [HEAD, other][codes.index(200)]
    assert (
        web.post(desk + "/messages", headers=auth, json={"template": "promise refund"}).status_code
        == 409
    )
    assert (
        web.post(desk + "/messages", headers=auth, json={"template": "desk_check"}).status_code
        == 200
    )
    history = web.get(user + "/chat").json()["chat"]
    assert history[-1]["author"] == "desk"
    for value in ("tomorrow morning", "yes", "STOP", "yes"):
        assert web.post(user + "/messages", json={"text": value}).json() == {"messages": []}
    assert web.post(desk + "/messages", headers=auth, json={"template": "ask"}).status_code == 409
    assert web.post(desk + "/takeover", headers=auth).status_code == 409
    assert (
        web.post(desk + "/messages", headers=auth, json={"template": "desk_check"}).status_code
        == 409
    )
    data = web.get(desk, headers=auth).json()
    assert data["timeline"]["suppressed"] and data["templates"] == {}
    assert [
        x["detail"]["action"] for x in data["timeline"]["events"] if x["kind"] == "write_started"
    ] == ["opt-out"]
    assert not tms.writes


def test_demo_examples_and_live_metrics(tms):
    web = tms.client
    assert web.post("/api/demo/examples", headers=HEAD).status_code == 200
    queue = web.get("/api/desk", headers=HEAD).json()
    m = queue["metrics"]
    assert m == {
        "contacted": 6,
        "resolved": 2,
        "median_seconds": 420,
        "timed": 2,
        "mature": 2,
        "delivered": 1,
        "pending": 4,
        "rescued_pct": 50,
        "cost_per_rescue": 6,
    }
    assert not tms.requests


def test_real_desk_release_never_restores_stale_consent(tms):
    cid = tms.start()["conversation_id"]
    route = "/api/desk/" + cid
    h = {"X-Desk-Session": "b" * 48, "Authorization": "Bearer synthetic-ops"}
    tms.turn("tomorrow morning")
    assert tms.client.post(route + "/takeover", headers=h).status_code == 200
    assert tms.turn("yes") == []
    assert tms.client.post(route + "/release", headers=h).status_code == 200
    assert tms.turn("yes") == []
    assert tms.timeline()["phase"] == "ops"
    assert not tms.effects


def test_rescue_is_a_physical_delivery(tms):
    desk, user = open_demo(tms)
    for value in ("tomorrow morning", "yes"):
        tms.client.post(user + "/messages", json={"text": value})
    result = tms.client.get(desk, headers=HEAD).json()
    assert result["timeline"]["phase"] == "scheduled"
    assert summary([])["rescued_pct"] is None
    assert (
        summary([{"opened": 1, "resolved": 30, "attempted": None, "outcome": None}])[
            "cost_per_rescue"
        ]
        is None
    )
    for _ in range(2):
        assert (
            tms.client.post(
                desk + "/outcome", headers=HEAD, json={"outcome": "delivered", "cost_paise": 500}
            ).status_code
            == 200
        )
    assert (
        tms.client.post(desk + "/outcome", headers=HEAD, json={"outcome": "rto"}).status_code == 409
    )
    assert tms.client.post(desk + "/takeover", headers=HEAD).status_code == 409
    assert tms.client.get(desk, headers=HEAD).json()["timeline"]["phase"] == "closed"
