"""Sécurité : le Live Desk refuse les requêtes extérieures, et aucun secret n'est suivi par git."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def client():
    os.environ["GD_LIVE_NO_THREADS"] = "1"
    from fastapi.testclient import TestClient
    import live_server
    return TestClient(live_server.app, base_url="http://localhost:8600")


def test_actions_need_the_desk_header(client):
    assert client.post("/api/kill", json={"on": True}).status_code == 403           # site extérieur : refusé
    r = client.post("/api/news/refresh", headers={"X-Live-Desk": "1", "Origin": "http://localhost:8600"})
    assert r.status_code == 200
    evil = client.post("/api/news/refresh", headers={"X-Live-Desk": "1", "Origin": "https://evil.example"})
    assert evil.status_code == 403


def test_foreign_host_is_refused(client):
    assert client.get("/api/state", headers={"Host": "attacker.example"}).status_code == 400   # DNS rebinding


def test_bad_tickers_and_security_headers(client):
    assert client.get("/api/bars/..%5C..%5Cetc").status_code in (400, 404)
    assert client.get("/api/bars/MUT;rm").status_code == 400
    r = client.get("/")
    assert r.status_code == 200 and r.headers["X-Frame-Options"] == "DENY" and "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


SECRET = re.compile(r"AIza[0-9A-Za-z_\-]{30,}|AQ\.Ab[0-9A-Za-z_\-]{20,}|sk-[A-Za-z0-9]{30,}|ghp_[A-Za-z0-9]{30,}|"
                    r"\d{8,10}:[A-Za-z0-9_\-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----")


@pytest.mark.skipif(not shutil.which("git"), reason="git indisponible")
def test_no_secret_is_tracked():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert ".env" not in files and not any(f.startswith(("reports/", ".venv/")) for f in files)
    leaks = []
    for f in files:
        p = ROOT / f
        if p.is_file() and p.stat().st_size < 2_000_000:
            text = p.read_text(encoding="utf-8", errors="ignore")
            leaks += [f"{f}: {m.group(0)[:12]}…" for m in SECRET.finditer(text)]
    assert not leaks, leaks
