"""Two arq workers on one queue is a silent job shredder.

Found live 2026-09-07. The scheduler's cron jobs land on its own worker
queue, and that queue was arq's default. The leftover M0 `worker`
container - a single `noop`, kept "to prove the container boots" - also
listened on the default queue, so the two raced for every tick. When the
noop worker won, it had no such function registered, logged
"function 'cron:heartbeat' not found", and dropped the job on the floor.

Measured over 25 minutes on the live box: 6 cron ticks swallowed against
2 actually run, self_heal_pipeline among them. That is the concrete
cause of the "roughly half the cron ticks sometimes silently do not
fire" behaviour several comments in this repo were written to work
around.

Nothing raised, nothing alerted, and the only trace was a line in the
logs of the container that was not supposed to be involved.
"""

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
ARQ_DEFAULT_QUEUE = "arq:queue"


def _worker_settings_queues() -> dict[str, str | None]:
    """Every WorkerSettings in the repo, mapped to its declared queue."""
    found: dict[str, str | None] = {}
    for path in ROOT.glob("**/main.py"):
        if "/tests/" in path.as_posix() or "/.venv/" in path.as_posix():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.ClassDef) and node.name == "WorkerSettings"):
                continue
            queue = None
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.Assign)
                    and any(getattr(t, "id", None) == "queue_name" for t in stmt.targets)
                    and isinstance(stmt.value, ast.Constant)
                ):
                    queue = stmt.value.value
            found[path.relative_to(ROOT).as_posix()] = queue
    return found


def test_the_scheduler_owns_a_queue_nobody_else_listens_on():
    """The cron ticks are the pipeline's entire clock - every stage
    trigger, self_heal, and the coherence revival hang off them."""
    queues = _worker_settings_queues()
    scheduler = queues.get("scheduler/main.py")

    assert scheduler, "scheduler/main.py's WorkerSettings must declare queue_name"
    assert scheduler != ARQ_DEFAULT_QUEUE, "the default queue is the one that got raided"

    others = [f for f, q in queues.items() if f != "scheduler/main.py" and q == scheduler]
    assert not others, f"these also consume the scheduler's queue: {others}"


def test_no_two_workers_share_a_queue():
    """The general form of the same bug: whoever grabs a job first runs
    it, and a worker without that function registered discards it."""
    queues = _worker_settings_queues()
    seen: dict[str, str] = {}
    for path, queue in queues.items():
        if queue is None:
            continue
        assert queue not in seen, f"{path} and {seen[queue]} both consume {queue!r}"
        seen[queue] = path


def test_the_noop_worker_is_gone():
    """It existed only to prove an M0 container could boot. Every real
    stage has had its own container and queue for weeks, so its whole
    remaining effect was eating the scheduler's cron jobs."""
    assert not (ROOT / "worker").exists(), "the M0 noop worker is deleted"

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "worker/Dockerfile" not in compose
