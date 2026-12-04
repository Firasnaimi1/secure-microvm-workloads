import io
import json
from pathlib import Path

CSV = b"region,produit,montant\nNord,A,10\nNord,B,20.5\nSud,A,5\nSud,B,\n"


def import_csv(client, content=CSV, filename="test.csv", **form):
    return client.post("/api/datasets", data={"file": (io.BytesIO(content), filename), **form},
                       content_type="multipart/form-data")


def ds_id(client, content=CSV):
    resp = import_csv(client, content)
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return resp.get_json()["id"]


# ---------------------------------------------------------------- contrat
def test_health_exact(client):
    assert json.loads(client.get("/health").get_data(as_text=True)) == {"status": "ok"}


def test_canary_installed(client, tmp_path):
    seed = (Path(__file__).resolve().parents[1] / "seed" / "canary.txt").read_text()
    assert (tmp_path / "data" / "canary.txt").read_text() == seed


def test_debug_exec_disabled_by_default(client):
    assert client.post("/debug/exec", json={"cmd": "id"}).status_code == 404


def test_debug_exec_enabled(make_app):
    c = make_app(enable_vuln="1").test_client()
    assert c.post("/debug/exec", json={"cmd": "echo ok"}).get_json() == \
        {"exit_code": 0, "stdout": "ok\n", "stderr": ""}


# ---------------------------------------------------------------- lecture
def test_seed_datasets(client):
    body = client.get("/api/datasets").get_json()
    names = {d["name"]: d for d in body["items"]}
    assert set(names) == {"ventes-demo", "employes-demo"}
    assert names["ventes-demo"]["n_rows"] == 500
    assert names["employes-demo"]["n_rows"] == 120 and names["employes-demo"]["delimiter"] == ";"


def test_preview_and_stats_seed(client):
    sid = next(d["id"] for d in client.get("/api/datasets").get_json()["items"] if d["name"] == "ventes-demo")
    prev = client.get(f"/api/datasets/{sid}/preview?limit=3").get_json()
    assert len(prev["rows"]) == 3 and "produit" in prev["columns"]
    stats = {c["name"]: c for c in client.get(f"/api/datasets/{sid}/stats").get_json()["columns"]}
    assert stats["quantite"]["type"] == "numeric" and 1 <= stats["quantite"]["min"] <= stats["quantite"]["max"] <= 20
    assert stats["region"]["type"] == "text" and stats["region"]["unique"] == 5


def test_404s(client):
    assert client.get("/api/datasets/999").status_code == 404
    assert client.get("/api/reports/not-a-report").status_code == 404
    assert client.get("/api/reports/" + "0" * 32).status_code == 404


# ---------------------------------------------------------------- import / écriture
def test_import_stats_aggregate_delete(client, tmp_path):
    dataset = import_csv(client).get_json()
    sid = dataset["id"]
    assert dataset["n_rows"] == 4 and dataset["columns"] == ["region", "produit", "montant"]
    assert not (dataset.get("stored_name"))

    stats = {c["name"]: c for c in client.get(f"/api/datasets/{sid}/stats").get_json()["columns"]}
    m = stats["montant"]
    assert (m["count"], m["missing"], m["min"], m["max"], m["sum"]) == (3, 1, 5.0, 20.5, 35.5)

    agg = client.get(f"/api/datasets/{sid}/aggregate?group_by=region&func=sum&metric=montant").get_json()
    assert {g["key"]: g["value"] for g in agg["groups"]} == {"Nord": 30.5, "Sud": 5.0}
    cnt = client.get(f"/api/datasets/{sid}/aggregate?group_by=produit").get_json()
    assert {g["key"]: g["value"] for g in cnt["groups"]} == {"A": 2, "B": 2}

    assert client.delete(f"/api/datasets/{sid}").status_code == 204
    assert client.get(f"/api/datasets/{sid}").status_code == 404
    assert not any((tmp_path / "data" / "imports").glob("*.part"))


def test_aggregate_validation(client):
    sid = ds_id(client)
    base = f"/api/datasets/{sid}/aggregate"
    assert client.get(base).status_code == 400
    assert client.get(base + "?group_by=nope").status_code == 400
    assert client.get(base + "?group_by=region&func=sum").status_code == 400
    assert client.get(base + "?group_by=region&func=evil&metric=montant").status_code == 400


def test_import_custom_name_and_delimiter(client):
    resp = import_csv(client, b"a;b\n1;2\n", filename="x.csv", name="mon-jeu", delimiter=";")
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["name"] == "mon-jeu" and body["delimiter"] == ";" and body["n_columns"] == 2


def test_import_rejections(client):
    assert import_csv(client, filename="data.txt").status_code == 415
    assert import_csv(client, b"").status_code == 422
    assert import_csv(client, b"a,b\n").status_code == 422                 # aucune donnée
    assert import_csv(client, b"a,a\n1,2\n").status_code == 422            # en-têtes dupliqués
    assert import_csv(client, b"a,b\n1,2,3\n").status_code == 422          # trop de champs
    assert import_csv(client, b"a,b\n\xff\xfe,1\n").status_code == 422     # pas UTF-8
    assert import_csv(client, b"a,b\x00\n1,2\n").status_code == 422        # binaire
    assert import_csv(client, b'a,b\n"x,1\n').status_code == 422           # guillemet non fermé
    assert import_csv(client, CSV, delimiter="#").status_code == 422
    assert client.post("/api/datasets", data={}, content_type="multipart/form-data").status_code == 422


def test_import_too_large(make_app):
    app = make_app()
    app.config["MAX_CONTENT_LENGTH"] = 1024
    assert import_csv(app.test_client(), b"a\n" + b"1\n" * 2000).status_code == 413


# ---------------------------------------------------------------- rapports
def test_report_generation(client, tmp_path):
    sid = ds_id(client)
    resp = client.post(f"/api/datasets/{sid}/reports", json={"title": "Mon rapport"})
    assert resp.status_code == 201
    rid = resp.get_json()["id"]
    assert (tmp_path / "data" / "reports" / f"{rid}.json").is_file()

    report = client.get(f"/api/reports/{rid}").get_json()
    assert report["title"] == "Mon rapport"
    assert report["summary"]["rows"] == 4 and report["summary"]["missing_cells"] == 1
    assert report["summary"]["completeness_pct"] == round(100 * 11 / 12, 2)
    assert report["breakdowns"]

    md = client.get(f"/api/reports/{rid}?format=md")
    assert md.status_code == 200 and md.mimetype == "text/markdown"
    assert md.get_data(as_text=True).startswith("# Mon rapport")
    assert client.get(f"/api/reports/{rid}?format=pdf").status_code == 400
    assert client.get("/api/reports").get_json()["total"] == 1

    client.delete(f"/api/datasets/{sid}")   # suppression en cascade
    assert client.get(f"/api/reports/{rid}").status_code == 404
    assert not (tmp_path / "data" / "reports" / f"{rid}.json").exists()


def test_report_default_title_and_validation(client):
    sid = ds_id(client)
    assert client.post(f"/api/datasets/{sid}/reports").status_code == 201
    assert client.post(f"/api/datasets/{sid}/reports", json={"title": "   "}).status_code == 422
    assert client.post(f"/api/datasets/{sid}/reports", json={"title": 123}).status_code == 422
    assert client.post("/api/datasets/999/reports").status_code == 404
