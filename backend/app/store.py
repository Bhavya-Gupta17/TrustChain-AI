"""SQLite-backed persistence for decisions, feedback and audit events."""
import json
import os
import sqlite3
from collections.abc import MutableMapping, MutableSequence
from pathlib import Path

DB_PATH = Path(os.getenv("VERITAS_DB_PATH", str(Path(__file__).resolve().parents[1] / "veritas.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

def connect():
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con

with connect() as con:
    con.execute("CREATE TABLE IF NOT EXISTS decisions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, data TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS audit_events (sequence INTEGER PRIMARY KEY, data TEXT NOT NULL)")

class PersistentDict(MutableMapping):
    def __getitem__(self, key):
        with connect() as con:
            row = con.execute("SELECT data FROM decisions WHERE id=?", (key,)).fetchone()
        if not row: raise KeyError(key)
        return json.loads(row[0])
    def __setitem__(self, key, value):
        with connect() as con:
            con.execute("INSERT INTO decisions(id,created_at,data) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET created_at=excluded.created_at,data=excluded.data", (key, value.get("created_at", ""), json.dumps(value, separators=(",", ":"))))
    def __delitem__(self, key):
        with connect() as con:
            cur = con.execute("DELETE FROM decisions WHERE id=?", (key,))
            if not cur.rowcount: raise KeyError(key)
    def __iter__(self):
        with connect() as con: rows = con.execute("SELECT id FROM decisions ORDER BY created_at DESC").fetchall()
        return iter([r[0] for r in rows])
    def __len__(self):
        with connect() as con: return con.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    def values(self):
        with connect() as con: rows = con.execute("SELECT data FROM decisions ORDER BY created_at DESC").fetchall()
        return [json.loads(r[0]) for r in rows]

class PersistentList(MutableSequence):
    def __init__(self, table): self.table = table
    def _all(self):
        with connect() as con:
            order = "id" if self.table == "feedback" else "sequence"
            rows = con.execute(f"SELECT data FROM {self.table} ORDER BY {order}").fetchall()
        return [json.loads(r[0]) for r in rows]
    def __len__(self): return len(self._all())
    def __getitem__(self, i): return self._all()[i]
    def __delitem__(self, i):
        rows = self._all(); del rows[i]; self._replace(rows)
    def __setitem__(self, i, value):
        rows = self._all(); rows[i] = value; self._replace(rows)
    def insert(self, i, value):
        rows = self._all(); rows.insert(i, value); self._replace(rows)
    def append(self, value):
        with connect() as con:
            if self.table == "feedback": con.execute("INSERT INTO feedback(data) VALUES(?)", (json.dumps(value),))
            else: con.execute("INSERT INTO audit_events(sequence,data) VALUES(?,?)", (value["sequence"], json.dumps(value)))
    def _replace(self, rows):
        with connect() as con:
            con.execute(f"DELETE FROM {self.table}")
            if self.table == "feedback": con.executemany("INSERT INTO feedback(data) VALUES(?)", [(json.dumps(x),) for x in rows])
            else: con.executemany("INSERT INTO audit_events(sequence,data) VALUES(?,?)", [(x["sequence"], json.dumps(x)) for x in rows])

decisions = PersistentDict()
feedback = PersistentList("feedback")
audit_events = PersistentList("audit_events")
from .audit import AuditLog
audit_log = AuditLog(events=audit_events)
