"""Episode stage gates: each stage must be approved before the next one unlocks."""

from datetime import UTC, datetime

from app.kidsniche.models import STAGES, KidsEpisode

# stage status: locked → ready (can run) → running → review (output waiting for me) → approved; failed/paused
OPEN = {"ready", "running", "review", "failed", "paused"}


class GateError(ValueError):
    pass


def initial_stages() -> dict:
    return {s: {"status": "ready" if i == 0 else "locked"} for i, s in enumerate(STAGES)}


def status(ep: KidsEpisode, stage: str) -> str:
    return (ep.stages or {}).get(stage, {}).get("status", "locked")


def _set(ep: KidsEpisode, stage: str, **fields) -> None:
    st = {k: dict(v) for k, v in (ep.stages or initial_stages()).items()}
    st.setdefault(stage, {}).update(fields)
    ep.stages = st  # reassign: JSON column change tracking


def check_can_run(ep: KidsEpisode, stage: str) -> None:
    if stage not in STAGES:
        raise GateError(f"unknown stage {stage}")
    if status(ep, stage) == "locked":
        prev = STAGES[STAGES.index(stage) - 1]
        raise GateError(f"approve “{prev}” first")
    if status(ep, stage) == "running":
        raise GateError(f"“{stage}” is already running")


def mark(ep: KidsEpisode, stage: str, new_status: str, **extra) -> None:
    _set(ep, stage, status=new_status, **extra)


def approve(ep: KidsEpisode, stage: str) -> None:
    """Approve a stage that has output to review; unlocks the next one."""
    if status(ep, stage) != "review":
        raise GateError(f"“{stage}” has nothing to approve (status: {status(ep, stage)})")
    _set(ep, stage, status="approved", approved_at=datetime.now(UTC).isoformat())
    i = STAGES.index(stage)
    if i + 1 < len(STAGES):
        nxt = STAGES[i + 1]
        if status(ep, nxt) == "locked":
            _set(ep, nxt, status="ready")
        ep.stage = nxt
    else:
        ep.stage = stage


def reopen(ep: KidsEpisode, stage: str) -> None:
    """Re-open an approved stage for edits: every later stage goes back to locked (its output stays, marked stale)."""
    if status(ep, stage) != "approved":
        raise GateError(f"“{stage}” is not approved")
    _set(ep, stage, status="review")
    for later in STAGES[STAGES.index(stage) + 1 :]:
        if status(ep, later) != "locked":
            _set(ep, later, status="locked", stale=True)
    ep.stage = stage
