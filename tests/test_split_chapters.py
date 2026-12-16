import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import split_chapters as sc  # noqa: E402


def make_text_pdf(path: Path, pages: list[list[str]]) -> Path:
    """Write a minimal PDF where each page holds the given lines of text (latin-1)."""

    def esc(s: str) -> bytes:
        raw = s.encode("cp1252")
        return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    n = len(pages)
    objs: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n))
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    font_id = 3 + 2 * n
    for i, lines in enumerate(pages):
        content = b"BT /F1 12 Tf 72 720 Td 20 TL " + b" T* ".join(
            b"(" + esc(ln) + b") Tj" for ln in lines
        ) + b" ET"
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {4 + 2 * i} 0 R >>".encode()
        )
        objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path.write_bytes(bytes(out))
    return path


def make_outline_pdf(path: Path, n_pages: int, outline: list[tuple[str, int]]) -> Path:
    w = PdfWriter()
    for _ in range(n_pages):
        w.add_blank_page(width=200, height=200)
    for title, page in outline:
        w.add_outline_item(title=title, page_number=page)
    with open(path, "wb") as fh:
        w.write(fh)
    return path


def page_counts(folder: Path) -> dict[str, int]:
    return {p.name: len(PdfReader(str(p)).pages) for p in sorted(folder.iterdir())}


@pytest.fixture
def out_root(tmp_path):
    out = tmp_path / "root"
    out.mkdir()
    return out


# --- helpers -----------------------------------------------------------------

def test_safe_name_strips_forbidden_chars_and_truncates():
    assert sc.safe_name('A/B: "C"?  d') == "A B C d"
    assert len(sc.safe_name("x" * 200)) == 80
    assert sc.safe_name("///") == "untitled"


def test_roman_numerals():
    assert [sc.roman_to_int(s) for s in ("i", "iv", "ix", "xiv")] == [1, 4, 9, 14]


# --- outline -----------------------------------------------------------------

def test_split_by_outline(tmp_path, out_root):
    src = make_outline_pdf(tmp_path / "book.pdf", 10, [("Intro", 2), ("Methods", 5), ("Results", 8)])
    out = sc.split_document(src, out_root)
    assert out == out_root / "book"
    assert page_counts(out) == {
        "0.index.pdf": 2,
        "1.Intro.pdf": 3,
        "2.Methods.pdf": 3,
        "3.Results.pdf": 2,
    }


def test_no_index_file_when_first_chapter_is_page_zero(tmp_path, out_root):
    src = make_outline_pdf(tmp_path / "book.pdf", 4, [("One", 0), ("Two", 2)])
    out = sc.split_document(src, out_root)
    assert page_counts(out) == {"1.One.pdf": 2, "2.Two.pdf": 2}


def test_numbers_are_zero_padded_for_many_chapters(tmp_path, out_root):
    src = make_outline_pdf(tmp_path / "b.pdf", 12, [(f"C{i}", i) for i in range(1, 11)])
    out = sc.split_document(src, out_root)
    names = sorted(p.name for p in out.iterdir())
    assert names[0] == "00.index.pdf"
    assert "01.C1.pdf" in names and "10.C10.pdf" in names


def test_wrapper_outline_entry_uses_children(tmp_path, out_root):
    w = PdfWriter()
    for _ in range(6):
        w.add_blank_page(width=200, height=200)
    book = w.add_outline_item(title="The Book", page_number=0)
    w.add_outline_item(title="Alpha", page_number=1, parent=book)
    w.add_outline_item(title="Beta", page_number=4, parent=book)
    src = tmp_path / "wrapped.pdf"
    with open(src, "wb") as fh:
        w.write(fh)
    out = sc.split_document(src, out_root)
    assert sorted(p.name for p in out.iterdir()) == ["0.index.pdf", "1.Alpha.pdf", "2.Beta.pdf"]


def test_chapters_inside_parts_are_used_instead_of_the_parts(tmp_path, out_root):
    w = PdfWriter()
    for _ in range(20):
        w.add_blank_page(width=200, height=200)
    w.add_outline_item(title="Foreword", page_number=0)
    part1 = w.add_outline_item(title="Part I Mathematical Foundations", page_number=2)
    for title, page in [("1 Introduction", 3), ("2 Linear Algebra", 6), ("Exercises", 9), ("3 Geometry", 11)]:
        ch = w.add_outline_item(title=title, page_number=page, parent=part1)
        w.add_outline_item(title=f"{title} section", page_number=page, parent=ch)
    part2 = w.add_outline_item(title="Part II Central Problems", page_number=14)
    w.add_outline_item(title="4 Models", page_number=15, parent=part2)
    w.add_outline_item(title="Exercises", page_number=18, parent=part2)
    w.add_outline_item(title="References", page_number=19)
    src = tmp_path / "mml.pdf"
    with open(src, "wb") as fh:
        w.write(fh)

    chapters = sc.outline_chapters(PdfReader(str(src)))
    assert chapters == [
        ("Foreword", 0),
        ("1 Introduction", 2),   # Part I title page stays with its first chapter
        ("2 Linear Algebra", 6),  # "Exercises" (page 9) is not split off
        ("3 Geometry", 11),
        ("4 Models", 14),
        ("References", 19),
    ]
    out = sc.split_document(src, out_root)
    assert page_counts(out) == {
        "1.Foreword.pdf": 2,
        "2.1 Introduction.pdf": 4,
        "3.2 Linear Algebra.pdf": 5,
        "4.3 Geometry.pdf": 3,
        "5.4 Models.pdf": 5,
        "6.References.pdf": 1,
    }


def test_is_part():
    assert sc.is_part("Part I Mathematical Foundations")
    assert sc.is_part("PARTE 2 Fundamentos")
    assert not sc.is_part("Partial Derivatives")
    assert not sc.is_part("2 Linear Algebra")


# --- index / heading fallbacks ------------------------------------------------

def test_index_fallback_validates_against_body(tmp_path):
    pdf = make_text_pdf(tmp_path / "t.pdf", [
        ["Contenido", "Capítulo 1 Introducción ........ 3", "CAPITULO 2 Métodos ........ 5",
         "Capítulo 3 Fantasma ........ 9"],
        ["Prólogo", "texto"],
        ["Capítulo 1", "Introducción", "texto"],
        ["relleno"],
        ["Capítulo 2 Métodos", "texto"],
    ])
    method, chapters, unmatched = sc.find_chapters(PdfReader(str(pdf)))
    assert method == "index"
    assert [page for _, page in chapters] == [2, 4]
    assert chapters[0][0].startswith("Capítulo 1")
    assert len(unmatched) == 1 and "Fantasma" in unmatched[0]


def test_heading_fallback_with_roman_numerals_and_english(tmp_path):
    pdf = make_text_pdf(tmp_path / "t.pdf", [
        ["Preface"],
        ["Chapter 1 Basics", "text"],
        ["more text"],
        ["CHAPTER II Advanced", "text"],
    ])
    method, chapters, _ = sc.find_chapters(PdfReader(str(pdf)))
    assert method == "headings"
    assert [page for _, page in chapters] == [1, 3]


def test_no_chapters_raises_and_writes_nothing(tmp_path, out_root):
    src = make_text_pdf(tmp_path / "plain.pdf", [["hello"], ["world"]])
    with pytest.raises(sc.NoChaptersError):
        sc.split_document(src, out_root)
    assert list(out_root.iterdir()) == []


# --- conversion ---------------------------------------------------------------

class Env:
    """Sets tool variables for one test; starts with none set."""

    def __init__(self, monkeypatch):
        self.mp = monkeypatch
        for var in ("EBOOK_CONVERT_BIN", "SOFFICE_BIN"):
            monkeypatch.delenv(var, raising=False)

    def __setitem__(self, key, value):
        self.mp.setenv(key, value)


@pytest.fixture
def env(monkeypatch):
    return Env(monkeypatch)


@pytest.fixture
def runs(monkeypatch, tmp_path):
    """Fake subprocess.run: records commands and 'converts' by writing <stem>.pdf into tmp_path."""
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        # last arg is either the target pdf (ebook-convert) or the source (soffice): same stem
        (tmp_path / (Path(cmd[-1]).stem + ".pdf")).write_bytes(b"%PDF")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(sc.subprocess, "run", fake_run)
    return calls


def test_pdf_is_used_as_is(tmp_path, env):
    pdf = make_outline_pdf(tmp_path / "a.pdf", 1, [])
    assert sc.to_pdf(pdf, tmp_path) == pdf.resolve()


def test_tool_from_env_is_used_locally(tmp_path, env, runs, monkeypatch):
    env["EBOOK_CONVERT_BIN"] = "/opt/calibre/ebook-convert"
    monkeypatch.setattr(sc.shutil, "which", lambda t: t)
    assert sc.to_pdf(tmp_path / "b.epub", tmp_path) == tmp_path / "b.pdf"
    assert runs[0][0] == "/opt/calibre/ebook-convert"


def test_soffice_from_env_for_docx(tmp_path, env, runs, monkeypatch):
    env["SOFFICE_BIN"] = "soffice"
    monkeypatch.setattr(sc.shutil, "which", lambda t: f"/usr/bin/{t}")
    sc.to_pdf(tmp_path / "d.docx", tmp_path)
    assert runs[0][0] == "/usr/bin/soffice"
    assert "--headless" in runs[0]


def test_env_tool_that_does_not_exist_is_an_error(tmp_path, env, monkeypatch):
    env["SOFFICE_BIN"] = "/nope/soffice"
    monkeypatch.setattr(sc.shutil, "which", lambda t: None)
    with pytest.raises(sc.MissingToolError, match="SOFFICE_BIN"):
        sc.to_pdf(tmp_path / "d.docx", tmp_path)


def test_missing_tool_points_to_docker_or_env(tmp_path, env):
    with pytest.raises(sc.MissingToolError, match="EBOOK_CONVERT_BIN"):
        sc.to_pdf(tmp_path / "b.epub", tmp_path)


def test_resolve_input_and_default_roots(tmp_path, monkeypatch):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "book.pdf").write_bytes(b"x")
    monkeypatch.setattr(sc, "INPUT_DIR", input_dir)
    assert sc.resolve_input("book.pdf") == input_dir / "book.pdf"
    assert sc.OUTPUT_ROOT == sc.PROJECT_ROOT / "output"


def test_output_root_is_created_if_missing(tmp_path):
    src = make_outline_pdf(tmp_path / "book.pdf", 4, [("One", 0), ("Two", 2)])
    out = sc.split_document(src, tmp_path / "new" / "output")
    assert out == tmp_path / "new" / "output" / "book"
    assert (out / "1.One.pdf").exists()


# --- CLI ------------------------------------------------------------------------

def test_main_without_args_returns_1(capsys):
    assert sc.main(["split_chapters.py"]) == 1
    assert "Usage" in capsys.readouterr().out


def test_main_with_missing_file_returns_1(tmp_path, capsys):
    assert sc.main(["split_chapters.py", str(tmp_path / "nope.pdf")]) == 1
    assert "Error" in capsys.readouterr().out


def test_rerun_replaces_previous_chapters(tmp_path, out_root):
    src = make_outline_pdf(tmp_path / "b.pdf", 6, [("Old", 0), ("Older", 3)])
    out = sc.split_document(src, out_root)
    (out / "notes.pdf").write_bytes(b"mine")
    make_outline_pdf(src, 6, [("New", 0)])
    sc.split_document(src, out_root)
    assert sorted(p.name for p in out.iterdir()) == ["1.New.pdf", "notes.pdf"]


def test_corrupt_pdf_is_reported(tmp_path, capsys):
    (tmp_path / "bad.pdf").write_text("nope")
    assert sc.main(["split_chapters.py", str(tmp_path / "bad.pdf")]) == 1
    assert "Error" in capsys.readouterr().out


def test_words_made_of_roman_letters_are_not_numbers():
    assert sc.match_entry("Part civil liability")[0] is None
    assert sc.match_entry("Part lab")[0] is None
    assert sc.match_entry("Part XIV")[0] == ("part", 14)
