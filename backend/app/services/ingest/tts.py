"""Draft narration from the script (AI voice) — for testing a script before recording it.

The result is stored as the project's narration `audio` asset and then goes through the normal
ingest pipeline (cleanup → transcription → cuts → final transcript).
"""

import logging
import re
import tempfile
import uuid
from pathlib import Path

from app.core.db import get_sessionmaker
from app.llm import client as llm
from app.models import AssetKind, Project
from app.services.ingest import media
from app.services.ingest.pipeline import latest_asset
from app.services.ingest.uploads import finalize
from app.services.storage import get_storage

log = logging.getLogger(__name__)

VOICES = ["Kore", "Puck", "Charon", "Fenrir", "Aoede", "Leda", "Orus", "Zephyr"]
MAX_CHUNK = 2500


def script_to_speech_text(md: str) -> list[str]:
    """Markdown → plain paragraphs suitable for narration."""
    md = re.sub(r"```.*?```", "", md, flags=re.S)  # code blocks aren't read aloud
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)  # images
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)  # links → text
    md = re.sub(r"`([^`]+)`", r"\1", md)
    md = re.sub(r"[*_]{1,3}([^*_]+)[*_]{1,3}", r"\1", md)
    paras = []
    for block in re.split(r"\n\s*\n", md):
        lines = [re.sub(r"^\s*(#+|[-*+]|\d+[.)]|>)\s*", "", ln).strip() for ln in block.splitlines()]
        text = " ".join(ln for ln in lines if ln)
        if not text or re.fullmatch(r"\(?\[?(b-roll|broll|visual|note)[^)\]]*[)\]]?", text, re.I):
            continue
        if lines and block.lstrip().startswith("#") and not text.endswith((".", "!", "?", ":")):
            text += "."
        paras.append(text)
    return _chunks(paras)


# ---------------------------------------------------------------- narration with an ElevenLabs voice

NARRATION_ALIAS = "narration-voice"
MAX_TEXT = 60_000  # characters a single narration may have (a ~40 min video)
_SECTION = re.compile(r"\b(script|narration|voice[- ]?over)\b", re.I)
_CUE = re.compile(
    r"^\s*(\*\*|__)?\s*(on[- ]screen|visual|b-?roll|scene|cue|note|sfx|music)\b[^:\n]{0,30}:", re.I
)


def narration_text(md: str) -> str:
    """The words to read aloud from a script file. Scripts carry more than narration (brief, packaging,
    description, on-screen cues), so: only the section headed "Script" / "Narration" / "Voice-over" when there is
    one; inside it, beat headings, the note before the first beat and "On screen:" cues are dropped. The creator
    sees (and can edit) the result before any voice is paid for."""
    md = re.sub(r"```.*?```", "", md.replace("\r\n", "\n"), flags=re.S)
    lines = md.split("\n")
    heads = [(i, len(m.group(1)), m.group(2)) for i, ln in enumerate(lines)
             if (m := re.match(r"^(#{1,6})\s+(.*)$", ln))]  # fmt: skip
    section = next(((i, lvl) for i, lvl, title in heads if lvl > 1 and _SECTION.search(title)), None)
    if section:
        start, lvl = section
        end = next((i for i, hl, _ in heads if i > start and hl <= lvl), len(lines))
        lines = lines[start + 1 : end]
        has_beats = any(re.match(r"^#{1,6}\s", ln) for ln in lines)
    else:
        has_beats = False
    paras: list[str] = []
    seen_beat = not has_beats
    for block in re.split(r"\n\s*\n", "\n".join(lines)):
        block = block.strip()
        if not block:
            continue
        if re.match(r"^#{1,6}\s", block):
            seen_beat = True
            block = "\n".join(ln for ln in block.split("\n") if not re.match(r"^#{1,6}\s", ln)).strip()
            if not block:
                continue
        if not seen_beat or _CUE.match(block) or block.startswith("|") or re.fullmatch(r"[-*_]{3,}", block):
            continue
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", block)
        text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
        text = re.sub(r"`([^`]+)`", r"\1", text)
        text = re.sub(r"(\*\*|__|\*|_)(\S(?:.*?\S)?)\1", r"\2", text)
        text = " ".join(
            re.sub(r"^\s*([-*+]|\d+[.)]|>)\s+", "", ln).strip() for ln in text.split("\n")
        ).strip()
        if text:
            paras.append(text)
    return "\n\n".join(paras)


def _chunks(paras: list[str]) -> list[str]:
    chunks: list[str] = []
    for ptext in paras:
        if chunks and len(chunks[-1]) + len(ptext) + 1 <= MAX_CHUNK:
            chunks[-1] += "\n\n" + ptext
        else:
            while len(ptext) > MAX_CHUNK:
                cut = ptext.rfind(". ", 0, MAX_CHUNK) + 1 or MAX_CHUNK
                chunks.append(ptext[:cut].strip())
                ptext = ptext[cut:].strip()
            chunks.append(ptext)
    return [c for c in chunks if c]


def _speak(engine: str, chunk: str, voice: str) -> bytes:
    if engine == "elevenlabs":
        audio, _ = llm.speech(
            NARRATION_ALIAS, chunk, voice, timeout=600, extra={"response_format": "mp3_44100_192"}
        )
        return audio
    audio, _ = llm.speech("tts", chunk, voice)
    return audio


def run_tts(project_id: str, voice: str, engine: str = "gemini", text: str | None = None) -> None:
    """engine "gemini": a draft read of the whole script. engine "elevenlabs": the real narration, read from
    `text` (the script's narration, as the creator approved it) by their ElevenLabs voice ID."""
    pid = uuid.UUID(project_id)
    with get_sessionmaker()() as db:
        p = db.get(Project, pid)
        if p is None:
            return
        try:
            if engine == "elevenlabs":
                chunks = _chunks([t.strip() for t in re.split(r"\n\s*\n", text or "") if t.strip()])
            else:
                script = latest_asset(db, pid, AssetKind.script)
                if script is None:
                    raise RuntimeError("upload the script first")
                chunks = script_to_speech_text(get_storage().path(script.storage_key).read_text("utf-8-sig"))
            if not chunks:
                raise RuntimeError("the script has no narratable text")
            root = get_storage().root / "tmp"
            root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=root) as wd:
                work = Path(wd)
                parts = []
                for i, chunk in enumerate(chunks):
                    audio = _speak(engine, chunk, voice)
                    raw = work / f"c{i}.bin"
                    raw.write_bytes(audio)
                    wav = work / f"c{i}.wav"
                    media._run(["ffmpeg", "-nostdin", "-y", "-i", str(raw), "-ar", "48000", "-ac", "1",
                                "-af", "apad=pad_dur=0.35", str(wav)])  # fmt: skip
                    parts.append(wav)
                (work / "list.txt").write_text("\n".join(f"file '{x.name}'" for x in parts))
                out = work / "draft-narration.wav"
                media._run(["ffmpeg", "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"),
                            "-c", "copy", str(out)])  # fmt: skip
                name = (
                    "narration-elevenlabs.wav"
                    if engine == "elevenlabs"
                    else f"draft-narration-{voice.lower()}.wav"
                )
                asset = finalize(db, p, AssetKind.audio, out, name)
                asset.meta = {**asset.meta, "tts_voice": voice, "tts": True, "tts_engine": engine}
            p.ingest_step, p.error = None, None
            db.commit()
        except Exception as e:  # noqa: BLE001
            log.exception("tts failed")
            db.rollback()
            p = db.get(Project, pid)
            p.ingest_step = None
            what = "Narration" if engine == "elevenlabs" else "Draft narration"
            p.error = f"{what} failed: {type(e).__name__}: {e}"[:2000]
            db.commit()
