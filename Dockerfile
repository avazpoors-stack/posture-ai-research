# Local lab image.
#
# Two stages are unnecessary here: the app is a single pure-Python package with an
# optional pose runtime. The default image installs the package *without* the pose
# runtime, because mediapipe 0.10.15 pins numpy<2 and the app must be reproducible;
# build with `--build-arg WITH_POSE=1` to include it.
#
# No model weights, no photos and no database are baked in: the container starts
# with an empty store under /data, which is a volume.

FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    POSTURE_AI_LAB_DB=/data/lab.sqlite \
    POSTURE_AI_LAB_HOST=0.0.0.0 \
    PORT=8123

ARG WITH_POSE=0

WORKDIR /app

# Copy metadata first so the dependency layer caches independently of the source.
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m pip install --upgrade pip \
    && if [ "$WITH_POSE" = "1" ]; then \
         apt-get update && apt-get install -y --no-install-recommends libgl1 && rm -rf /var/lib/apt/lists/* \
         && python -m pip install ".[lab]"; \
       else \
         python -m pip install .; \
       fi

COPY tools ./tools
COPY docs ./docs
COPY configs ./configs

# A non-root user owns the data volume; the app never writes anywhere else.
RUN useradd --create-home --uid 10001 lab \
    && mkdir -p /data && chown -R lab:lab /data /app
USER lab

VOLUME ["/data"]
EXPOSE 8123

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health', timeout=4)"

CMD ["python", "-m", "posture_ai.lab.web_ui"]
