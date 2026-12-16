import sys
from collections import Counter
from pathlib import Path

from markitdown import MarkItDown

PROJECT_ROOT = Path(__file__).resolve().parent
INPUT_DIR = PROJECT_ROOT / "input"      # input documents
OUTPUT_ROOT = PROJECT_ROOT / "output"   # generated markdown folders


def resolve_input(arg: str) -> Path:
    """A path as given, or relative to the input/ folder."""
    path = Path(arg).expanduser()
    return path if path.exists() else (INPUT_DIR / arg if (INPUT_DIR / arg).exists() else path)


def convert_folder(path_start: Path, output_root: Path = OUTPUT_ROOT, converter=None) -> tuple[Path, int]:
    """Convert every file in the folder. Returns (output folder, number of failed files)."""
    path_start = Path(path_start).expanduser().resolve()
    if not path_start.is_dir():
        raise NotADirectoryError(f"{path_start} is not a folder")

    path_end = output_root / f"{path_start.name}-md"
    path_end.mkdir(parents=True, exist_ok=True)

    converter = converter or MarkItDown()

    files = sorted(f for f in path_start.iterdir() if f.is_file() and not f.name.startswith("."))
    stems = Counter(f.stem for f in files)
    failed = 0

    for file in files:
        try:
            result = converter.convert(str(file))
            # a.pdf and a.docx would both be a.md: keep the extension for those
            name = file.stem if stems[file.stem] == 1 else file.name
            output = path_end / f"{name}.md"
            output.write_text(result.text_content, encoding="utf-8")
            print(f"OK: {file.name} -> {output.name}")
        except Exception as e:
            failed += 1
            print(f"Skipped ({file.name}): {e}")

    return path_end, failed


def main(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    if len(argv) < 2:
        print("Usage: convert.py <folder>  (path, or a folder name inside input/)")
        return 1
    try:
        _, failed = convert_folder(resolve_input(argv[1]))
    except NotADirectoryError as e:
        print(f"Error: {e}")
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
