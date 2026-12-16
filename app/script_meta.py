"""Betik dosyasındaki RAPOR_* tanımlarını çalıştırmadan (ast ile) okur."""
from __future__ import annotations

import ast
import fnmatch
from pathlib import Path

KEYS = ("RAPOR_ADI", "RAPOR_DONEMI", "RAPOR_KATEGORISI", "RAPOR_ACIKLAMASI", "RAPOR_GIRDILERI")


def read_meta(path: str | Path) -> dict:
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    except Exception:  # noqa
        return {}
    meta = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in KEYS:
                try:
                    meta[name] = ast.literal_eval(node.value)
                except Exception:  # noqa
                    pass
    return meta


def inputs_of(path: str | Path) -> list[dict]:
    items = read_meta(path).get("RAPOR_GIRDILERI") or []
    return [i for i in items if isinstance(i, dict) and i.get("ad")]


def find_latest(folder: str | Path, pattern: str) -> Path | None:
    """Klasörde desene uyan en yeni dosya (Excel'in ~$ geçici dosyaları hariç)."""
    folder = Path(folder)
    if not folder.is_dir() or not pattern:
        return None
    hits = [p for p in folder.iterdir()
            if p.is_file() and not p.name.startswith("~$") and fnmatch.fnmatch(p.name.lower(), pattern.lower())]
    return max(hits, key=lambda p: p.stat().st_mtime) if hits else None
