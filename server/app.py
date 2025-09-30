#!/usr/bin/env python3
from __future__ import annotations
import configparser
from pathlib import Path
from flask import Flask, jsonify, request
from flask_cors import CORS
import requests

from notify import create_notify_blueprint
from elastic import es_sink  # <-- make sure server/elastic.py exists

HERE = Path(__file__).resolve().parent
CFG  = HERE / "config.conf"

# --- read ONLY [server] ---
cfg = configparser.ConfigParser()
if not cfg.read(CFG):
    raise SystemExit(f"Config not found: {CFG}")
if "server" not in cfg:
    raise SystemExit("Missing [server] section in config.conf")

HOST = cfg["server"].get("host", "0.0.0.0")
PORT = int(cfg["server"].get("port", "5008"))
SENDER_BASE = cfg["server"].get("sender_base_url", "http://127.0.0.1:5010").rstrip("/")

app = Flask(__name__)
CORS(app)

# /notify proxy lives in notify.py
app.register_blueprint(create_notify_blueprint(SENDER_BASE))

@app.get("/health")
def health():
    try:
        upstream = requests.get(f"{SENDER_BASE}/health", timeout=3).json()
    except Exception as e:
        upstream = {"ok": False, "error": str(e)}
    return {"ok": True, "pushsender": upstream, "sender_base_url": SENDER_BASE}

@app.get("/incidents")
def list_incidents():
    """
    Query params (optional):
      size, from, since_ms, severity, priority, pattern, host, order
    """
    size     = int(request.args.get("size", "50"))
    from_    = int(request.args.get("from", "0"))
    since_ms = request.args.get("since_ms")
    severity = request.args.get("severity")
    priority = request.args.get("priority")
    pattern  = request.args.get("pattern")
    host     = request.args.get("host")
    order    = request.args.get("order", "desc")
    since_ms = int(since_ms) if since_ms not in (None, "") else None

    es_json = es_sink.search_incidents(
        size=size, from_=from_, since_ms=since_ms,
        severity=severity, priority=priority,
        pattern=pattern, host=host, order=order
    )

    hits = es_json.get("hits", {}).get("hits", [])
    items = []
    for h in hits:
        _id = h.get("_id")
        s   = h.get("_source", {})
        title = s.get("title") or f"{s.get('priority','')} {s.get('pattern','')} @ {s.get('host','')}".strip()
        body  = s.get("body") or s.get("raw_line") or ""
        items.append({
            "id": _id,
            "timeMs": s.get("timeMs"),
            "host": s.get("host"),
            "pattern": s.get("pattern"),
            "severity": s.get("severity"),
            "priority": s.get("priority"),
            "special": s.get("special"),
            "title": title,
            "body": body[:300],
        })

    return jsonify({
        "size": size,
        "from": from_,
        "total": es_json.get("hits", {}).get("total"),
        "items": items
    })

if __name__ == "__main__":
    print(f"[server] forwarding to {SENDER_BASE}/send")
    print("[server] URL map:", app.url_map)  # <-- you should see /incidents here
    app.run(host=HOST, port=PORT, debug=True, use_reloader=False)

