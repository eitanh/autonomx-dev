#!/usr/bin/env python3
import configparser
import os
import re
import socket
import time
from pathlib import Path
from typing import Dict, List, Tuple

try:
    import requests  # pip install requests
except ImportError:
    print("Please install requests:  pip install -r requirements.txt")
    raise

HERE = Path(__file__).resolve().parent
CFG_DEFAULT = HERE / "config.conf"
SCHEMA_HINT = "name = <regex> | [severity] | [priority] | [special]"

def load_config(cfg_path: Path) -> Tuple[Dict, List[Dict]]:
    cfg = configparser.ConfigParser()
    if not cfg.read(cfg_path):
        raise SystemExit(f"Config not found: {cfg_path}")

    settings: Dict = {
        "log_file": cfg.get("agent", "log_file", fallback="/var/log/auth.log"),
        "start_at_end": cfg.getboolean("agent", "start_at_end", fallback=True),
        "poll_interval": cfg.getfloat("agent", "poll_interval", fallback=0.5),

        "notify_enabled": cfg.getboolean("notify", "enabled", fallback=False),
        "notify_url": cfg.get("notify", "server_url", fallback="").strip(),
        "channel_id": cfg.get("notify", "channel_id", fallback="incidents").strip(),
    }

    patterns: List[Dict] = []
    if cfg.has_section("patterns"):
        for name, val in cfg.items("patterns"):
            parts = [p.strip() for p in val.split("|")]
            if not parts or not parts[0]:
                print(f"[agent] skip pattern '{name}': bad format. {SCHEMA_HINT}")
                continue
            try:
                rx = re.compile(parts[0])
            except re.error as e:
                print(f"[agent] bad regex for '{name}': {e}")
                continue
            patterns.append({
                "name": name,
                "regex": rx,
                "severity": parts[1] if len(parts) > 1 and parts[1] else "LOW",
                "priority": parts[2] if len(parts) > 2 and parts[2] else "P2",
                "special": parts[3] if len(parts) > 3 and parts[3] else "",
            })
    return settings, patterns

def post_notify(url: str, title: str, body: str, data: Dict):
    try:
        r = requests.post(
            url,
            json={"title": title, "body": body, "data": data},
            timeout=5
        )
        snippet = r.text[:200].replace("\n", " ")
        print(f"[agent] notify -> {r.status_code} {snippet}")
    except Exception as e:
        print(f"[agent] notify failed: {e} (to {url})")

def follow(cfg: Dict, patterns: List[Dict], cfg_path: Path):
    path = cfg["log_file"]
    poll = cfg["poll_interval"]
    start_at_end = cfg["start_at_end"]
    hostname = socket.gethostname()

    def open_log():
        f = open(path, "r", errors="replace")
        if start_at_end:
            f.seek(0, os.SEEK_END)
        ino = os.fstat(f.fileno()).st_ino
        return f, ino

    print(f"[agent] watching {path} with {len(patterns)} rule(s)…")
    f, ino = open_log()
    last_cfg_mtime = cfg_path.stat().st_mtime if cfg_path.exists() else None
    last_cfg_check = 0.0

    while True:
        line = f.readline()
        if line:
            line = line.rstrip("\n")
            ts_ms = int(time.time() * 1000)

            for p in patterns:
                m = p["regex"].search(line)
                if not m:
                    continue

                event = {
                    "timeMs": ts_ms,
                    "host": hostname,
                    "pattern": p["name"],
                    "severity": p["severity"],
                    "priority": p["priority"],
                    "special": p["special"],
                    "line": line,
                    "groups": m.groupdict(),
                }

                ts = time.strftime("%Y-%m-%d %H:%M:%S")
                print(f"[{ts}] {p['priority']} {p['severity']} {p['name']} :: {line}")

                if cfg["notify_enabled"] and cfg["notify_url"]:
                    title = f"{p['priority']} {p['name']} @ {hostname}"
                    body = line[:220]
                    print(f"[agent] POST -> {cfg['notify_url']} | {title}")
                    post_notify(cfg["notify_url"], title, body, event)
                else:
                    print("[agent] notify disabled or URL missing")

                break  # one match per line; remove to allow multi-match
            continue

        # idle wait
        time.sleep(poll)

        # rotation/truncation detection
        try:
            st = os.stat(path)
            if st.st_ino != ino or st.st_size < f.tell():
                try:
                    f.close()
                except Exception:
                    pass
                f, ino = open_log()
                print("[agent] log rotated/truncated, reopened")
        except FileNotFoundError:
            time.sleep(1)

        # hot-reload config every 5s
        now = time.time()
        if now - last_cfg_check > 5:
            last_cfg_check = now
            if last_cfg_mtime and cfg_path.exists():
                mtime = cfg_path.stat().st_mtime
                if mtime != last_cfg_mtime:
                    new_cfg, new_patterns = load_config(cfg_path)
                    cfg.update(new_cfg)
                    patterns[:] = new_patterns
                    last_cfg_mtime = mtime
                    print("[agent] config reloaded")

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Autonomx auth.log agent")
    ap.add_argument("-c", "--config", default=str(CFG_DEFAULT), help="Path to config.conf")
    args = ap.parse_args()

    settings, pats = load_config(Path(args.config))
    print(f"[agent] notify_enabled={settings['notify_enabled']} url={settings['notify_url']}")
    try:
        follow(settings, pats, Path(args.config))
    except KeyboardInterrupt:
        print("\n[agent] bye")

