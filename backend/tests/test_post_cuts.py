"""Mistakes cut by hand from a finished video stay cut when it is rebuilt (plan_meta.post_cuts)."""

import subprocess

from app.services.assembly import preview as PV
from app.services.ingest import media


def test_keep_ranges_turn_cuts_into_the_stretches_to_keep():
    assert PV.keep_ranges(None, 10000) == []
    assert PV.keep_ranges([[3000, 5000]], 10000) == [(0, 3000), (5000, 10000)]
    # overlapping, unsorted, past the end, and empty cuts
    assert PV.keep_ranges([[8000, 12000], [2000, 4000], [3000, 5000], [6000, 6000]], 10000) == [(0, 2000), (5000, 8000)]


def test_remove_ranges_drops_the_cut_from_video_and_audio(tmp_path):
    src, out = tmp_path / "in.mp4", tmp_path / "out.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30", "-f", "lavfi",  # noqa: S607
                    "-i", "sine=frequency=300", "-t", "6", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                    str(src)], check=True)  # fmt: skip
    PV.remove_ranges(src, PV.keep_ranges([[2000, 3500]], 6000), out, "30", "ultrafast", "96k")
    m = media.media_meta(out)
    assert abs(m["duration_ms"] - 4500) < 120 and m["has_audio"] and m["has_video"]
