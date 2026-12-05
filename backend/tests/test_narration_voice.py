"""Narration read from the script by an ElevenLabs voice (faceless videos without a recording)."""

import subprocess
import uuid
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.llm import client as llm
from app.llm import settings_store
from app.models import AssetKind, Project
from app.services.ingest import tts
from app.services.ingest.pipeline import latest_asset
from app.workers import tasks
from tests.test_ingest_flow import _new_project, _upload

ENGLISH = """# Faceless #9 — How X works

## Brief

Audience: beginners.

## Packaging

| Use | Title |
| --- | --- |
| Primary | How X works |

## Script

About 1,800 words. Each beat has an **On screen** cue, then the narration.

### 0:00 Hook

**On screen:** The chat box. Robin types.

Robin types a *question*. He presses **Enter**.

So where did it come from?

### 1:00 Stop 1: Deciding

On screen: two doors.

First stop: the model decides.

## Description and pinned comment

```markdown
#chatgpt #ai
```

Not narration.
"""

HINGLISH = """# Hinglish Faceless #9

## Packaging

Thumbnail: same as English.

## Hinglish script

Read only these lines. Technical words stay in English.

### Hook

Pichhle video mein humne dekha.

### Recap

Chalo, ek baar phir dekhte hain।
"""


@pytest.fixture(autouse=True)
def _clean_llmconfig():
    p = Path(get_settings().llmconfig_path)
    p.unlink(missing_ok=True)
    yield
    p.unlink(missing_ok=True)


def test_narration_is_only_the_spoken_lines_of_the_script_section():
    assert tts.narration_text(ENGLISH) == (
        "Robin types a question. He presses Enter.\n\nSo where did it come from?\n\nFirst stop: the model decides."
    )
    assert (
        tts.narration_text(HINGLISH) == "Pichhle video mein humne dekha.\n\nChalo, ek baar phir dekhte hain।"
    )
    # a plain narration file is read as it is
    assert tts.narration_text("First line.\n\nSecond line.") == "First line.\n\nSecond line."


def test_voice_ids_are_saved_in_settings(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    r = client.put("/api/settings/llm", json={"voices": {"en": "VoiceEnglish123", "hinglish": "VoiceHinglish45"}},
                   headers=h)  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["voices"] == {"en": "VoiceEnglish123", "hinglish": "VoiceHinglish45"}
    assert r.json()["restarting"] is False  # voice IDs don't restart LiteLLM
    assert client.put("/api/settings/llm", json={"voices": {"en": "bad id!"}}, headers=h).status_code == 422
    assert (
        client.put("/api/settings/llm", json={"voices": {"fr": "VoiceFrench1234"}}, headers=h).status_code
        == 422
    )
    r = client.put("/api/settings/llm", json={"voices": {"en": ""}}, headers=h)
    assert r.json()["voices"]["en"] == ""


def test_elevenlabs_narration_reads_the_approved_text(logged_in, monkeypatch):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    pid = _new_project(client, csrf, "Faceless voice")
    _upload(client, csrf, pid, "script", ENGLISH.encode(), "script.md")
    settings_store.update({"MHSQUARE_VOICE_EN": "VoiceEnglish123"})

    r = client.get(f"/api/projects/{pid}/narration/text")
    assert r.status_code == 200
    body = r.json()
    assert body["voice_id"] == "VoiceEnglish123" and body["language"] == "en"
    assert body["text"].startswith("Robin types") and body["elevenlabs_configured"] is False

    req = {"engine": "elevenlabs", "voice": "VoiceEnglish123", "text": "Hello there.\n\nSecond paragraph."}
    r = client.post(f"/api/projects/{pid}/narration/tts", json=req, headers=h)
    assert r.status_code == 422 and "ElevenLabs API key" in r.text
    settings_store.update({"ELEVENLABS_API_KEY": "sk-test-elevenlabs"})
    bad = client.post(f"/api/projects/{pid}/narration/tts", json=req | {"voice": "no!"}, headers=h)
    assert bad.status_code == 422

    calls = []

    def fake_speech(alias, text, voice, timeout=600, extra=None):  # no paid calls in tests
        calls.append((alias, text, voice))
        out = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=0.5",  # noqa: S603, S607
                              "-f", "mp3", "-"], check=True, capture_output=True).stdout  # fmt: skip
        return out, llm.CallResult(alias=alias, cost_usd=0.0)

    monkeypatch.setattr(llm, "speech", fake_speech)
    monkeypatch.setattr(tasks.ingest_tts, "delay", lambda *a: tasks.ingest_tts(*a))
    r = client.post(f"/api/projects/{pid}/narration/tts", json=req, headers=h)
    assert r.status_code == 202, r.text
    assert calls == [("narration-voice", "Hello there.\n\nSecond paragraph.", "VoiceEnglish123")]
    with get_sessionmaker()() as db:
        p = db.get(Project, uuid.UUID(pid))
        assert p.error is None and p.ingest_step is None
        a = latest_asset(db, p.id, AssetKind.audio)
        assert a.meta["tts_engine"] == "elevenlabs" and a.meta["tts_voice"] == "VoiceEnglish123"
