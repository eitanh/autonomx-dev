#!/usr/bin/env python3
from __future__ import annotations

import configparser, re
from pathlib import Path
from typing import Dict, Optional

from flask import Flask, request, jsonify
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

HERE = Path(__file__).resolve().parent
CFG  = HERE / "config.conf"
SCOPES = ["https://www.googleapis.com/auth/firebase.messaging"]

def read_cfg(path: Path):
    cfg = configparser.ConfigParser()
    if not cfg.read(path):
        raise SystemExit(f"Config not found: {path}")
    sec = cfg["fcm"]
    project_id  = sec["project_id"].strip()
    sa_path     = (HERE / sec["service_account_json"]).resolve()
    channel_id  = sec.get("channel_id", "incidents").strip()
    topic_conf  = sec.get("topic", "").strip() or None
    tokens_raw  = sec.get("tokens", "").strip()
    tokens_conf = [t.strip() for t in re.split(r"[,\n]", tokens_raw) if t.strip()]

    host = cfg.get("sender", "host", fallback="127.0.0.1")
    port = int(cfg.get("sender", "port", fallback="5010"))

    if not sa_path.exists():
        raise SystemExit(f"Service account JSON not found: {sa_path}")

    return {
        "project_id": project_id,
        "sa_path": sa_path,
        "channel_id": channel_id,
        "topic_conf": topic_conf,
        "tokens_conf": tokens_conf,
        "host": host,
        "port": port,
    }

S = read_cfg(CFG)

# --- FCM session ---
creds = service_account.Credentials.from_service_account_file(str(S["sa_path"]), scopes=SCOPES)
SESS  = AuthorizedSession(creds)
FCM_URL = f"https://fcm.googleapis.com/v1/projects/{S['project_id']}/messages:send"

def coerce_str_map(d: Optional[Dict]) -> Dict[str, str]:
    d = d or {}
    return {k: (v if isinstance(v, str) else str(v)) for k, v in d.items()}

def base_payload(title: str, body: str, data: Dict[str, str]) -> Dict:
    return {
        "notification": {"title": title, "body": body},
        "data": data,
        "android": {
            "priority": "HIGH",
            "notification": {"channel_id": S["channel_id"], "sound": "default"},
        },
    }

def try_json(r):
    try:
        return r.json()
    except Exception:
        return {"raw": r.text}

app = Flask(__name__)

@app.route("/health", methods=["GET"])
def health():
    return {
        "ok": True,
        "project": S["project_id"],
        "channel_id": S["channel_id"],
        "tokens_in_conf": len(S["tokens_conf"]),
        "default_topic_in_conf": bool(S["topic_conf"]),
    }

@app.route("/send", methods=["POST"])
def send_http():
    """
    JSON: { title, body, data, tokens?, topic? }
    Priority: request.topic > request.tokens > config.tokens > config.topic
    """
    p = request.get_json(silent=True) or {}
    title = p.get("title", "Incident")
    body  = p.get("body",  "Update")
    data  = coerce_str_map(p.get("data"))

    # 1) topic in request
    if p.get("topic"):
        payload = {"message": {"topic": p["topic"], **base_payload(title, body, data)}}
        r = SESS.post(FCM_URL, json=payload, timeout=15)
        return jsonify({"status": r.status_code, "resp": try_json(r)}), r.status_code

    # 2) tokens in request
    tokens_req = [t for t in (p.get("tokens") or []) if t]
    if tokens_req:
        results, worst = [], 200
        for t in tokens_req:
            payload = {"message": {"token": t, **base_payload(title, body, data)}}
            r = SESS.post(FCM_URL, json=payload, timeout=15)
            results.append({"token": t[:16] + "…", "status": r.status_code, "resp": try_json(r)})
            if r.status_code != 200:
                worst = r.status_code
        return jsonify({"sent": len(results), "results": results}), worst

    # 3) tokens from config.conf
    if S["tokens_conf"]:
        results, worst = [], 200
        for t in S["tokens_conf"]:
            payload = {"message": {"token": t, **base_payload(title, body, data)}}
            r = SESS.post(FCM_URL, json=payload, timeout=15)
            results.append({"token": t[:16] + "…", "status": r.status_code, "resp": try_json(r)})
            if r.status_code != 200:
                worst = r.status_code
        return jsonify({"sent": len(results), "results": results}), worst

    # 4) topic from config.conf
    if S["topic_conf"]:
        payload = {"message": {"topic": S["topic_conf"], **base_payload(title, body, data)}}
        r = SESS.post(FCM_URL, json=payload, timeout=15)
        return jsonify({"status": r.status_code, "resp": try_json(r)}), r.status_code

    return jsonify({"error": "No tokens or topic provided, and none in config.conf"}), 400

if __name__ == "__main__":
    # print routes so we can see what's mounted
    print("[pushsender] URL map:", app.url_map)
    # Disable the reloader to avoid confusion while debugging
    app.run(host=S["host"], port=S["port"], debug=True, use_reloader=False)

