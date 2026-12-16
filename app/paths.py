"""Uygulama klasörleri ve yapılandırma dosyası."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "RaporYonetimi"


def resource_dir() -> Path:
    """Paketlenmiş (.exe) ya da kaynak koddan çalışırken varlık klasörü."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def _config_file() -> Path:
    return config_dir() / "config.json"


def load_config() -> dict:
    try:
        return json.loads(_config_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    _config_file().write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def default_data_dir() -> Path:
    return Path.home() / "Documents" / APP_NAME


def data_dir() -> Path:
    cfg = load_config()
    p = Path(cfg.get("data_dir") or default_data_dir())
    for sub in ("raporlar", "ham_data", "arsiv", "disa_aktarim", "betikler"):
        (p / sub).mkdir(parents=True, exist_ok=True)
    return p


def set_data_dir(path: str) -> None:
    cfg = load_config()
    cfg["data_dir"] = path
    save_config(cfg)
