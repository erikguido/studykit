import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import convert  # noqa: E402


class FakeConverter:
    def __init__(self, fail_on=()):
        self.fail_on = set(fail_on)
        self.calls = []

    def convert(self, path):
        name = Path(path).name
        self.calls.append(name)
        if name in self.fail_on:
            raise ValueError("boom")
        return SimpleNamespace(text_content=f"# {name}")


@pytest.fixture
def source(tmp_path):
    src = tmp_path / "docs"
    src.mkdir()
    return src


@pytest.fixture
def out_root(tmp_path):
    out = tmp_path / "root"
    out.mkdir()
    return out


def test_creates_md_folder_in_output_root(source, out_root):
    (source / "a.pdf").write_text("x")
    result, _ = convert.convert_folder(source, out_root, FakeConverter())
    assert result, _ == out_root / "docs-md"
    assert (result / "a.md").read_text() == "# a.pdf"


def test_default_roots():
    assert convert.PROJECT_ROOT == Path(convert.__file__).resolve().parent
    assert convert.INPUT_DIR == convert.PROJECT_ROOT / "input"
    assert convert.OUTPUT_ROOT == convert.PROJECT_ROOT / "output"


def test_resolve_input_prefers_existing_path_then_files_dir(tmp_path, monkeypatch):
    input_dir = tmp_path / "input"
    (input_dir / "sub").mkdir(parents=True)
    monkeypatch.setattr(convert, "INPUT_DIR", input_dir)
    assert convert.resolve_input("sub") == input_dir / "sub"
    direct = tmp_path / "direct"
    direct.mkdir()
    assert convert.resolve_input(str(direct)) == direct
    assert convert.resolve_input("missing") == Path("missing")


def test_output_root_is_created_if_missing(source, tmp_path):
    (source / "a.pdf").write_text("x")
    result, _ = convert.convert_folder(source, tmp_path / "new" / "output", FakeConverter())
    assert (result / "a.md").exists()


def test_skips_hidden_files_and_subdirectories(source, out_root):
    (source / ".hidden").write_text("x")
    (source / "sub").mkdir()
    (source / "a.txt").write_text("x")
    fake = FakeConverter()
    result, _ = convert.convert_folder(source, out_root, fake)
    assert fake.calls == ["a.txt"]
    assert [p.name for p in result.iterdir()] == ["a.md"]


def test_failed_file_is_skipped_and_others_continue(source, out_root, capsys):
    (source / "bad.pdf").write_text("x")
    (source / "good.pdf").write_text("x")
    result, failed = convert.convert_folder(source, out_root, FakeConverter(fail_on={"bad.pdf"}))
    assert failed == 1
    assert not (result / "bad.md").exists()
    assert (result / "good.md").exists()
    out = capsys.readouterr().out
    assert "Skipped (bad.pdf): boom" in out
    assert "OK: good.pdf -> good.md" in out


def test_not_a_directory_raises(tmp_path, out_root):
    f = tmp_path / "file.txt"
    f.write_text("x")
    with pytest.raises(NotADirectoryError):
        convert.convert_folder(f, out_root, FakeConverter())


def test_rerun_with_existing_output_folder(source, out_root):
    (source / "a.pdf").write_text("x")
    convert.convert_folder(source, out_root, FakeConverter())
    convert.convert_folder(source, out_root, FakeConverter())
    assert (out_root / "docs-md" / "a.md").exists()


def test_same_stem_keeps_both(source, out_root):
    (source / "a.pdf").write_text("x")
    (source / "a.docx").write_text("x")
    result, _ = convert.convert_folder(source, out_root, FakeConverter())
    assert sorted(p.name for p in result.iterdir()) == ["a.docx.md", "a.pdf.md"]


def test_main_without_args_returns_1(capsys):
    assert convert.main(["convert.py"]) == 1
    assert "Usage" in capsys.readouterr().out


def test_main_with_invalid_folder_returns_1(tmp_path, capsys):
    assert convert.main(["convert.py", str(tmp_path / "missing")]) == 1
    assert "Error" in capsys.readouterr().out


def test_main_success_calls_convert_folder(source, monkeypatch):
    calls = []
    monkeypatch.setattr(convert, "convert_folder", lambda p: (calls.append(p), 0))
    assert convert.main(["convert.py", str(source)]) == 0
    assert calls == [source]
