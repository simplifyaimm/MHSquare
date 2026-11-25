"""Live demos as a believable screen recording.

One planner-model call reads the script (which holds the real code) and the shot timeline, finds the shots where the
narrator builds or runs something, and rewrites them as `ide` / `chat` template shots that form ONE continuous
session: the same editor window and files in every shot, the file growing as it is typed, commands run in the
terminal, and the result shown in the AI app. Runs automatically after planning; can be re-run per project.
"""

import json
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.db import get_sessionmaker
from app.llm import client as llm
from app.llm.errors import LLMError
from app.models import AssetKind, Project, Shot, ShotState
from app.services import routing
from app.services.generation import templates as T
from app.services.planner import extract_json
from app.services.planner.templatize import REDO_SKIP, _brief, _is_template

log = logging.getLogger(__name__)
_dispatch: dict = {}


def register_dispatch(fn) -> None:
    _dispatch["run"] = fn


SYSTEM = """You direct the LIVE DEMO of a tech explainer video so it looks like a real screen recording of the
creator coding in VS Code — not an animation. You get the creator's script (it contains the real code and config)
and the shot timeline: index, seconds, narration (as spoken), the current visual.

1. Find the demo shots: the narrator opens the editor, builds, types, installs, configures, runs or restarts
   something, or shows it working in an app. Include the demo's first line ("let's build something real") and the
   shots that explain code on screen while it is written. Concept explanations, analogies and recaps are NOT demo.
   From the demo's first shot to its last, EVERY shot is part of it — a sentence explaining a choice in the middle
   of the demo ("I'm using a simple keyword search here") stays on the editor with those lines highlighted; never
   leave a slide between two demo shots. If the video has no live demo, return {"demo": []}.
2. Every demo shot becomes `ide` (the editor + terminal) or `chat` (the AI app using the tool). The shots form ONE
   continuous session:
   - the same `project` and the same `files` list in every ide shot (files that exist in the project, e.g. the
     server file, requirements.txt, README.md, the config file once it is created).
   - the open file's `lines` are the file AS IT IS at the end of that shot, copied VERBATIM from the script (keep
     imports, indentation, quotes). From shot to shot the file grows in the order the narration writes it.
     `type_from` = the first line typed during THIS shot (1-based); lines before it were typed in earlier shots.
     A shot that talks about code already written: type_from 0 and `highlights` on the lines it talks about,
     e.g. "highlights": [{"lines": [18, 19], "on": "description"}] (1-based line numbers of `lines`; `on` = a
     word spoken in that shot). A file may have up to 80 lines; the editor scrolls to the typed/highlighted part.
   - pace: a shot can type about 25 characters per second of its length. If the narration covers more code than
     fits, type the rest in the neighbouring demo shots — never cut code mid-line.
   - whenever the narration installs, runs, starts or restarts something, that command is typed in THIS shot's
     `terminal` as {"text": "...", "kind": "cmd"} (e.g. "python server.py" when the server is run), followed by
     only the output that program really prints ("ok" for success, "dim" for log noise; a stdio server prints
     nothing and just waits). The terminal keeps the session's history: later shots repeat the earlier lines first
     and set `term_from` to the first line that is new in that shot (history appears at once, new lines are typed);
     with nothing new, term_from = number of lines + 1. No invented version numbers or timings.
   - editing a config (e.g. claude_desktop_config.json): open that file (`file`, lang json) in the same project.
   - showing the result in the app → `chat`: the question typed exactly as narrated, the tool `call` with a real
     request and a short result that matches the demo's data, and the answer.
   - `note`: optional ≤ 5-word step label when the narration names a step ("Step 1 · declare tools").
3. Text must be real: no "...", no "TODO", no placeholders that the script does not have.

Template fields:
{templates}

Reply with ONLY JSON: {"demo": [{"index": 51, "template": {"name": "ide", "params": {...}}},
{"index": 60, "template": {"name": "chat", "params": {...}}}]}"""


def system_prompt() -> str:
    rows = []
    for name in ("ide", "chat"):
        t = T.TEMPLATES[name]
        rows.append(f"- {name}: {t.use}. Fields: {', '.join(t.model.model_fields)}.\n"
                    f"  e.g. {json.dumps(t.example, ensure_ascii=False)}")  # fmt: skip
    return SYSTEM.replace("{templates}", "\n".join(rows))


def _status(db: Session, p: Project, **kv) -> None:
    meta = dict(p.plan_meta or {})
    meta["demo"] = {**(meta.get("demo") or {}), **kv}
    p.plan_meta = meta
    flag_modified(p, "plan_meta")
    db.commit()


def _timeline(shots: list[Shot]) -> str:
    rows = []
    for s in shots:
        try:
            parsed = T.parse(s.prompt)
        except T.TemplateError:
            parsed = None
        visual = parsed[0] if parsed else s.visual_type
        rows.append({"index": s.index, "seconds": round(s.duration_ms / 1000, 1), "visual": visual,
                     "narration": " ".join((s.transcript_text or "").split())})  # fmt: skip
    return json.dumps(rows, ensure_ascii=False)


def apply(db: Session, shots: list[Shot], reply: dict) -> int:
    """Rewrite the returned demo shots (validated); finished, approved or rendering shots are never touched."""
    by_index = {s.index: s for s in shots}
    changed = 0
    for item in reply.get("demo") or []:
        s = by_index.get(item.get("index"))
        tpl = item.get("template") or {}
        name = str(tpl.get("name"))
        if s is None or name not in ("ide", "chat"):
            continue
        try:
            T.validate(name, tpl.get("params") or {})
        except T.TemplateError as ex:
            log.info("demo shot %s kept: %s", s.index, ex)
            continue
        db.refresh(s)
        if s.state in REDO_SKIP:
            continue
        new = T.to_prompt(name, tpl["params"])
        if new == s.prompt:
            continue
        if not _is_template(s) and s.visual_type == "code_animation":
            s.notes = (f"{s.notes} · brief: {s.prompt}" if s.notes else f"brief: {s.prompt}")[:2000]
        elif _is_template(s):
            brief = _brief(s)
            if "brief:" not in (s.notes or "") and brief:
                s.notes = (f"{s.notes} · brief: {brief}" if s.notes else f"brief: {brief}")[:2000]
        # a text card in the middle of a demo becomes the editor too
        s.visual_type, s.prompt = "code_animation", new
        if s.state in (ShotState.review, ShotState.failed, ShotState.paused_budget):
            s.state, s.error = ShotState.planned, None  # needs a new take; earlier takes stay to compare
        changed += 1
    db.commit()
    return changed


def run(project_id: str) -> None:
    """Worker (and the end of planning): rewrite the live demo of this project as a screen recording."""
    from app.services.ingest.pipeline import latest_asset
    from app.services.storage import get_storage

    pid = uuid.UUID(project_id)
    with get_sessionmaker()() as db:
        p = db.get(Project, pid)
        if p is None:
            return
        try:
            script_asset = latest_asset(db, p.id, AssetKind.script)
            script = (
                get_storage().path(script_asset.storage_key).read_text("utf-8-sig") if script_asset else ""
            )
            shots = list(db.scalars(select(Shot).where(Shot.project_id == pid).order_by(Shot.index)))
            if not shots:
                raise ValueError("plan the shot list first")
            cfg = routing.load()
            user = f"## Script\n{script[:60000]}\n\n## Shots\n{_timeline(shots)}"
            text, res = llm.chat(cfg.planner.model, [{"role": "user", "content": user}], system=system_prompt(),
                                 fallbacks=cfg.planner.fallbacks, max_tokens=32000, temperature=0.2,
                                 timeout=1200)  # fmt: skip
            changed = apply(db, shots, extract_json(text))
            _status(db, p, status="done", shots=changed, cost_usd=round(res.cost_usd, 4), error=None)
        except (LLMError, ValueError, KeyError) as ex:
            log.warning("demo pass failed: %s", ex)
            db.rollback()
            p = db.get(Project, pid)
            _status(db, p, status="failed", error=f"{type(ex).__name__}: {ex}"[:500])


def begin(db: Session, p: Project) -> None:
    _status(db, p, status="running", error=None)
    _dispatch["run"](str(p.id))
