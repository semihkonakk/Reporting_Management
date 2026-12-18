"""SQLite tabanlı yerel veri deposu."""
from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

PERIODS = {"gunluk": "Günlük", "haftalik": "Haftalık", "aylik": "Aylık"}
STATUSES = {
    "taslak": "Taslak",
    "incelemede": "İncelemede",
    "onay_bekliyor": "Onay Bekliyor",
    "tamamlandi": "Tamamlandı",
}

DEFAULT_TASKS = [
    "Sabah veri güncellemesi",
    "Günlük rapor şablonlarını kontrol et",
    "Ham datayı doğrula ve içe aktar",
    "Dünkü arşivi yedekle",
    "Onaya sunulacak raporları hazırla",
    "Gün sonu veri birleştirme",
]

DEFAULT_CATEGORIES = ["Finans", "Satış", "Operasyon", "Üretim", "Lojistik", "İnsan Kaynakları", "Genel"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category TEXT DEFAULT 'Genel',
    period TEXT DEFAULT 'gunluk',
    author TEXT DEFAULT '',
    report_date TEXT,
    created_at TEXT,
    updated_at TEXT,
    file_path TEXT,
    file_type TEXT,
    size_bytes INTEGER DEFAULT 0,
    status TEXT DEFAULT 'taslak',
    archived INTEGER DEFAULT 0,
    archived_at TEXT,
    dataset_id INTEGER,
    script_id INTEGER,
    notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    file_path TEXT,
    original_path TEXT,
    sheet TEXT,
    rows INTEGER DEFAULT 0,
    cols INTEGER DEFAULT 0,
    size_bytes INTEGER DEFAULT 0,
    imported_at TEXT
);
CREATE TABLE IF NOT EXISTS scripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    description TEXT DEFAULT '',
    period TEXT DEFAULT 'gunluk',
    category TEXT DEFAULT 'Genel',
    needs_input INTEGER DEFAULT 1,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    sort INTEGER DEFAULT 0,
    active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS task_done (
    task_id INTEGER,
    day TEXT,
    PRIMARY KEY (task_id, day)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    pattern TEXT DEFAULT '',
    header_row INTEGER DEFAULT 1,
    description TEXT DEFAULT '',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS source_memory (
    name_key TEXT PRIMARY KEY,
    source_id INTEGER
);
CREATE TABLE IF NOT EXISTS report_inputs (
    script_id INTEGER,
    input TEXT,
    source_id INTEGER,
    PRIMARY KEY (script_id, input)
);
CREATE TABLE IF NOT EXISTS refdata (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    sheet TEXT,
    header_row INTEGER DEFAULT 1,
    description TEXT DEFAULT '',
    mtime REAL DEFAULT 0,
    rows INTEGER DEFAULT 0,
    cols INTEGER DEFAULT 0,
    sheets TEXT DEFAULT '',
    checked_at TEXT,
    created_at TEXT
);
"""


def now_iso() -> str:
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self._seed()

    def _migrate(self):
        cols = {r["name"] for r in self.q("PRAGMA table_info(datasets)")}
        for col, typ in (("source_key", "TEXT"), ("header_row", "INTEGER DEFAULT 1"), ("file_mtime", "REAL"),
                         ("source_id", "INTEGER")):
            if col not in cols:
                self.conn.execute(f"ALTER TABLE datasets ADD COLUMN {col} {typ}")
        self.conn.commit()

    # ------------------------------------------------------------------ yardımcılar
    def q(self, sql: str, params=()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params=()):
        return self.conn.execute(sql, params).fetchone()

    def run(self, sql: str, params=()) -> int:
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur.lastrowid

    def _seed(self):
        if self.one("SELECT COUNT(*) c FROM tasks")["c"] == 0:
            for i, t in enumerate(DEFAULT_TASKS):
                self.conn.execute("INSERT INTO tasks(title, sort) VALUES (?, ?)", (t, i))
        defaults = {
            "user_name": "Semih KONAK",
            "user_title": "Rapor Sorumlusu",
            "categories": ",".join(DEFAULT_CATEGORIES),
            "note": "",
            "python_path": "",
        }
        for k, v in defaults.items():
            self.conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
        self.conn.execute("UPDATE settings SET value='Semih KONAK' WHERE key='user_name' AND value IN ('Kullanıcı', '')")
        self.conn.commit()

    # ------------------------------------------------------------------ ayarlar
    def get(self, key: str, default: str = "") -> str:
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return r["value"] if r and r["value"] is not None else default

    def set(self, key: str, value: str) -> None:
        self.run("INSERT INTO settings(key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def categories(self) -> list[str]:
        return [c.strip() for c in self.get("categories").split(",") if c.strip()]

    # ------------------------------------------------------------------ raporlar
    def add_report(self, **kw) -> int:
        kw.setdefault("created_at", now_iso())
        kw.setdefault("updated_at", kw["created_at"])
        kw.setdefault("report_date", dt.date.today().isoformat())
        cols = ",".join(kw)
        marks = ",".join("?" for _ in kw)
        return self.run(f"INSERT INTO reports({cols}) VALUES ({marks})", tuple(kw.values()))

    def update_report(self, rid: int, **kw) -> None:
        kw["updated_at"] = now_iso()
        sets = ",".join(f"{k}=?" for k in kw)
        self.run(f"UPDATE reports SET {sets} WHERE id=?", (*kw.values(), rid))

    def delete_report(self, rid: int) -> None:
        self.run("DELETE FROM reports WHERE id=?", (rid,))

    def report(self, rid: int):
        return self.one("SELECT * FROM reports WHERE id=?", (rid,))

    def reports(self, period=None, archived=0, date_from=None, date_to=None,
                status=None, category=None, search=None, limit=None):
        sql = "SELECT * FROM reports WHERE 1=1"
        p: list = []
        if archived is not None:
            sql += " AND archived=?"; p.append(archived)
        if period:
            sql += " AND period=?"; p.append(period)
        if date_from:
            sql += " AND report_date>=?"; p.append(date_from)
        if date_to:
            sql += " AND report_date<=?"; p.append(date_to)
        if status:
            sql += " AND status=?"; p.append(status)
        if category:
            sql += " AND category=?"; p.append(category)
        if search:
            sql += " AND (name LIKE ? OR category LIKE ? OR author LIKE ?)"
            s = f"%{search}%"; p += [s, s, s]
        sql += " ORDER BY created_at DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return self.q(sql, p)

    # ------------------------------------------------------------------ ham data
    def add_dataset(self, **kw) -> int:
        kw.setdefault("imported_at", now_iso())
        cols = ",".join(kw)
        marks = ",".join("?" for _ in kw)
        return self.run(f"INSERT INTO datasets({cols}) VALUES ({marks})", tuple(kw.values()))

    def datasets(self, search=None):
        if search:
            return self.q("SELECT * FROM datasets WHERE name LIKE ? ORDER BY imported_at DESC", (f"%{search}%",))
        return self.q("SELECT * FROM datasets ORDER BY imported_at DESC")

    def dataset(self, did: int):
        return self.one("SELECT * FROM datasets WHERE id=?", (did,))

    def delete_dataset(self, did: int) -> None:
        self.run("DELETE FROM datasets WHERE id=?", (did,))

    # ------------------------------------------------------------------ ham data kaynakları
    def sources(self):
        return self.q("SELECT * FROM sources ORDER BY name")

    def source(self, sid):
        return self.one("SELECT * FROM sources WHERE id=?", (sid,)) if sid else None

    def add_source(self, **kw) -> int:
        kw.setdefault("created_at", now_iso())
        cols = ",".join(kw)
        marks = ",".join("?" for _ in kw)
        return self.run(f"INSERT INTO sources({cols}) VALUES ({marks})", tuple(kw.values()))

    def update_source(self, sid: int, **kw) -> None:
        sets = ",".join(f"{k}=?" for k in kw)
        self.run(f"UPDATE sources SET {sets} WHERE id=?", (*kw.values(), sid))

    def delete_source(self, sid: int) -> None:
        self.run("UPDATE datasets SET source_id=NULL WHERE source_id=?", (sid,))
        self.run("DELETE FROM source_memory WHERE source_id=?", (sid,))
        self.run("DELETE FROM report_inputs WHERE source_id=?", (sid,))
        self.run("DELETE FROM sources WHERE id=?", (sid,))

    def remember(self, name_key: str, sid: int | None) -> None:
        if not name_key:
            return
        if sid:
            self.run("INSERT INTO source_memory(name_key, source_id) VALUES (?, ?) "
                     "ON CONFLICT(name_key) DO UPDATE SET source_id=excluded.source_id", (name_key, sid))
        else:
            self.run("DELETE FROM source_memory WHERE name_key=?", (name_key,))

    def memory_source(self, name_key: str):
        r = self.one("SELECT source_id FROM source_memory WHERE name_key=?", (name_key,))
        return r["source_id"] if r else None

    def input_source(self, script_id: int, name: str):
        r = self.one("SELECT source_id FROM report_inputs WHERE script_id=? AND input=?", (script_id, name))
        return r["source_id"] if r else None

    def set_input_source(self, script_id: int, name: str, sid: int) -> None:
        self.run("INSERT INTO report_inputs(script_id, input, source_id) VALUES (?, ?, ?) "
                 "ON CONFLICT(script_id, input) DO UPDATE SET source_id=excluded.source_id", (script_id, name, sid))

    # ------------------------------------------------------------------ sabit veriler
    def refdatas(self, search=None):
        if search:
            s = f"%{search}%"
            return self.q("SELECT * FROM refdata WHERE name LIKE ? OR key LIKE ? ORDER BY name", (s, s))
        return self.q("SELECT * FROM refdata ORDER BY name")

    def refdata(self, rid: int):
        return self.one("SELECT * FROM refdata WHERE id=?", (rid,))

    def refdata_by_key(self, key: str):
        return self.one("SELECT * FROM refdata WHERE key=?", (key,))

    def add_refdata(self, **kw) -> int:
        kw.setdefault("created_at", now_iso())
        cols = ",".join(kw)
        marks = ",".join("?" for _ in kw)
        return self.run(f"INSERT INTO refdata({cols}) VALUES ({marks})", tuple(kw.values()))

    def update_refdata(self, rid: int, **kw) -> None:
        sets = ",".join(f"{k}=?" for k in kw)
        self.run(f"UPDATE refdata SET {sets} WHERE id=?", (*kw.values(), rid))

    def delete_refdata(self, rid: int) -> None:
        self.run("DELETE FROM refdata WHERE id=?", (rid,))

    # ------------------------------------------------------------------ betikler
    def scripts(self):
        return self.q("SELECT * FROM scripts ORDER BY name")

    def script(self, sid: int):
        return self.one("SELECT * FROM scripts WHERE id=?", (sid,))

    def add_script(self, **kw) -> int:
        kw.setdefault("created_at", now_iso())
        cols = ",".join(kw)
        marks = ",".join("?" for _ in kw)
        return self.run(f"INSERT INTO scripts({cols}) VALUES ({marks})", tuple(kw.values()))

    def update_script(self, sid: int, **kw) -> None:
        sets = ",".join(f"{k}=?" for k in kw)
        self.run(f"UPDATE scripts SET {sets} WHERE id=?", (*kw.values(), sid))

    def delete_script(self, sid: int) -> None:
        self.run("DELETE FROM scripts WHERE id=?", (sid,))

    # ------------------------------------------------------------------ check-list
    def tasks_for(self, day: str):
        return self.q(
            "SELECT t.id, t.title, (d.task_id IS NOT NULL) AS done FROM tasks t "
            "LEFT JOIN task_done d ON d.task_id=t.id AND d.day=? "
            "WHERE t.active=1 ORDER BY t.sort, t.id", (day,))

    def set_task_done(self, tid: int, day: str, done: bool) -> None:
        if done:
            self.run("INSERT OR IGNORE INTO task_done(task_id, day) VALUES (?, ?)", (tid, day))
        else:
            self.run("DELETE FROM task_done WHERE task_id=? AND day=?", (tid, day))

    def add_task(self, title: str) -> None:
        mx = self.one("SELECT COALESCE(MAX(sort), 0) m FROM tasks")["m"]
        self.run("INSERT INTO tasks(title, sort) VALUES (?, ?)", (title, mx + 1))

    def remove_task(self, tid: int) -> None:
        self.run("UPDATE tasks SET active=0 WHERE id=?", (tid,))

    def rename_task(self, tid: int, title: str) -> None:
        self.run("UPDATE tasks SET title=? WHERE id=?", (title, tid))
