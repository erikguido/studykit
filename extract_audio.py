"""Extract the audio track of every video in a folder, in parallel.

If the source audio already matches the target format (e.g. AAC -> m4a) the stream
is copied without re-encoding (lossless and fast).
"""

import argparse
import os
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
INPUT_DIR = PROJECT_ROOT / "input"      # input videos
OUTPUT_ROOT = PROJECT_ROOT / "output"   # generated audio folders

FFMPEG = os.environ.get("FFMPEG_BIN", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE_BIN", "ffprobe")

VIDEO_SUFFIXES = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".m4v", ".ts"}

# format -> (source codec that can be copied as is, encoder arguments otherwise)
FORMATS = {
    "m4a": ("aac", ["-c:a", "aac", "-b:a", "192k"]),
    "mp3": ("mp3", ["-c:a", "libmp3lame", "-q:a", "2"]),
    "opus": ("opus", ["-c:a", "libopus", "-b:a", "128k"]),
    "wav": (None, ["-c:a", "pcm_s16le"]),
}


def resolve_input(arg: str) -> Path:
    """A path as given, or relative to the input/ folder."""
    path = Path(arg).expanduser()
    return path if path.exists() else (INPUT_DIR / arg if (INPUT_DIR / arg).exists() else path)


def find_videos(folder: Path) -> list[Path]:
    """Videos directly inside the folder (no subfolders, no hidden files)."""
    return sorted(
        f for f in folder.iterdir()
        if f.is_file() and f.suffix.lower() in VIDEO_SUFFIXES and not f.name.startswith(".")
    )


def audio_codec(video: Path) -> str:
    """Codec of the first audio stream, or "" if there is none."""
    result = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=codec_name", "-of", "default=nw=1:nk=1", str(video)],
        capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def extract_one(video: Path, out_dir: Path, fmt: str = "m4a", force: bool = False) -> tuple[str, str]:
    """Extract one file. Returns (status, message); status is OK, SKIP or FAIL."""
    out = out_dir / f"{video.stem}.{fmt}"
    tmp = out_dir / f"{video.stem}.part.{fmt}"  # renamed only once complete

    if not force and out.exists() and out.stat().st_size > 0:
        return "SKIP", f"{out.name} (exists)"

    try:
        source = audio_codec(video)
        if not source:
            return "SKIP", f"{video.name} (no audio stream)"

        copy_from, encode = FORMATS[fmt]
        codec = ["-c:a", "copy"] if source == copy_from else encode
        extra = ["-movflags", "+faststart"] if fmt == "m4a" else []
        subprocess.run(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(video),
             "-map", "0:a:0", "-vn", "-sn", "-dn", *codec, *extra, str(tmp)],
            check=True,
        )
        tmp.replace(out)
    except (OSError, subprocess.CalledProcessError) as e:
        return "FAIL", f"{video.name}: {e}"
    finally:
        tmp.unlink(missing_ok=True)

    return "OK", f"{out.name} ({source} -> {'copy' if codec[1] == 'copy' else 'encode'})"


def extract_folder(folder: Path, out_dir: Path | None = None, fmt: str = "m4a",
                   jobs: int | None = None, force: bool = False) -> Counter:
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise NotADirectoryError(f"{folder} is not a folder")

    out_dir = Path(out_dir) if out_dir else OUTPUT_ROOT / f"{folder.name}-audio"
    out_dir.mkdir(parents=True, exist_ok=True)

    if not jobs:
        cpus = os.cpu_count() or 1
        # stream copy is I/O-bound; too many concurrent readers just thrash the disk
        jobs = min(cpus, 4) if fmt == "m4a" else cpus

    counts = Counter()

    def report(status: str, message: str) -> None:
        counts[status] += 1
        print(f"{status:<5} {message}", flush=True)

    # videos sharing a name (a.mp4, a.mkv) would write the same output file
    videos = {}
    for video in find_videos(folder):
        if video.stem in videos:
            report("SKIP", f"{video.name} (same output name as {videos[video.stem].name})")
        else:
            videos[video.stem] = video

    pool = ThreadPoolExecutor(max_workers=jobs)
    try:
        futures = [pool.submit(extract_one, v, out_dir, fmt, force) for v in videos.values()]
        for future in as_completed(futures):
            report(*future.result())
    finally:
        pool.shutdown(cancel_futures=True)

    return counts


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", help="path, or a folder name inside input/")
    parser.add_argument("-o", "--output", type=Path, help="output folder (default: output/<folder>-audio)")
    parser.add_argument("-f", "--format", default="m4a", type=str.lower, choices=list(FORMATS))
    parser.add_argument("-j", "--jobs", type=positive_int, help="parallel jobs")
    parser.add_argument("--force", action="store_true", help="overwrite existing outputs")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    try:
        counts = extract_folder(resolve_input(args.folder), args.output, args.format,
                                args.jobs, args.force)
    except NotADirectoryError as e:
        print(f"Error: {e}")
        return 1
    except KeyboardInterrupt:
        return 130

    print(f"Done — ok: {counts['OK']}, skipped: {counts['SKIP']}, failed: {counts['FAIL']}")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
