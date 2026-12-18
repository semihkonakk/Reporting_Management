import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """Geçici klasörde boş bir uygulama verisi (gerçek Belgeler/AppData klasörlerine dokunmaz)."""
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    from app import utils
    from app.db import Database
    from app.paths import data_dir
    utils.clear_cache()
    d = Database(data_dir() / "rapor.db")
    yield d
    d.conn.close()
