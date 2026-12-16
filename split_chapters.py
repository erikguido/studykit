import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError

PROJECT_ROOT = Path(__file__).resolve().parent

# Words that start a chapter heading / index entry. Compared case- and accent-insensitively.
CHAPTER_KEYWORDS = [
    "chapter", "capitulo", "cap", "chapitre", "kapitel", "capitolo",
    "unidad", "unit", "tema", "leccion", "lesson", "modulo", "module",
    "parte", "part", "seccion", "section",
]
PART_KEYWORDS = {"part", "parte"}
# Bookmark labels inside a Part that belong to the chapter before them.
SUBSECTION_TITLES = {
    "exercises", "exercise", "problems", "questions", "review questions",
    "summary", "further reading", "notes",
    "ejercicios", "problemas", "resumen", "lecturas adicionales",
}
INDEX_HEADINGS = [
    "indice", "contenido", "contenidos", "tabla de contenido", "tabla de contenidos",
    "index", "contents", "table of contents", "sommaire", "sumario", "inhalt",
]

INPUT_DIR = PROJECT_ROOT / "input"      # input documents
OUTPUT_ROOT = PROJECT_ROOT / "output"   # generated chapter folders
TOOL_VARS = {"ebook-convert": "EBOOK_CONVERT_BIN", "soffice": "SOFFICE_BIN"}

CALIBRE_EXTENSIONS = {".epub", ".mobi", ".azw", ".azw3", ".fb2"}

_keywords = "|".join(sorted(CHAPTER_KEYWORDS, key=len, reverse=True))
# only well-formed numerals, so that words such as "civil" are not read as numbers
_roman = r"(?=[ivxlc])c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})"
ENTRY_RE = re.compile(rf"^(?P<kw>{_keywords})\.?\s+(?P<num>\d+|{_roman})(?<=[\divxlc])\b(?P<rest>.*)$")
INDEX_HEADING_RE = re.compile(rf"^(?:{'|'.join(map(re.escape, INDEX_HEADINGS))})\s*$")
ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}

HEADING_LINES = 5  # a chapter heading must appear in the first lines of its page


class NoChaptersError(RuntimeError):
    pass


class MissingToolError(RuntimeError):
    pass


def norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold().strip()


def roman_to_int(s: str) -> int:
    total = 0
    for i, ch in enumerate(s):
        value = ROMAN[ch]
        nxt = ROMAN[s[i + 1]] if i + 1 < len(s) else 0
        total += -value if value < nxt else value
    return total


def entry_key(match: re.Match) -> tuple[str, int]:
    kw = "capitulo" if match["kw"] == "cap" else match["kw"]
    num = match["num"]
    return kw, int(num) if num.isdigit() else roman_to_int(num)


def match_entry(line: str):
    m = ENTRY_RE.match(norm(line))
    return (entry_key(m), m) if m else (None, None)


def clean_title(line: str) -> str:
    """Drop dot leaders and the printed page number from an index line."""
    return re.split(r"\s*[.·…]{2,}", line)[0].strip()


def safe_name(title: str, max_len: int = 80) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", title)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:max_len].strip(" .") or "untitled"


# --- 1. normalize to PDF -----------------------------------------------------

def tool_args(tool: str, source: str, outdir: str, target: str) -> list[str]:
    if tool == "ebook-convert":
        return [source, target]
    # own profile dir: works without a usable HOME and does not clash with a running LibreOffice
    return [f"-env:UserInstallation=file://{outdir}/.lo-profile",
            "--headless", "--convert-to", "pdf", "--outdir", outdir, source]


def local_tool(tool: str) -> str | None:
    """Path from the environment (EBOOK_CONVERT_BIN / SOFFICE_BIN, set via .env); None if not configured."""
    var = TOOL_VARS[tool]
    value = os.environ.get(var, "")
    if not value:
        return None
    found = shutil.which(value)
    if found is None:
        raise MissingToolError(f"{var}={value} was not found")
    return found


def to_pdf(source: Path, workdir: Path) -> Path:
    source = Path(source).resolve()
    suffix = source.suffix.lower()
    if suffix == ".pdf":
        return source

    workdir = Path(workdir)
    target = workdir / f"{source.stem}.pdf"
    tool = "ebook-convert" if suffix in CALIBRE_EXTENSIONS else "soffice"

    local = local_tool(tool)
    if not local:
        raise MissingToolError(
            f"{TOOL_VARS[tool]} is not set: run through Docker (docker compose run --rm app ...) "
            "or set it in .env"
        )
    cmd = [local, *tool_args(tool, str(source), str(workdir), str(target))]

    subprocess.run(cmd, check=True, capture_output=True)
    if not target.exists():
        raise RuntimeError(f"{tool} did not produce {target.name}")
    return target


# --- 2. find chapters --------------------------------------------------------

class _Node:
    def __init__(self, dest):
        self.dest = dest
        self.title = str(dest.title)
        self.children: list["_Node"] = []
        self.lead = None  # a Part entry whose title page should be kept with this chapter


def _build_tree(outline) -> list[_Node]:
    nodes: list[_Node] = []
    for item in outline:
        if isinstance(item, list):
            if nodes:
                nodes[-1].children.extend(_build_tree(item))
        else:
            nodes.append(_Node(item))
    return nodes


def is_part(title: str) -> bool:
    key, _ = match_entry(title)
    return bool(key) and key[0] in PART_KEYWORDS


def _chapter_nodes(nodes: list[_Node], in_part: bool = False) -> list[_Node]:
    """Pick the bookmark level that holds the chapters.

    - A single wrapper entry (e.g. the book title) is replaced by its children.
    - "Part I ..." entries are containers: their children are the chapters, and the
      Part's title page stays with its first chapter.
    - Labels such as "Exercises" inside a Part are not chapters; they stay with the
      chapter before them.
    """
    if not in_part and len(nodes) == 1 and nodes[0].children and not is_part(nodes[0].title):
        return _chapter_nodes(nodes[0].children)

    chosen: list[_Node] = []
    for node in nodes:
        if is_part(node.title) and node.children:
            kids = _chapter_nodes(node.children, in_part=True)
            if kids:
                kids[0].lead = node
                chosen.extend(kids)
                continue
        if in_part and norm(node.title) in SUBSECTION_TITLES:
            continue
        chosen.append(node)
    return chosen


def outline_chapters(reader: PdfReader) -> list[tuple[str, int]]:
    def page_of(dest):
        try:
            page = reader.get_destination_page_number(dest)
        except Exception:
            return None
        return page if page is not None and page >= 0 else None

    found = []
    for node in _chapter_nodes(_build_tree(reader.outline)):
        page = page_of(node.dest)
        if page is None:
            continue
        if node.lead is not None:
            lead_page = page_of(node.lead.dest)
            if lead_page is not None:
                page = min(page, lead_page)
        found.append((node.title, page))
    found.sort(key=lambda c: c[1])
    unique, seen = [], set()
    for title, page in found:
        if page not in seen:
            seen.add(page)
            unique.append((title, page))
    return unique


def page_lines(texts: list[str], i: int) -> list[str]:
    return [ln.strip() for ln in texts[i].splitlines() if ln.strip()]


def find_index_pages(texts: list[str]) -> list[int]:
    limit = min(30, max(3, math.ceil(len(texts) * 0.15)), len(texts))
    pages = []
    for i in range(limit):
        lines = page_lines(texts, i)
        entries = sum(1 for ln in lines if match_entry(ln)[0])
        has_heading = any(INDEX_HEADING_RE.match(norm(ln)) for ln in lines[:HEADING_LINES])
        if has_heading or entries >= 3:
            pages.append(i)
    return pages


def heading_at(texts: list[str], i: int):
    """Return (key, title) if page i starts with a chapter heading."""
    lines = page_lines(texts, i)[:HEADING_LINES]
    for idx, ln in enumerate(lines):
        key, m = match_entry(ln)
        if key:
            title = ln
            if not norm(m["rest"]).strip(" .:-–—") and idx + 1 < len(lines):
                title = f"{ln} {lines[idx + 1]}"  # title on the following line
            return key, title
    return None, None


def index_chapters(texts: list[str]):
    """Chapters from the printed index, each confirmed against a heading in the body."""
    index_pages = find_index_pages(texts)
    if not index_pages:
        return [], []

    entries, seen = [], set()
    for i in index_pages:
        for ln in page_lines(texts, i):
            key, _ = match_entry(ln)
            if key and key not in seen:
                seen.add(key)
                entries.append((key, clean_title(ln)))

    body_start = index_pages[-1] + 1
    headings = {}
    for i in range(body_start, len(texts)):
        key, _ = heading_at(texts, i)
        if key:
            headings.setdefault(key, i)

    chapters, unmatched, last = [], [], -1
    for key, title in entries:
        page = headings.get(key)
        if page is None or page <= last:
            unmatched.append(title)
            continue
        chapters.append((title, page))
        last = page
    return chapters, unmatched


def heading_chapters(texts: list[str]) -> list[tuple[str, int]]:
    chapters, seen = [], set()
    for i in range(len(texts)):
        key, title = heading_at(texts, i)
        if key and key not in seen:
            seen.add(key)
            chapters.append((clean_title(title), i))
    return chapters


def find_chapters(reader: PdfReader):
    """Return (method, chapters, unmatched_index_entries)."""
    chapters = outline_chapters(reader)
    if chapters:
        return "outline", chapters, []

    texts = [(page.extract_text() or "") for page in reader.pages]
    chapters, unmatched = index_chapters(texts)
    if chapters:
        return "index", chapters, unmatched

    chapters = heading_chapters(texts)
    if chapters:
        return "headings", chapters, []

    raise NoChaptersError("no chapters found (no bookmarks, no index match, no chapter headings)")


# --- 3. write the PDFs -------------------------------------------------------

def write_pages(reader: PdfReader, start: int, end: int, path: Path) -> None:
    writer = PdfWriter()
    for i in range(start, end):
        writer.add_page(reader.pages[i])
    with open(path, "wb") as fh:
        writer.write(fh)


def split_pdf(reader: PdfReader, chapters: list[tuple[str, int]], out_dir: Path) -> list[Path]:
    out_dir.mkdir(exist_ok=True)
    # drop the parts of a previous run, which would otherwise mix with the new ones
    for old in out_dir.glob("*.pdf"):
        if re.match(r"\d+\.", old.name):
            old.unlink()
    width = len(str(len(chapters)))
    written = []

    first_start = chapters[0][1]
    if first_start > 0:
        path = out_dir / f"{0:0{width}d}.index.pdf"
        write_pages(reader, 0, first_start, path)
        written.append(path)

    ends = [start for _, start in chapters[1:]] + [len(reader.pages)]
    for n, ((title, start), end) in enumerate(zip(chapters, ends), start=1):
        path = out_dir / f"{n:0{width}d}.{safe_name(title)}.pdf"
        write_pages(reader, start, end, path)
        written.append(path)
    return written


def resolve_input(arg: str) -> Path:
    """A path as given, or relative to the input/ folder."""
    path = Path(arg).expanduser()
    return path if path.exists() else (INPUT_DIR / arg if (INPUT_DIR / arg).exists() else path)


def split_document(source: Path, output_root: Path = OUTPUT_ROOT) -> Path:
    source = Path(source).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"{source} is not a file")

    with tempfile.TemporaryDirectory() as tmp:
        pdf = to_pdf(source, Path(tmp))
        reader = PdfReader(str(pdf))
        method, chapters, unmatched = find_chapters(reader)
        print(f"Found {len(chapters)} chapters (method: {method})")
        if unmatched:
            print(f"Warning: index entries not found in the body: {', '.join(unmatched)}")
        out_dir = Path(output_root) / source.stem
        out_dir.parent.mkdir(parents=True, exist_ok=True)
        for path in split_pdf(reader, chapters, out_dir):
            print(f"OK: {path.name}")
    return out_dir


def main(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    if len(argv) < 2:
        print("Usage: split_chapters.py <document>  (path, or a name inside input/)")
        return 1
    try:
        split_document(resolve_input(argv[1]))
    except (OSError, PyPdfError, NoChaptersError, MissingToolError, RuntimeError,
            subprocess.CalledProcessError) as e:
        print(f"Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
