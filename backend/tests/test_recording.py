"""In-app recording: the browser streams a MediaRecorder file while recording (size unknown until it stops); the
server remuxes it so it has a duration and an index, then it is an ordinary audio / face-cam input."""

import subprocess
import uuid

from app.core.db import get_sessionmaker
from app.models import Upload
from app.services.ingest import media
from app.services.ingest.uploads import tmp_path


def _stream(*args: str) -> bytes:
    """ffmpeg writing to a pipe, as MediaRecorder does: no duration, no seek index (cues)."""
    return subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *args, "-f", "webm", "pipe:1"],  # noqa: S603, S607
                          capture_output=True, check=True).stdout  # fmt: skip


VIDEO = ("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=3", "-f", "lavfi", "-i",
         "sine=f=220:d=3:sample_rate=48000", "-c:v", "libvpx", "-deadline", "realtime", "-b:v", "300k",
         "-c:a", "libopus")  # fmt: skip
AUDIO = ("-f", "lavfi", "-i", "sine=f=220:d=3:sample_rate=48000", "-c:a", "libopus")


def _project(client, h):
    return client.post("/api/projects", json={"name": "Recorded"}, headers=h).json()["id"]


def _record(client, h, pid, kind, data, filename, piece=4096):
    r = client.post(f"/api/projects/{pid}/uploads", json={"kind": kind, "filename": filename, "size": 1,
                                                           "live": True}, headers=h)  # fmt: skip
    assert r.status_code == 201, r.text
    uid, off = r.json()["id"], 0
    while off < len(data):  # pieces arrive while recording
        r = client.put(f"/api/uploads/{uid}?offset={off}", content=data[off : off + piece], headers=h)
        assert r.status_code == 200, r.text
        off = r.json()["received"]
    return uid


def test_streamed_video_recording_becomes_the_facecam_with_a_duration(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    pid = _project(client, h)
    data = _stream(*VIDEO)
    raw = tmp_path(uuid.uuid4())
    raw.write_bytes(data)
    assert not media.media_meta(raw).get("duration_ms")  # as recorded: the length is unknown
    raw.unlink()
    uid = _record(client, h, pid, "facecam", data, "Recording 1.webm")
    a = client.post(f"/api/uploads/{uid}/complete", headers=h)
    assert a.status_code == 201, a.text
    a = a.json()
    assert a["kind"] == "facecam" and a["mime"] == "video/webm" and a["meta"]["recorded"] is True
    assert 2500 <= a["meta"]["duration_ms"] <= 3500 and a["meta"]["has_audio"] and a["meta"]["has_video"]
    with get_sessionmaker()() as db:
        assert db.get(Upload, uuid.UUID(uid)) is None  # the live upload is gone


def test_audio_only_recording_is_narration(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    pid = _project(client, h)
    uid = _record(client, h, pid, "audio", _stream(*AUDIO), "Recording 1.webm")
    a = client.post(f"/api/uploads/{uid}/complete", headers=h).json()
    assert a["kind"] == "audio" and a["mime"] == "audio/webm" and a["meta"]["duration_ms"] >= 2500
    p = client.get(f"/api/projects/{pid}").json()
    assert [x["kind"] for x in p["assets"]] == ["audio"]


def test_a_retake_is_discarded_and_an_empty_recording_is_refused(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    pid = _project(client, h)
    r = client.post(f"/api/projects/{pid}/uploads", json={"kind": "facecam", "filename": "r.webm", "size": 1,
                                                           "live": True}, headers=h).json()  # fmt: skip
    assert client.post(f"/api/uploads/{r['id']}/complete", headers=h).status_code == 409  # nothing recorded
    assert client.delete(f"/api/uploads/{r['id']}", headers=h).status_code == 204
    assert client.get(f"/api/uploads/{r['id']}").status_code == 404
    bad = client.post(f"/api/projects/{pid}/uploads", json={"kind": "script", "filename": "s.md", "size": 1,
                                                             "live": True}, headers=h)  # fmt: skip
    assert bad.status_code == 422  # only audio and video are recorded
