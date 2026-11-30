"""Unit/API checks never touch personal data or download TeX packages."""
import pytest

from app import database, latex


@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERFORGE_DB_PATH", str(tmp_path / "api.sqlite3"))
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "api.sqlite3")
    monkeypatch.setattr(latex, "ARTIFACT_ROOT", tmp_path / "artifacts")
    monkeypatch.setattr(latex, "_compile", lambda directory: (None, "TeX disabled in unit tests."))
