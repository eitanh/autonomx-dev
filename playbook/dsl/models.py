from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

@dataclass
class Meta:
    id: str
    name: str
    version: int

@dataclass
class RetrySpec:
    max: int = 3                 # max attempts
    backoff: str = "PT5S"        # ISO-8601 duration, e.g., PT5S

@dataclass
class ScheduleSpec:
    enabled: bool = False
    type: str = "interval"       # "interval" | "cron" | "once"
    every: Optional[str] = None  # ISO-8601 like "PT10M"
    timezone: Optional[str] = "Asia/Jerusalem"
    retryOnMiss: bool = True
    expression: Optional[str] = None  # cron string if type=="cron"

@dataclass
class Case:
    left: Optional[str] = None
    op: str = "notEmpty"         # equals|contains|regex|empty|notEmpty
    right: Optional[str] = None
    goto: Optional[str] = None   # used in branching cases

@dataclass
class Next:
    cases: List[Case] = field(default_factory=list)
    default: Optional[str] = None

@dataclass
class Step:
    id: str = ""
    type: str = "shell"          # e.g., "shell", "http_get", ...
    with_: Dict[str, Any] = field(default_factory=dict)   # JSON key: "with"
    when: Optional[Case] = None  # optional precondition
    retry: Optional[RetrySpec] = None
    timeout: Optional[str] = None  # ISO-8601 like "PT30S"
    next: Optional[Next] = None
    on_fail: Optional[str] = None  # goto on failure

@dataclass
class Spec:
    params: Dict[str, Any] = field(default_factory=dict)
    schedule: Optional[ScheduleSpec] = None
    entry: Optional[str] = None
    steps: List[Step] = field(default_factory=list)

@dataclass
class Playbook:
    apiVersion: str
    kind: str
    metadata: Meta
    spec: Spec

def to_dict(obj: Any) -> Dict[str, Any]:
    return asdict(obj)

