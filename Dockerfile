# syntax=docker/dockerfile:1
# The API (and the migrations of its database), without PyTorch or any of the training libraries.
#
#   docker build --build-arg MODELS_REPO=your-name/gethired-models -t gethired-api .
# To try it with the models you have here instead of fetching them:
#   docker build --build-arg MODELS_SOURCE=local --build-context localmodels=./models -t gethired-api .
#
# Render builds this file as it is (render.yaml). A private models repository needs a token: give it as
# a secret file named hf_token (Render) or `--secret id=hf_token,src=token.txt` (Docker), never as a
# build argument, which would stay readable in the image.
ARG MODELS_SOURCE=hub

FROM python:3.12-slim AS models-hub
RUN pip install --no-cache-dir huggingface_hub
WORKDIR /work
COPY scripts/models_hub.py .
ARG MODELS_REPO
ARG MODELS_REVISION=main
RUN --mount=type=secret,id=hf_token,required=false \
    python models_hub.py download --repo "${MODELS_REPO}" --revision "${MODELS_REVISION}" --folder /models

FROM scratch AS models-local
COPY --from=localmodels onnx /models/onnx
COPY --from=localmodels skill-index /models/skill-index
COPY --from=localmodels matching /models/matching

FROM models-${MODELS_SOURCE} AS models

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_NO_CACHE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2 \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-group train --no-install-project
COPY api ./api
COPY core ./core
COPY ml ./ml
COPY docker/start.sh ./start.sh
COPY --from=models /models ./models
# The program only reads its files: it runs as a user that owns none of them.
RUN useradd --system --uid 10001 --no-create-home app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=4)"
CMD ["sh", "start.sh"]
