import re
from typing import Dict, Any, Optional

def render(template: Optional[str], outs: Dict[str, Dict[str, Any]], last_output: str) -> str:
    """Render {{last_output}} and {{steps.<id>.output}} placeholders."""
    if template is None:
        return ""
    s = template.replace("{{last_output}}", last_output or "")
    pat = re.compile(r"\{\{steps\.([a-zA-Z0-9_\-]+)\.output\}\}")
    while True:
        m = pat.search(s)
        if not m:
            break
        sid = m.group(1)
        rep = ""
        if sid in outs:
            rep = str(outs[sid].get("output", "") or "")
        s = s[:m.start()] + rep + s[m.end():]
    return s

def eval_case(left: str, op: str, right: Optional[str]) -> bool:
    """Evaluate simple boolean ops for branching."""
    if op == "equals":   return (left or "") == (right or "")
    if op == "contains": return (right or "") in (left or "")
    if op == "regex":
        try:
            return re.search(right or "", left or "") is not None
        except re.error:
            return False
    if op == "empty":    return (left or "") == ""
    if op == "notEmpty": return (left or "") != ""
    raise ValueError(f"Unknown op: {op}")
