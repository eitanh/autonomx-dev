#!/usr/bin/env python3
from __future__ import annotations

import base64
import configparser
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

import requests

HERE = Path(__file__).resolve().parent
CFG  = HERE / "config.conf"

class ElasticSink:
    def __init__(self, cfg_path: Path = CFG):
        self.cfg_path = Path(cfg_path)
        self.enabled = False
        self.url = ""
        self.index = "inc"
        self.verify_ssl = True
        self.headers = {"Content-Type": "application/json"}
        self.auth = None
        self.timeout = 5
        self.auto_create_index = True
        self._load()
    def search_incidents(
        self,
        size: int = 50,
        from_: int = 0,
        since_ms: Optional[int] = None,
        severity: Optional[str] = None,
        priority: Optional[str] = None,
        pattern: Optional[str] = None,
        host: Optional[str] = None,
        order: str = "desc",
    ) -> Dict:
        """
        Query incidents from Elasticsearch.
        Returns the raw ES JSON (hits/hits/_source), caller can shape it.
        """
        if not self.enabled:
            return {"hits": {"hits": []}}

        must = []
        filt = []

        # filters
        if since_ms is not None:
            filt.append({"range": {"timeMs": {"gte": int(since_ms)}}})
        if severity:
            filt.append({"term": {"severity": severity}})
        if priority:
            filt.append({"term": {"priority": priority}})
        if pattern:
            filt.append({"term": {"pattern": pattern}})
        if host:
            filt.append({"term": {"host": host}})

        query = {"match_all": {}}
        if must or filt:
            query = {"bool": {}}
            if must:
                query["bool"]["must"] = must
            if filt:
                query["bool"]["filter"] = filt

        body = {
            "from": int(from_),
            "size": int(size),
            "sort": [{"timeMs": {"order": order}}],
            "_source": [
                "timeMs", "ts", "host", "pattern", "severity", "priority", "special",
                "raw_line", "title", "body"
            ],
            "query": query,
        }

        r = requests.post(
            f"{self.url}/{self.index}/_search",
            data=json.dumps(body),
            auth=self.auth,
            headers=self.headers,
            verify=self.verify_ssl,
            timeout=self.timeout,
        )
        try:
            return r.json()
        except Exception:
            return {"error": {"status": r.status_code, "raw": r.text}}

    def _load(self):
        cfg = configparser.ConfigParser()
        if not cfg.read(self.cfg_path):
            print(f"[elastic] Config not found: {self.cfg_path} (ES sink disabled)")
            return

        if "elasticsearch" not in cfg:
            print("[elastic] No [elasticsearch] section (ES sink disabled)")
            return

        sec = cfg["elasticsearch"]
        self.url  = sec.get("url", "").rstrip("/")
        self.index = sec.get("index", "inc").strip() or "inc"
        self.verify_ssl = sec.getboolean("verify_ssl", fallback=True)
        self.timeout = sec.getint("timeout", fallback=5)
        self.auto_create_index = sec.getboolean("auto_create_index", fallback=True)

        # auth: api_key OR username/password
        api_key = sec.get("api_key", "").strip()
        if api_key:
            self.headers["Authorization"] = f"ApiKey {api_key}"
        else:
            user = sec.get("username", "").strip()
            pwd  = sec.get("password", "").strip()
            if user:
                self.auth = (user, pwd)

        self.enabled = bool(self.url)
        if self.enabled and self.auto_create_index:
            try:
                self.ensure_index()
            except Exception as e:
                print(f"[elastic] ensure_index failed: {e}")

        print(f"[elastic] enabled={self.enabled} url={self.url} index={self.index}")

    def ensure_index(self):
        """Create index with a friendly mapping if it doesn't exist."""
        if not self.enabled: return
        r = requests.head(f"{self.url}/{self.index}", auth=self.auth, headers=self.headers,
                          verify=self.verify_ssl, timeout=self.timeout)
        if r.status_code == 200:
            return
        # try create
        mapping = {
            "mappings": {
                "properties": {
                    "ts":       {"type": "date"},                        # ISO8601
                    "timeMs":   {"type": "date", "format": "epoch_millis"},
                    "host":     {"type": "keyword"},
                    "pattern":  {"type": "keyword"},
                    "severity": {"type": "keyword"},
                    "priority": {"type": "keyword"},
                    "special":  {"type": "keyword"},
                    "groups":   {"type": "object", "enabled": True},
                    "raw_line": {"type": "text"},
                    "title":    {"type": "text"},
                    "body":     {"type": "text"},
                }
            }
        }
        r = requests.put(f"{self.url}/{self.index}", data=json.dumps(mapping),
                         auth=self.auth, headers=self.headers,
                         verify=self.verify_ssl, timeout=self.timeout)
        if r.status_code >= 300:
            raise RuntimeError(f"index create failed: {r.status_code} {r.text[:200]}")

    def index_incident(self, payload: Dict) -> Dict:
        """
        payload is what /notify receives:
          { title, body, data: { timeMs, host, pattern, severity, priority, special, line, groups } }
        """
        if not self.enabled:
            return {"ok": False, "reason": "disabled"}

        data = payload.get("data", {}) or {}
        doc = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "title": payload.get("title", ""),
            "body": payload.get("body", ""),
            "timeMs": data.get("timeMs"),
            "host": data.get("host"),
            "pattern": data.get("pattern"),
            "severity": data.get("severity"),
            "priority": data.get("priority"),
            "special": data.get("special"),
            "raw_line": data.get("line"),
            "groups": data.get("groups", {}),
        }

        r = requests.post(f"{self.url}/{self.index}/_doc",
                          data=json.dumps(doc),
                          auth=self.auth, headers=self.headers,
                          verify=self.verify_ssl, timeout=self.timeout)
        try:
            body = r.json()
        except Exception:
            body = {"raw": r.text}

        ok = r.status_code in (200, 201)
        if not ok:
            print(f"[elastic] index FAIL {r.status_code}: {str(body)[:200]}")
        else:
            print(f"[elastic] indexed id={body.get('_id')} status={r.status_code}")
        return {"ok": ok, "status": r.status_code, "resp": body}

# Singleton sink you can import in notify.py
es_sink = ElasticSink()

