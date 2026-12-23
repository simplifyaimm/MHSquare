"""The creator's face-cam is shown exactly as recorded (decision #186): crop and scale only, never a filter."""

import inspect
import subprocess
from types import SimpleNamespace

from PIL import Image, ImageChops

from app.services.assembly import preview


def _frame(video, out, vf="null"):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-frames:v", "1", "-vf", vf, str(out)], check=True)  # noqa: S603, S607  # fmt: skip
    return Image.open(out).convert("RGB")


def test_the_face_clip_has_the_recordings_own_colours(tmp_path, monkeypatch):
    src = tmp_path / "cam.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=0.5", "-vf",  # noqa: S603, S607
                    "gblur=20", "-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p", str(src)], check=True)  # fmt: skip
    monkeypatch.setattr(preview, "get_storage", lambda: SimpleNamespace(root=tmp_path, path=lambda k: src))
    monkeypatch.setattr(preview, "background_removed", lambda cam: None)
    clip = preview.face_picture(SimpleNamespace(id="p", fps=30), None, SimpleNamespace(id="c", storage_key="k"), 180, 180, tmp_path)  # fmt: skip
    want = _frame(src, tmp_path / "a.png", f"{preview.face_crop(180, 180)},scale=180:180:flags=lanczos")
    diff = ImageChops.difference(want, _frame(clip, tmp_path / "b.png"))
    assert max(hi for _, hi in diff.getextrema()) <= 12  # compression noise only, corners included


def test_no_colour_filter_in_the_face_cam_code():
    code = "".join(
        inspect.getsource(f) for f in (preview.face_picture, preview.face_layer, preview.FaceLayer)
    )
    for word in (",eq=", "contrast", "brightness", "vignette", "curves", "colorbalance", "gamma", "saturation", "unsharp", "grade"):
        assert word not in code, word
