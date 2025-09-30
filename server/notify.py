# /opt/app/autonomx/server/notify.py
from flask import Blueprint, request, jsonify, current_app
import requests
from elastic import es_sink   # <— import the sink

def create_notify_blueprint(sender_base_url: str) -> Blueprint:
    base = sender_base_url.rstrip("/")
    bp = Blueprint("notify_bp", __name__)

    @bp.route("/notify/ping", methods=["GET"])
    def notify_ping():
        return {"ok": True, "forward_to": f"{base}/send"}

    @bp.route("/notify", methods=["POST"])
    def notify():
        payload = request.get_json(silent=True) or {}
        current_app.logger.info("[server] /notify -> forward to %s/send", base)
        current_app.logger.debug("[server] payload: %r", payload)

        # 1) Index to Elasticsearch (best-effort)
        es_result = {"ok": False, "reason": "not attempted"}
        try:
            es_result = es_sink.index_incident(payload)
        except Exception as e:
            current_app.logger.error("[server] ES index error: %s", e)

        # 2) Forward to pushsender
        try:
            r = requests.post(f"{base}/send", json=payload, timeout=10)
            try:
                upstream = r.json()
            except Exception:
                upstream = {"raw": r.text}
            current_app.logger.info("[server] pushsender returned %s", r.status_code)
            current_app.logger.info("[server] upstream body: %r", upstream)

            # Include ES result in response for observability
            return jsonify({"ok": r.ok, "upstream": upstream, "elastic": es_result}), r.status_code
        except Exception as e:
            current_app.logger.error("[server] ERROR forwarding: %s", e)
            return jsonify({"ok": False, "error": f"pushsender unreachable: {e}", "elastic": es_result}), 502

    return bp

