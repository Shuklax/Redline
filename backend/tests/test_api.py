import pytest
from fastapi.testclient import TestClient

from redline.api.main import app
from redline.jobs import process_one


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def signup(c: TestClient, email: str, name: str = "Test User") -> dict:
    r = c.post("/api/auth/signup", json={"email": email, "name": name, "password": "correct-horse"})
    assert r.status_code == 201, r.text
    return r.json()


def login(c: TestClient, email: str) -> None:
    assert c.post("/api/auth/login", json={"email": email, "password": "correct-horse"}).status_code == 200


def test_auth_flow(client):
    me = signup(client, "owner@example.com", "Olive Owner")
    assert me["workspaces"][0]["role"] == "owner"
    assert client.get("/api/auth/me").json()["email"] == "owner@example.com"
    assert client.post("/api/auth/signup", json={"email": "owner@example.com", "name": "x", "password": "12345678"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "wrong-pass"}).status_code == 401
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


def test_comparison_lifecycle_and_roles(client, tender_a):
    signup(client, "viewer@example.com")
    signup(client, "rev@example.com")
    me = signup(client, "boss@example.com")
    ws = me["workspaces"][0]["id"]
    assert client.post(f"/api/workspaces/{ws}/members", json={"email": "viewer@example.com", "role": "viewer"}).status_code == 201
    assert client.post(f"/api/workspaces/{ws}/members", json={"email": "rev@example.com", "role": "reviewer"}).status_code == 201
    assert client.post(f"/api/workspaces/{ws}/members", json={"email": "nobody@example.com", "role": "viewer"}).status_code == 404

    # Viewers can't upload.
    login(client, "viewer@example.com")
    files = {"old_file": ("v1.pdf", tender_a[0], "application/pdf"), "new_file": ("v2.pdf", tender_a[1], "application/pdf")}
    assert client.post(f"/api/workspaces/{ws}/comparisons", files=files).status_code == 403

    # Reviewers can, and the job produces findings.
    login(client, "rev@example.com")
    r = client.post(f"/api/workspaces/{ws}/comparisons", files=files, data={"title": "Corrigendum 1", "model": "heuristic"})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    assert r.json()["status"] == "queued"
    while process_one():
        pass
    d = client.get(f"/api/comparisons/{cid}").json()
    assert d["status"] == "done" and d["findings"] and d["your_role"] == "reviewer"
    assert d["old_document"]["pages"][0]["width"] > 0
    fid = d["findings"][0]["id"]
    r = client.patch(f"/api/findings/{fid}", json={"review_status": "accepted", "note": "checked"})
    assert r.status_code == 200 and r.json()["reviewed_by"] == "rev@example.com"

    login(client, "viewer@example.com")
    assert client.get(f"/api/comparisons/{cid}").status_code == 200
    assert client.patch(f"/api/findings/{fid}", json={"review_status": "rejected"}).status_code == 403
    assert client.get(f"/api/documents/{d['new_document']['id']}/file").content.startswith(b"%PDF")

    # Outsiders get 404, not 403.
    signup(client, "outsider@example.com")
    assert client.get(f"/api/comparisons/{cid}").status_code == 404

    login(client, "boss@example.com")
    usage = client.get(f"/api/workspaces/{ws}/usage").json()
    totals = {t["metric"]: t["quantity"] for t in usage["totals"]}
    assert totals["comparisons"] == 1 and totals["pages_processed"] == 6
    actions = [a["action"] for a in client.get(f"/api/workspaces/{ws}/audit").json()]
    assert "finding.accepted" in actions and "member.added" in actions
    csv = client.get(f"/api/comparisons/{cid}/export.csv").text
    assert csv.splitlines()[0].startswith("#,materiality") and "accepted" in csv
    ask = client.post(f"/api/comparisons/{cid}/ask", json={"question": "Did the jurisdiction change?"}).json()
    assert ask["citations"] and "Riverton" in ask["answer"]


def test_last_owner_cannot_leave(client):
    me = signup(client, "solo@example.com")
    ws, uid = me["workspaces"][0]["id"], me["id"]
    assert client.patch(f"/api/workspaces/{ws}/members/{uid}", json={"role": "viewer"}).status_code == 400
    assert client.delete(f"/api/workspaces/{ws}/members/{uid}").status_code == 400


def test_rejects_non_pdf_and_unknown_model(client, tender_a):
    me = signup(client, "uploader@example.com")
    ws = me["workspaces"][0]["id"]
    bad = {"old_file": ("a.pdf", b"hello", "application/pdf"), "new_file": ("b.pdf", tender_a[1], "application/pdf")}
    assert client.post(f"/api/workspaces/{ws}/comparisons", files=bad).status_code == 400
    ok = {"old_file": ("a.pdf", tender_a[0], "application/pdf"), "new_file": ("b.pdf", tender_a[1], "application/pdf")}
    assert client.post(f"/api/workspaces/{ws}/comparisons", files=ok, data={"model": "evil:model"}).status_code == 400


def test_rerun_checks_model_keys_and_resets_previous_run(client, tender_a, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    ws = signup(client, "rerun@example.com")["workspaces"][0]["id"]
    files = {"old_file": ("v1.pdf", tender_a[0], "application/pdf"), "new_file": ("v2.pdf", tender_a[1], "application/pdf")}
    opus = "anthropic:claude-opus-5-5"
    r = client.post(f"/api/workspaces/{ws}/comparisons", files=files, data={"model": opus})
    assert r.status_code == 400 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    assert next(m for m in client.get("/api/models").json() if m["spec"] == opus)["available"] is False

    cid = client.post(f"/api/workspaces/{ws}/comparisons", files=files, data={"model": "heuristic"}).json()["id"]
    while process_one():
        pass
    done = client.get(f"/api/comparisons/{cid}").json()
    assert done["findings"] and done["created_at"].endswith(("Z", "+00:00"))  # timezone-aware on SQLite too
    assert client.post(f"/api/comparisons/{cid}/rerun", json={"model": opus}).status_code == 400

    r = client.post(f"/api/comparisons/{cid}/rerun", json={"model": "heuristic"})
    assert r.status_code == 200
    assert r.json()["status"] == "queued" and r.json()["stats"] is None and r.json()["completed_at"] is None
    assert client.get(f"/api/comparisons/{cid}").json()["findings"] == []
    while process_one():
        pass
    again = client.get(f"/api/comparisons/{cid}").json()
    assert again["status"] == "done" and len(again["findings"]) == len(done["findings"])
