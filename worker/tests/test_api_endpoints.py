"""Optional live REST API smoke tests against running Next.js server (localhost:3000).

Automatically skips if the Next.js dev server is not running so offline `pytest` always passes.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

BASE_URL = "http://localhost:3000"


def _server_is_up() -> bool:
    try:
        with urllib.request.urlopen(f"{BASE_URL}/api/stats", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _server_is_up(), reason="Next.js server not running on localhost:3000")


def test_stats_and_documents_endpoints():
    with urllib.request.urlopen(f"{BASE_URL}/api/stats", timeout=5) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert "documents" in data
        assert "invoices" in data

    with urllib.request.urlopen(f"{BASE_URL}/api/documents", timeout=5) as resp:
        assert resp.status == 200
        docs_data = json.loads(resp.read().decode("utf-8"))
        assert "documents" in docs_data


def test_records_and_cross_verify_endpoints():
    with urllib.request.urlopen(f"{BASE_URL}/api/records?page=1&pageSize=10", timeout=5) as resp:
        assert resp.status == 200
        rec_data = json.loads(resp.read().decode("utf-8"))
        assert "counts" in rec_data
        assert "pagination" in rec_data

    with urllib.request.urlopen(f"{BASE_URL}/api/cross-verify?page=1&pageSize=10", timeout=5) as resp:
        assert resp.status == 200
        cv_data = json.loads(resp.read().decode("utf-8"))
        assert "items" in cv_data
        assert "summary" in cv_data
