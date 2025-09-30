import json
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleIntervalSpec,
    ScheduleSpec,
    SchedulePolicy,
    ScheduleOverlapPolicy,
)
from autonomx.playbook.dsl.models import Playbook
from autonomx.playbook.dsl.parser import to_jsonable
from autonomx.playbook.dsl.timeutil import parse_iso_duration
from autonomx.playbook.engine.workflow import PlaybookWorkflow

async def upsert_schedule_from_dsl(client: Client, pb: Playbook, task_queue: str) -> None:
    if not pb.spec.schedule or not pb.spec.schedule.enabled:
        print("[scheduler] schedule disabled or missing; skipping")
        return

    sched_id = f"sched_{pb.metadata.id}"
    every = parse_iso_duration(pb.spec.schedule.every or "PT10M")

    action = ScheduleActionStartWorkflow(
        PlaybookWorkflow.run,
        args=[json.dumps(to_jsonable(pb)), {}],   # <-- args go in a list
        task_queue=task_queue,
        id=f"run_{pb.metadata.id}",
    )

    spec = ScheduleSpec(intervals=[ScheduleIntervalSpec(every=every)])
    policy = SchedulePolicy(overlap=ScheduleOverlapPolicy.BUFFER_ONE)

    schedule = Schedule(action=action, spec=spec, policy=policy)

    # idempotent upsert
    try:
        await (await client.get_schedule_handle(sched_id)).delete()
    except Exception:
        pass

    await client.create_schedule(sched_id, schedule)
    print(f"[scheduler] upserted schedule '{sched_id}' every {every}")

