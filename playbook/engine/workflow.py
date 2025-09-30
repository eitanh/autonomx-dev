# /opt/app/autonomx/playbook/engine/workflow.py
from temporalio import workflow
from datetime import timedelta
import json, re
from types import SimpleNamespace
from typing import Any, Dict, Union

# -------- templating: {{steps.<id>.output}} and {{last_output}} ----------
def _render(template: str, outputs: Dict[str, dict], last_output: str) -> str:
    s = template or ""
    s = s.replace("{{last_output}}", last_output)

    def repl(m):
        step_id = m.group(1)
        val = outputs.get(step_id, {}).get("output", "")
        return "" if val is None else str(val)

    return re.sub(r"\{\{\s*steps\.([a-zA-Z0-9_\-]+)\.output\s*\}\}", repl, s)

# -------- coercion: dict/list -> SimpleNamespace (and rename "with" -> "with_") ----------
def _to_obj(x: Any):
    if isinstance(x, dict):
        return SimpleNamespace(**{
            ('with_' if k == 'with' else k): _to_obj(v)
            for k, v in x.items()
        })
    if isinstance(x, list):
        return [_to_obj(v) for v in x]
    return x

def _json_to_playbook(playbook_json_or_obj: Union[str, bytes, bytearray, dict, Any]) -> Any:
    if isinstance(playbook_json_or_obj, (str, bytes, bytearray)):
        return _to_obj(json.loads(playbook_json_or_obj))
    if isinstance(playbook_json_or_obj, dict):
        return _to_obj(playbook_json_or_obj)
    # If it's already a SimpleNamespace-like structure, normalize anyway
    return _to_obj(playbook_json_or_obj)

def _get(d_or_ns: Any, key: str, default: Any = None) -> Any:
    if d_or_ns is None:
        return default
    if isinstance(d_or_ns, dict):
        return d_or_ns.get(key, default)
    return getattr(d_or_ns, key, default)

# -------- workflow ----------
@workflow.defn
class PlaybookWorkflow:
    @workflow.run
    async def run(self, playbook: Union[str, dict], ctx: dict | None = None) -> dict:
        ctx = ctx or {}

        pb = _json_to_playbook(playbook)
        spec = getattr(pb, "spec", SimpleNamespace(steps=[]))
        steps = list(getattr(spec, "steps", []))

        # entry selection
        entry = getattr(spec, "entry", None)
        start_idx = 0
        if entry:
            for i, s in enumerate(steps):
                if getattr(s, "id", None) == entry:
                    start_idx = i
                    break

        # lazy import activities (required inside workflow sandbox)
        from autonomx.playbook.engine.activities import shell

        outputs: Dict[str, dict] = {}
        last_output = ""

        for i in range(start_idx, len(steps)):
            step = steps[i]
            sid = getattr(step, "id", f"step_{i}")
            stype = getattr(step, "type", "") or ""

            if stype == "shell":
                with_obj = getattr(step, "with_", None)
                cmd_raw = _get(with_obj, "cmd", "")
                cmd = _render(cmd_raw, outputs, last_output)

                res = await workflow.execute_activity(
                    shell,
                    args=[cmd],
                    start_to_close_timeout=timedelta(seconds=180),
                )
                out = res.get("stdout", "")
                outputs[sid] = {
                    "output": out,
                    "exit_code": res.get("exit_code", 0),
                    "stderr": res.get("stderr", ""),
                }
                last_output = out
            else:
                outputs[sid] = {"error": f"unsupported step type: {stype}"}

        return outputs

