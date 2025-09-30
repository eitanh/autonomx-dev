import os, sys, asyncio
from temporalio.client import Client
from temporalio.worker import Worker
from autonomx.playbook.engine.workflow import PlaybookWorkflow
from autonomx.playbook.engine.activities import shell

async def _run_worker(task_queue: str, address: str, namespace: str):
    client = await Client.connect(address, namespace=namespace)
    print(f"[worker] Starting worker on queue={task_queue}, ns={namespace}, server={address}")
    async with Worker(
        client,
        task_queue=task_queue,
        workflows=[PlaybookWorkflow],
        activities=[shell],
    ):
        # Run until killed
        await asyncio.Event().wait()

def main():
    # Usage: python -m autonomx.playbook.engine.cli worker <task_queue>
    if len(sys.argv) < 3 or sys.argv[1] != "worker":
        print("Usage: python -m autonomx.playbook.engine.cli worker <task_queue>")
        sys.exit(2)
    task_queue = sys.argv[2]
    address = os.getenv("TEMPORAL_ADDRESS", "temporal:7233")
    namespace = os.getenv("TEMPORAL_NAMESPACE", "default")
    asyncio.run(_run_worker(task_queue, address, namespace))

if __name__ == "__main__":
    main()

