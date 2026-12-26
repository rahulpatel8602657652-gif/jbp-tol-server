import os
import json
import sqlite3
from datetime import datetime
from flask import Flask, request, jsonify

app = Flask(__name__)
DB_PATH = os.environ.get("TOL_DB_PATH", "jbp_tol_cloud.db")
BRIDGE_TOKEN = os.environ.get("BRIDGE_TOKEN", "JBP_TOL_2026")

DEFAULT_MUNIMS = {
    "TOL-1": "4141",
    "TOL-2": "5252",
}

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS munim_auth (
            user_id TEXT PRIMARY KEY,
            pin TEXT NOT NULL,
            updated_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tol_slips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sync_ref TEXT UNIQUE NOT NULL,
            user_id TEXT NOT NULL,
            entry_date TEXT,
            kisaan_name TEXT,
            vapari_name TEXT,
            station TEXT,
            total_bags REAL DEFAULT 0,
            total_weight REAL DEFAULT 0,
            grid_json TEXT DEFAULT '[]',
            created_at TEXT
        )
    """)
    for uid, pin in DEFAULT_MUNIMS.items():
        cur.execute(
            "INSERT OR IGNORE INTO munim_auth (user_id, pin, updated_at) VALUES (?, ?, ?)",
            (uid, pin, datetime.utcnow().isoformat())
        )
    conn.commit()
    conn.close()

init_db()

def auth_ok(req):
    return req.headers.get("X-Bridge-Token", "") == BRIDGE_TOKEN

@app.get("/")
def home():
    return jsonify({"ok": True, "status": "OK", "app": "JBP Tol Bridge"})

@app.post("/api/sync_users")
def sync_users():
    if not auth_ok(request):
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    data = request.get_json(force=True, silent=True) or {}
    users = data.get("users") or {}
    conn = get_db()
    cur = conn.cursor()
    saved = 0
    for uid, pin in users.items():
        u = str(uid).strip().upper()
        p = str(pin).strip()
        if u and p:
            cur.execute(
                "INSERT OR REPLACE INTO munim_auth (user_id, pin, updated_at) VALUES (?, ?, ?)",
                (u, p, datetime.utcnow().isoformat())
            )
            saved += 1
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "count": saved})

@app.post("/api/login")
def login():
    data = request.get_json(force=True, silent=True) or {}
    uid = str(data.get("user_id", "")).strip().upper()
    pin = str(data.get("password", "")).strip()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT pin FROM munim_auth WHERE user_id=?", (uid,))
    row = cur.fetchone()
    conn.close()
    if row and row["pin"] == pin:
        return jsonify({"ok": True, "user_id": uid})
    return jsonify({"ok": False, "error": "Galat User ID ya PIN"}), 401

@app.post("/api/submit_weight")
def submit_weight():
    data = request.get_json(force=True, silent=True) or {}
    uid = str(data.get("user_id", "")).strip().upper()
    pin = str(data.get("password", "")).strip()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT pin FROM munim_auth WHERE user_id=?", (uid,))
    row = cur.fetchone()
    if not row or row["pin"] != pin:
        conn.close()
        return jsonify({"ok": False, "error": "Login verify nahi hua"}), 401

    ref = str(data.get("sync_ref") or f"TOL_{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}").strip()
    cur.execute("""
        INSERT OR REPLACE INTO tol_slips
        (sync_ref, user_id, entry_date, kisaan_name, vapari_name, station, total_bags, total_weight, grid_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        ref,
        uid,
        str(data.get("entry_date", "")),
        str(data.get("kisaan_name", "")).upper(),
        str(data.get("vapari_name", "")).upper(),
        str(data.get("station", "")).upper(),
        float(data.get("total_bags", 0) or 0),
        float(data.get("total_weight", 0) or 0),
        json.dumps(data.get("grid") or []),
        datetime.utcnow().isoformat()
    ))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "sync_ref": ref})

@app.get("/api/pull_weights")
def pull_weights():
    if not auth_ok(request):
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    since_id = int(request.args.get("since_id", "0") or "0")
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM tol_slips WHERE id > ? ORDER BY id ASC", (since_id,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    items = []
    for r in rows:
        try:
            grid = json.loads(r.get("grid_json") or "[]")
        except Exception:
            grid = []
        items.append({
            "id": r["id"],
            "sync_ref": r["sync_ref"],
            "user_id": r["user_id"],
            "entry_date": r["entry_date"],
            "kisaan_name": r["kisaan_name"],
            "vapari_name": r["vapari_name"],
            "station": r["station"],
            "total_bags": r["total_bags"],
            "total_weight": r["total_weight"],
            "grid": grid
        })
    return jsonify({"ok": True, "items": items})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))