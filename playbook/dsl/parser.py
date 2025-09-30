import json
from typing import Any, Dict, List, Optional

from .models import (
    Playbook, Meta, Spec, ScheduleSpec, Step, Next, Case, RetrySpec
)

def load_playbook(path: str) -> Playbook:
    """Load a playbook JSON file into dataclasses."""
    with open(path, "r") as f:
        raw = json.load(f)
    return _from_dict(raw)

# ---- helpers to construct nested parts --------------------------------------

def _case(obj: Optional[Dict[str, Any]]) -> Optional[Case]:
    if not obj:
        return None
    return Case(
        left=obj.get("left"),
        op=obj.get("op", "notEmpty"),
        right=obj.get("right"),
        goto=obj.get("goto"),
    )

def _retry(obj: Optional[Dict[str, Any]]) -> Optional[RetrySpec]:
    if not obj:
        return None
    return RetrySpec(
        max=int(obj.get("max", 3)),
        backoff=str(obj.get("backoff", "PT5S")),
    )

def _from_dict(raw: Dict[str, Any]) -> Playbook:
    # --- metadata ---
    md = raw.get("metadata") or {}
    meta = Meta(
        id=md["id"],
        name=md["name"],
        version=int(md["version"]),
    )

    # --- schedule ---
    sc_raw = (raw.get("spec", {}).get("schedule") or {})
    schedule = None
    if sc_raw:
        schedule = ScheduleSpec(
            enabled=bool(sc_raw.get("enabled", False)),
            type=sc_raw.get("type", "interval"),
            every=sc_raw.get("every"),
            timezone=sc_raw.get("timezone", "Asia/Jerusalem"),
            retryOnMiss=bool(sc_raw.get("retryOnMiss", True)),
            expression=sc_raw.get("expression"),
        )

    # --- steps ---
    steps: List[Step] = []
    for s in raw.get("spec", {}).get("steps", []):
        with_block = s.get("with", {}) or {}
        nxt = None
        if s.get("next"):
            cases = [
                Case(
                    left=c.get("left"),
                    op=c.get("op", "notEmpty"),
                    right=c.get("right"),
                    goto=c.get("goto"),
                )
                for c in s["next"].get("cases", [])
            ]
            nxt = Next(cases=cases, default=s["next"].get("default"))

        steps.append(
            Step(
                id=s["id"],
                type=s.get("type", "shell"),
                with_=with_block,
                when=_case(s.get("when")),
                retry=_retry(s.get("retry")),
                timeout=s.get("timeout"),
                next=nxt,
                on_fail=s.get("onFail") or s.get("on_fail"),
            )
        )

    spec = Spec(
        params=raw.get("spec", {}).get("params", {}) or {},
        schedule=schedule,
        entry=raw.get("spec", {}).get("entry"),
        steps=steps,
    )

    return Playbook(
        apiVersion=raw["apiVersion"],
        kind=raw["kind"],
        metadata=meta,
        spec=spec,
    )

def to_jsonable(pb: Playbook) -> Dict[str, Any]:
    """Convert dataclasses to a plain JSON-serializable dict."""
    import dataclasses, json as _json
    return _json.loads(_json.dumps(pb, default=lambda o: dataclasses.asdict(o)))

