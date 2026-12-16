import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import extract_audio as ea  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which(ea.FFMPEG), reason="ffmpeg not installed")


def make_video(path: Path, audio: bool = True) -> Path:
    """A one-second video, with an AAC tone unless audio=False."""
    tone = ["-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac"] if audio else []
    subprocess.run(
        [ea.FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "color=size=64x64:duration=1",
         *tone, "-c:v", "mpeg4", "-shortest", str(path)],
        check=True,
    )
    return path


@pytest.fixture
def source(tmp_path):
    src = tmp_path / "videos"
    src.mkdir()
    return src


def test_copies_aac_and_skips_on_second_run(source, tmp_path, capsys):
    make_video(source / "a video.mp4")
    out = tmp_path / "out"

    assert ea.extract_folder(source, out)["OK"] == 1
    assert "aac -> copy" in capsys.readouterr().out
    assert ea.audio_codec(out / "a video.m4a") == "aac"
    assert ea.extract_folder(source, out)["SKIP"] == 1
    assert ea.extract_folder(source, out, force=True)["OK"] == 1


def test_reencodes_to_other_format(source, tmp_path):
    make_video(source / "a.mkv")
    out = tmp_path / "out"

    assert ea.extract_folder(source, out, fmt="mp3")["OK"] == 1
    assert ea.audio_codec(out / "a.mp3") == "mp3"


def test_bad_and_silent_videos_leave_no_output(source, tmp_path):
    make_video(source / "silent.mp4", audio=False)
    (source / "broken.mp4").write_text("not a video")
    (source / "notes.txt").write_text("ignored")
    out = tmp_path / "out"

    counts = ea.extract_folder(source, out)

    assert (counts["OK"], counts["SKIP"], counts["FAIL"]) == (0, 1, 1)
    assert list(out.iterdir()) == []


def test_same_name_videos_are_extracted_once(source, tmp_path):
    make_video(source / "a.mp4")
    make_video(source / "a.mkv")

    counts = ea.extract_folder(source, tmp_path / "out")

    assert (counts["OK"], counts["SKIP"]) == (1, 1)


def test_missing_folder_returns_error(tmp_path):
    assert ea.main([str(tmp_path / "nope")]) == 1


def test_jobs_must_be_positive(tmp_path):
    with pytest.raises(SystemExit):
        ea.main([str(tmp_path), "-j", "-1"])
