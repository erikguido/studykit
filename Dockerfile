# Runs the whole project: Python deps (uv), Calibre (ebook-convert), LibreOffice (soffice) and ffmpeg.
# Build: docker compose build      Run: docker compose run --rm app <script> <args>
FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim@sha256:b093dbbd7963c765325ecdf866d42915f5327e135569f9dae9c77cac63559bf2

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        calibre libreoffice-writer libreoffice-impress fonts-liberation ffmpeg \
    && rm -rf /var/lib/apt/lists/*

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH \
    UV_NO_CACHE=1 \
    HOME=/home/app

# writable home so LibreOffice/Calibre can create their profiles when run as a non-root user (see entrypoint.sh)
RUN mkdir -p /home/app && chmod 777 /home/app

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

COPY convert.py split_chapters.py extract_audio.py ./
COPY tests ./tests
COPY entrypoint.sh LICENSE ./

ENV EBOOK_CONVERT_BIN=ebook-convert \
    SOFFICE_BIN=soffice

ENTRYPOINT ["sh", "/app/entrypoint.sh"]
