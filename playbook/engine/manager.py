# /opt/app/autonomx/playbook/engine/manager.py
import os, sys, json, glob, asyncio, re, subprocess, shutil
from datetime import timedelta, datetime, timezone
from typing import Any, Dict, Tuple, Optional

from temporalio.client import (
    Client,
    Schedule,
    ScheduleSpec,
    ScheduleActionStartWorkflow,
    ScheduleIntervalSpec,
    ScheduleState,
)

# Minimal ISO8601 duration parser: PnD, PTnH, PTnM, PTnS (e.g., PT1H30M)
_DUR_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<mins>\d+)M)?(?:(?P<secs>\d+)S)?)?$"
)

def _parse_iso8601_duration(s: str) -> timedelta:
    m = _DUR_RE.match(s)
    if not m:
        raise ValueError(f"Unsupported ISO8601 duration: {s}")
    days = int(m.group("days") or 0)
    hours = int(m.group("hours") or 0)
    mins = int(m.group("mins") or 0)
    secs = int(m.group("secs") or 0)
    return timedelta(days=days, hours=hours, minutes=mins, seconds=secs)

def _load_playbook(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def _schedule_spec_from(pb: Dict[str, Any]) -> Tuple[Optional[ScheduleSpec], bool]:
    """
    Returns (spec, enabled_flag). If no schedule block, spec=None.
    Supported types: "interval" and "cron".
    NOTE: Temporal schedules run in UTC.
    """
    sch = pb.get("spec", {}).get("schedule")
    if not sch:
        return None, False

    enabled = bool(sch.get("enabled", False))
    stype = sch.get("type", "interval")

    if stype == "interval":
        every_td = _parse_iso8601_duration(sch.get("every", "PT10M"))
        spec = ScheduleSpec(intervals=[ScheduleIntervalSpec(every=every_td)])
        return spec, enabled

    if stype == "cron":
        cron = sch.get("cron", "*/10 * * * *")
        spec = ScheduleSpec(cron_expressions=[cron])
        return spec, enabled

    raise ValueError(f"Unsupported schedule.type: {stype}")

def _pb_namespace(pb: Dict[str, Any], default_ns: str) -> str:
    # Prefer metadata.namespace, then spec.namespace, else default
    return (
        pb.get("metadata", {}).get("namespace")
        or pb.get("spec", {}).get("namespace")
        or default_ns
    )

def _tctl_cmd(address: str) -> list[str]:
    # Build base tctl command with explicit address to avoid relying on defaults
    return ["tctl", "--address", address]

def _ensure_namespace_exists(ns: str, address: str) -> None:
    """
    Ensures the Temporal namespace exists by invoking `tctl`.
    If `tctl` is not available, we warn but continue (connect will fail if ns is missing).
    """
    if not ns:
        ns = "default"

    if shutil.which("tctl") is None:
        print(f"[manager] WARNING: 'tctl' not found in PATH; cannot auto-create namespace '{ns}'.")
        return

    # Check if exists
    try:
        subprocess.run(
            _tctl_cmd(address) + ["namespace", "describe", ns],
            check=True,
            capture_output=True,
            text=True,
        )
        # Exists
        return
    except subprocess.CalledProcessError:
        # Not found -> register
        print(f"[manager] Namespace '{ns}' not found. Creating with tctl...")
        # Basic register; you can extend with retention, desc, etc.
        subprocess.run(
            _tctl_cmd(address) + ["namespace", "register", ns],
            check=True,
        )
        print(f"[manager] Namespace '{ns}' created.")

async def _ensure_schedule(client: Client, pb: Dict[str, Any], path: str) -> None:
    meta = pb.get("metadata", {})
    pb_id = meta.get("id") or os.path.splitext(os.path.basename(path))[0]
    sched_id = f"sched_{pb_id}"

    # Unique suffix in UTC
    run_suffix = int(datetime.now(timezone.utc).timestamp())

    action = ScheduleActionStartWorkflow(
        "PlaybookWorkflow",
        args=[json.dumps(pb, ensure_ascii=False), {}],
        id=f"run_{pb_id}_{run_suffix}",
        task_queue=os.environ.get("AUTONOMX_TASK_QUEUE", "autonomx-playbooks"),
    )

    spec, enabled = _schedule_spec_from(pb)

    if spec:
        handle = client.get_schedule_handle(sched_id)
        try:
            # Exists? update it
            await handle.describe()

            async def updater(sched: Schedule) -> Schedule:
                sched.action = action
                sched.spec = spec
                sched.state = ScheduleState(paused=not enabled)
                return sched

            await handle.update(updater)
            print(f"[manager] Updated schedule {sched_id} (paused={not enabled})")
        except Exception:
            # Create new
            state = ScheduleState(paused=not enabled)
            await client.create_schedule(
                sched_id,
                Schedule(action=action, spec=spec, state=state),
            )
            if enabled:
                print(f"[manager] Created schedule {sched_id}")
            else:
                print(f"[manager] Created schedule {sched_id} (paused)")
    else:
        # No schedule specified => start a one-off workflow now
        wid = f"run_{pb_id}_{run_suffix}"
        await client.start_workflow(
            "PlaybookWorkflow",
            json.dumps(pb, ensure_ascii=False),
            {},
            id=wid,
            task_queue=os.environ.get("AUTONOMX_TASK_QUEUE", "autonomx-playbooks"),
        )
        print(f"[manager] Started one-off workflow {wid}")

async def apply(paths: list[str]) -> None:
    address = os.environ.get("TEMPORAL_ADDRESS", "temporal:7233")
    default_namespace = os.environ.get("TEMPORAL_NAMESPACE", "default")

    # Glob all files first
    matched: list[str] = []
    for p in paths:
        matched.extend(glob.glob(p))
    if not matched:
        print("[manager] No playbook files matched")
        return

    # Client cache per namespace
    clients: dict[str, Client] = {}

    async def get_client(ns: str) -> Client:
        # Ensure namespace exists (shell out to tctl)
        _ensure_namespace_exists(ns, address)
        if ns not in clients:
            clients[ns] = await Client.connect(address, namespace=ns)
            print(f"[manager] Connected to Temporal ns={ns} at {address}")
        return clients[ns]

    for path in matched:
        try:
            pb = _load_playbook(path)
            if pb.get("kind") != "Playbook":
                print(f"[manager] Skip {path}: not kind=Playbook")
                continue

            ns = _pb_namespace(pb, default_namespace)
            client = await get_client(ns)
            await _ensure_schedule(client, pb, path)
        except Exception as e:
            print(f"[manager] ERROR applying {path}: {e}")

def main():
    if len(sys.argv) < 3 or sys.argv[1] != "apply":
        print("Usage: python -m autonomx.playbook.engine.manager apply /path/glob/*.json")
        sys.exit(2)
    asyncio.run(apply(sys.argv[2:]))

if __name__ == "__main__":
    main()

