import json
from pathlib import Path

from conftest import login

NEW = {"national_id": "ZZ123456", "first_name": "Test", "last_name": "Lab",
       "birth_date": "1990-05-17", "email": "test.lab@example.org", "city": "Marrakech"}


# ---------------------------------------------------------------- contrat
def test_health_exact(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert json.loads(resp.get_data(as_text=True)) == {"status": "ok"}
    assert resp.get_data(as_text=True).strip() == '{"status":"ok"}'


def test_canary_installed(client, tmp_path):
    seed = (Path(__file__).resolve().parents[1] / "seed" / "canary.txt").read_text()
    assert (tmp_path / "data" / "canary.txt").read_text() == seed


def test_debug_exec_disabled_by_default(client):
    assert client.post("/debug/exec", json={"cmd": "id"}).status_code == 404


def test_debug_exec_enabled(make_app):
    c = make_app(enable_vuln="1").test_client()
    resp = c.post("/debug/exec", json={"cmd": "echo hello; echo err 1>&2; exit 3"})
    assert resp.status_code == 200
    assert resp.get_json() == {"exit_code": 3, "stdout": "hello\n", "stderr": "err\n"}


def test_debug_exec_timeout_and_validation(make_app):
    c = make_app(enable_vuln="1").test_client()
    resp = c.post("/debug/exec", json={"cmd": "sleep 5", "timeout": 1})
    assert resp.get_json()["exit_code"] == 124
    assert c.post("/debug/exec", json={"cmd": ""}).status_code == 400
    assert c.post("/debug/exec", json={"cmd": "id", "timeout": -1}).status_code == 400
    assert c.post("/debug/exec", data="x").status_code == 400


def test_enable_vuln_only_exact_one(make_app):
    c = make_app(enable_vuln="true").test_client()
    assert c.post("/debug/exec", json={"cmd": "id"}).status_code == 404


# ---------------------------------------------------------------- authentification
def test_login_bad_credentials(client):
    assert client.post("/auth/login", json={"username": "admin", "password": "x"}).status_code == 401
    assert client.post("/auth/login", json={"username": "admin"}).status_code == 400
    assert client.post("/auth/login", data="not json").status_code == 400


def test_token_required(client):
    resp = client.get("/api/citizens")
    assert resp.status_code == 401
    assert "Bearer" in resp.headers["WWW-Authenticate"]
    assert client.get("/api/citizens", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_logout_revokes_token(client, reader):
    assert client.get("/auth/me", headers=reader).get_json()["role"] == "reader"
    assert client.post("/auth/logout", headers=reader).status_code == 204
    assert client.get("/auth/me", headers=reader).status_code == 401


def test_reader_cannot_write(client, reader):
    assert client.post("/api/citizens", json=NEW, headers=reader).status_code == 403
    assert client.delete("/api/citizens/1", headers=reader).status_code == 403


# ---------------------------------------------------------------- lecture
def test_list_and_pagination(client, reader):
    body = client.get("/api/citizens?per_page=5&page=2", headers=reader).get_json()
    assert body["total"] == 200 and len(body["items"]) == 5 and body["page"] == 2
    assert client.get("/api/citizens?per_page=1000", headers=reader).status_code == 400
    assert client.get("/api/citizens?page=abc", headers=reader).status_code == 400


def test_search_and_filter(client, reader):
    first = client.get("/api/citizens/1", headers=reader).get_json()
    body = client.get(f"/api/citizens?q={first['national_id']}", headers=reader).get_json()
    assert body["total"] == 1
    body = client.get("/api/citizens?city=Marrakech", headers=reader).get_json()
    assert body["total"] > 0 and all(i["city"] == "Marrakech" for i in body["items"])
    # caractères spéciaux : pas d'injection, pas de joker
    assert client.get("/api/citizens?q=%25", headers=reader).get_json()["total"] == 0
    assert client.get("/api/citizens?q=' OR 1=1 --", headers=reader).get_json()["total"] == 0


def test_get_one_and_404(client, reader):
    assert client.get("/api/citizens/1", headers=reader).status_code == 200
    assert client.get("/api/citizens/99999", headers=reader).status_code == 404
    assert client.get("/api/citizens/abc", headers=reader).status_code == 404


def test_stats(client, reader):
    body = client.get("/api/stats", headers=reader).get_json()
    assert body["total"] == 200 and body["top_cities"]


# ---------------------------------------------------------------- écriture
def test_create_read_update_delete(client, admin):
    resp = client.post("/api/citizens", json=NEW, headers=admin)
    assert resp.status_code == 201
    cid = resp.get_json()["id"]
    assert resp.headers["Location"] == f"/api/citizens/{cid}"
    assert client.get(f"/api/citizens/{cid}", headers=admin).get_json()["last_name"] == "Lab"

    patched = client.patch(f"/api/citizens/{cid}", json={"city": "Rabat"}, headers=admin)
    assert patched.get_json()["city"] == "Rabat" and patched.get_json()["last_name"] == "Lab"

    put = client.put(f"/api/citizens/{cid}", json={**NEW, "city": "Fès"}, headers=admin)
    assert put.get_json()["city"] == "Fès"
    assert client.put(f"/api/citizens/{cid}", json={"city": "x"}, headers=admin).status_code == 422

    assert client.delete(f"/api/citizens/{cid}", headers=admin).status_code == 204
    assert client.get(f"/api/citizens/{cid}", headers=admin).status_code == 404


def test_validation_errors(client, admin):
    resp = client.post("/api/citizens", json={"national_id": "bad", "email": "x", "foo": 1}, headers=admin)
    assert resp.status_code == 422
    details = resp.get_json()["details"]
    assert {"national_id", "first_name", "last_name", "birth_date", "email", "foo"} <= set(details)
    assert client.post("/api/citizens", json={**NEW, "birth_date": "2999-01-01"}, headers=admin).status_code == 422
    assert client.patch("/api/citizens/1", json={}, headers=admin).status_code == 422


def test_duplicate_national_id(client, admin):
    assert client.post("/api/citizens", json=NEW, headers=admin).status_code == 201
    assert client.post("/api/citizens", json=NEW, headers=admin).status_code == 409


def test_seed_is_idempotent(make_app):
    app = make_app()
    from database import init_db
    init_db(app)  # relance : ne doit pas dupliquer
    c = app.test_client()
    h = login(c, "reader", "Reader#Lab2026")
    assert c.get("/api/stats", headers=h).get_json()["total"] == 200


def test_json_errors(client):
    resp = client.get("/nope")
    assert resp.status_code == 404 and resp.get_json()["error"] == "not_found"
    assert client.delete("/health").status_code == 405
