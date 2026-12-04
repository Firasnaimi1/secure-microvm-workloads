import sys
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR))


@pytest.fixture
def make_app(tmp_path, monkeypatch):
    def _make(enable_vuln="0"):
        monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setenv("ENABLE_VULN", enable_vuln)
        from app import create_app
        return create_app()
    return _make


@pytest.fixture
def client(make_app):
    return make_app().test_client()
