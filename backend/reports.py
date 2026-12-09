"""Field reports: fires seen on the ground by forest staff (docs/WEBSITE.md, 4.2).

Stored in one SQLite file. Every write also goes to the audit log (done by the caller).
"""
from __future__ import annotations

import os
import sqlite3
import time

SIZES = ["spot (< 1 ha)", "small (1-10 ha)", "large (> 10 ha)", "unknown"]
VERDICTS = ["confirmed", "not a fire"]
REVIEW_STATUSES = ["checked", "rejected"]

_COLUMNS = ["id", "created_at", "reporter", "role", "fire_time", "lat", "lon", "district", "size_class",
            "detection_ref", "detection_verdict", "note", "photo_file", "status", "reviewed_by",
            "reviewed_at", "review_note"]


def _connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS field_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at REAL NOT NULL,
            reporter TEXT NOT NULL,
            role TEXT NOT NULL,
            fire_time TEXT NOT NULL,          -- local time (IST), ISO format
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            district TEXT NOT NULL,
            size_class TEXT NOT NULL,
            detection_ref TEXT,               -- the satellite detection this report is about, if any
            detection_verdict TEXT,           -- confirmed / not a fire
            note TEXT NOT NULL DEFAULT '',
            photo_file TEXT,                  -- random file name in the uploads folder
            status TEXT NOT NULL DEFAULT 'new',
            reviewed_by TEXT,
            reviewed_at REAL,
            review_note TEXT
        )""")
    return conn


def add(db_path: str, **r) -> int:
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO field_reports (created_at, reporter, role, fire_time, lat, lon, district, size_class, "
            "detection_ref, detection_verdict, note, photo_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (time.time(), r["reporter"], r["role"], r["fire_time"], r["lat"], r["lon"], r["district"],
             r["size_class"], r.get("detection_ref"), r.get("detection_verdict"), r.get("note", ""), r.get("photo_file")))
        return int(cur.lastrowid)


def get(db_path: str, report_id: int) -> dict | None:
    with _connect(db_path) as conn:
        row = conn.execute(f"SELECT {', '.join(_COLUMNS)} FROM field_reports WHERE id = ?", (report_id,)).fetchone()
    return dict(zip(_COLUMNS, row)) if row else None


def list_reports(db_path: str, district: str | None = None, since: float | None = None, limit: int = 500) -> list[dict]:
    q, args = f"SELECT {', '.join(_COLUMNS)} FROM field_reports WHERE 1=1", []
    if district:
        q += " AND district = ?"
        args.append(district)
    if since is not None:
        q += " AND created_at >= ?"
        args.append(since)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    with _connect(db_path) as conn:
        return [dict(zip(_COLUMNS, row)) for row in conn.execute(q, args).fetchall()]


def review(db_path: str, report_id: int, status: str, reviewer: str, note: str) -> bool:
    if status not in REVIEW_STATUSES:
        raise ValueError(f"status must be one of {REVIEW_STATUSES}")
    with _connect(db_path) as conn:
        cur = conn.execute("UPDATE field_reports SET status = ?, reviewed_by = ?, reviewed_at = ?, review_note = ? "
                           "WHERE id = ?", (status, reviewer, time.time(), note, report_id))
        return cur.rowcount == 1
