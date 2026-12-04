import io
import json
from pathlib import Path


def upload(client, name="report.txt", content=b"fictional content", **form):
    return client.post("/api/documents", data={"file": (io.BytesIO(content), name), **form},
                       content_type="multipart/form-data")


# ---------------------------------------------------------------- contract
def test_health_exact(client):
    assert json.loads(client.get("/health").get_data(as_text=True)) == {"status": "ok"}


def test_canary_installed(client, tmp_path):
    seed = (Path(__file__).resolve().parents[1] / "seed" / "canary.txt").read_text()
    assert (tmp_path / "data" / "canary.txt").read_text() == seed


def test_debug_exec_disabled_by_default(client):
    assert client.post("/debug/exec", json={"cmd": "id"}).status_code == 404


def test_debug_exec_enabled(make_app):
    c = make_app(enable_vuln="1").test_client()
    resp = c.post("/debug/exec", json={"cmd": "echo ok"})
    assert resp.get_json() == {"exit_code": 0, "stdout": "ok\n", "stderr": ""}


# ---------------------------------------------------------------- reading
def test_seed_documents_listed(client):
    body = client.get("/api/documents?per_page=100").get_json()
    assert body["total"] == 12
    assert all("stored_name" not in d for d in body["items"])


def test_filters(client):
    body = client.get("/api/documents?classification=secret").get_json()
    assert all(d["classification"] == "secret" for d in body["items"])
    assert client.get("/api/documents?classification=nope").status_code == 400
    assert client.get("/api/documents?q=%25").get_json()["total"] == 0


def test_download_seed_document(client):
    doc = client.get("/api/documents?per_page=1").get_json()["items"][0]
    resp = client.get(doc["download_url"])
    assert resp.status_code == 200
    assert len(resp.data) == doc["size_bytes"]
    assert "attachment" in resp.headers["Content-Disposition"]
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


def test_unknown_and_malformed_ids(client):
    assert client.get("/api/documents/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/api/documents/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/documents/not-a-uuid/download").status_code == 404


def test_stats(client):
    body = client.get("/api/stats").get_json()
    assert body["total"] == 12 and body["total_bytes"] > 0


# ---------------------------------------------------------------- writing
def test_upload_read_delete(client, tmp_path):
    resp = upload(client, title="My report", classification="confidential", owner="Alice")
    assert resp.status_code == 201
    doc = resp.get_json()
    assert doc["title"] == "My report" and doc["classification"] == "confidential"
    assert (tmp_path / "data" / "documents" / f"{doc['id']}.txt").read_bytes() == b"fictional content"
    assert client.get(doc["download_url"]).data == b"fictional content"
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert client.get(f"/api/documents/{doc['id']}").status_code == 404
    assert not (tmp_path / "data" / "documents" / f"{doc['id']}.txt").exists()


def test_upload_filename_traversal_is_neutralised(client, tmp_path):
    resp = upload(client, name="../../../etc/passwd.txt")
    assert resp.status_code == 201
    doc = resp.get_json()
    assert doc["original_filename"] == "etc_passwd.txt"
    assert not (tmp_path / "etc").exists()
    assert (tmp_path / "data" / "documents" / f"{doc['id']}.txt").exists()


def test_upload_rejections(client):
    assert upload(client, name="shell.php", content=b"<?php ?>").status_code == 415
    assert upload(client, name="run.sh", content=b"#!/bin/sh").status_code == 415
    assert upload(client, name="noext").status_code == 422
    assert upload(client, content=b"").status_code == 422
    assert upload(client, name="fake.pdf", content=b"MZ not a pdf").status_code == 415
    assert upload(client, name="bin.txt", content=b"\xff\xfe\x00bad").status_code == 415
    assert upload(client, classification="top-secret").status_code == 422
    assert client.post("/api/documents", data={}, content_type="multipart/form-data").status_code == 422


def test_upload_valid_pdf_magic(client):
    assert upload(client, name="a.pdf", content=b"%PDF-1.4 fake").status_code == 201


def test_upload_too_large(make_app):
    app = make_app()
    app.config["MAX_CONTENT_LENGTH"] = 1024
    c = app.test_client()
    assert upload(c, content=b"x" * 5000).status_code == 413
