#!/usr/bin/env python3
import os, sys, json, subprocess
from datetime import datetime, timezone

LIST_KEY = "satnews:titles"
SEEN_KEY = "satnews:seen"
MAX_LEN = 500

def _redis_cli_cmd():
    if os.getenv("REDIS_URL"):
        return ["redis-cli", "-u", os.environ["REDIS_URL"]]
    host = os.getenv("REDIS_HOST", "redis-media")
    port = os.getenv("REDIS_PORT", "14000")
    cmd = ["redis-cli", "-h", host, "-p", port]
    if os.getenv("REDIS_PASS"):
        cmd += ["-a", os.environ["REDIS_PASS"]]
    return cmd

def main():
    raw = sys.stdin.read()
    lines = [l.strip() for l in raw.splitlines() if l.strip()]
    now_iso = datetime.now(timezone.utc).isoformat()
    saved = 0

    # Try redis-py if installed
    client = None
    try:
        import redis
        if os.getenv("REDIS_URL"):
            client = redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
        else:
            client = redis.Redis(
                host=os.getenv("REDIS_HOST", "redis"),
                port=int(os.getenv("REDIS_PORT", "6379")),
                password=os.getenv("REDIS_PASS") or None,
                decode_responses=True,
            )
    except Exception:
        client = None

    if client:
        pipe = client.pipeline()
        for t in lines:
            if client.sismember(SEEN_KEY, t):
                continue
            pipe.sadd(SEEN_KEY, t)
            pipe.lpush(LIST_KEY, json.dumps({"title": t, "ts": now_iso}))
        pipe.ltrim(LIST_KEY, 0, MAX_LEN - 1)
        pipe.execute()
        saved = len(lines)
    else:
        base = _redis_cli_cmd()
        for t in lines:
            dup = subprocess.run(base + ["SISMEMBER", SEEN_KEY, t], capture_output=True, text=True)
            if dup.stdout.strip() == "1":
                continue
            subprocess.run(base + ["SADD", SEEN_KEY, t], check=True)
            subprocess.run(base + ["LPUSH", LIST_KEY, json.dumps({"title": t, "ts": now_iso})], check=True)
            saved += 1
        subprocess.run(base + ["LTRIM", LIST_KEY, "0", str(MAX_LEN - 1)], check=True)

    print(f"saved {saved} new titles to Redis")

if __name__ == "__main__":
    main()

