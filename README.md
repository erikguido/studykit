# studykit

Small tools to prepare study material from documents and videos. Everything runs in Docker, so you don't need Python, a virtual environment, Calibre, LibreOffice or ffmpeg on your machine.

- **`convert.py`**: converts every file in a folder (PDF, PPTX, DOCX, ...) to Markdown with [MarkItDown](https://github.com/microsoft/markitdown).
- **`split_chapters.py`**: splits one document (PDF, EPUB, DOCX, ...) into one PDF per chapter.
- **`extract_audio.py`**: extracts the audio of every video in a folder with [ffmpeg](https://ffmpeg.org).

## Requirements

Only Docker with Compose. You also need:

- An internet connection for the first build.
- Free disk space: the image takes about 3 GB, plus your documents, videos and results.

| System | What to install |
| --- | --- |
| Linux | [Docker Engine](https://docs.docker.com/engine/install/) and the [Compose plugin](https://docs.docker.com/compose/install/linux/). Start the service (`sudo systemctl enable --now docker`) and, to run it without `sudo`, add yourself to the `docker` group (`sudo usermod -aG docker $USER`), then log out and back in. Members of that group effectively have root access to the machine. |
| Windows | [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) with the WSL 2 backend. Keep it running while you use the tools. |
| macOS | [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/). Keep it running while you use the tools. |

The tools have been tested on Linux only. Windows and macOS are expected to work with the same commands.

Check that Docker is ready:

```bash
docker compose version
docker info
```

## Setup

1. Clone the project (`git clone https://github.com/erikguido/studykit.git`). On Windows, keeping it inside WSL (for example `~/studykit`) makes large files much faster than keeping it on `C:\`.
2. Open a terminal (PowerShell works on Windows) **in the project folder**. All commands below are run from there.
3. Build the image. The first time takes a while:

   ```bash
   docker compose build
   ```

4. Check that everything works:

   ```bash
   docker compose run --rm app -m pytest -q -p no:cacheprovider
   ```

The container has no network access, so your files stay on your computer. Audio is therefore not transcribed by `convert.py`.

## Daily use

1. Put your files in `input/`.
2. Run one of the tools below. Give the name of the folder or file **relative to `input/`**, and use quotes if it has spaces (`"my lectures"`).
3. Collect the results from `output/`.

| Folder | Purpose |
| --- | --- |
| `input/` | Your documents and videos. Ignored by git. |
| `output/` | Results. Ignored by git. |

The container can only see these two folders, so files anywhere else on your computer must be copied into `input/` first. Do not delete `output/` itself: on Linux its owner decides who owns the generated files.

## Convert a folder to Markdown

```bash
docker compose run --rm app convert.py <folder_inside_input>
```

Creates `output/<folder>-md/` with one `.md` file per input file. Hidden files are ignored, and files that fail are skipped without stopping the run. Files that share a name keep their extension (`a.pdf.md`, `a.docx.md`).

```bash
docker compose run --rm app convert.py sprint1
# input/sprint1/1.pdf -> output/sprint1-md/1.md
```

## Split a document into chapters

```bash
docker compose run --rm app split_chapters.py <document_inside_input>
```

Creates `output/<document_name>/` with:

```
00.index.pdf          # pages before the first chapter (skipped if chapter 1 starts on page 1)
01.<chapter_name>.pdf
02.<chapter_name>.pdf
...
```

Files are numbered by position (zero-padded so they sort correctly), so the number can differ from the chapter number printed in the book (e.g. a Foreword shifts everything by one).

Accepts PDF, EPUB/MOBI/AZW3/FB2 (Calibre), and DOCX/ODT/RTF/PPTX and similar (LibreOffice).

Chapters are detected in this order:

1. PDF bookmarks. If they are grouped in Parts (`Part I ...`), the chapters inside each Part are used, and labels like `Exercises` or `Summary` stay with the chapter before them.
2. The printed index, keeping only entries found as a heading in the body.
3. Headings alone (`Chapter 1`, `Capítulo 1`, `Unidad 1`, `Part II`, ...).

Running it again replaces the numbered PDFs of the previous run.

If none work, it exits with an error and writes nothing.

## Extract audio from videos

```bash
docker compose run --rm app extract_audio.py <folder_inside_input> [-f m4a|mp3|opus|wav] [-j JOBS] [--force]
```

Creates `output/<folder>-audio/` with one audio file per video. Videos that are already done are skipped, so you can run it again after adding more.

```bash
docker compose run --rm app extract_audio.py lectures
# input/lectures/week1.mp4 -> output/lectures-audio/week1.m4a
docker compose run --rm app extract_audio.py lectures -f mp3
```

| Format | Notes |
| --- | --- |
| `m4a` (default) | Takes seconds and keeps the original quality when the video's audio is AAC. |
| `mp3` | Re-encodes; maximum compatibility. |
| `opus` | Re-encodes; small files, good for speech. |
| `wav` | Uncompressed; large files, for audio editing. |

Accepts `.mp4`, `.mkv`, `.mov`, `.avi`, `.webm`, `.flv`, `.m4v` and `.ts`. Only files directly inside the folder are read.

## Configuration

Not needed: the defaults work. `.env.example` lists the optional settings (the paths of Calibre's `ebook-convert` and LibreOffice's `soffice`, both already installed in the image). To change them, copy it to `.env`, which Docker Compose reads automatically:

```bash
cp .env.example .env
```

## Updating

The scripts are copied into the image, so **rebuild after updating or editing the code**; otherwise the old version keeps running:

```bash
docker compose build
```

## Uninstalling

To free the disk space used by the tool: `docker image rm studykit` (your files in `input/` and `output/` stay).

## License

studykit is released under the [MIT License](LICENSE).

It depends on software that keeps its own license, including [MarkItDown](https://github.com/microsoft/markitdown) (MIT), [pypdf](https://github.com/py-pdf/pypdf) (BSD-3-Clause), [Calibre](https://calibre-ebook.com) (GPL-3.0), [LibreOffice](https://www.libreoffice.org) (MPL-2.0) and [FFmpeg](https://ffmpeg.org) (built with GPL components). The repository contains none of them: they are downloaded when you build the image. If you redistribute a built image, you must comply with their licenses.
