# syntax=docker/dockerfile:1.7

FROM python:3.12.11-slim-bookworm@sha256:519591d6871b7bc437060736b9f7456b8731f1499a57e22e6c285135ae657bf7 AS python3-runtime

ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="The CRISPR Drawer" \
      org.opencontainers.image.revision="${VCS_REF}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    CRISPR_DRAWER_SCRATCH=/scratch \
    CRISPR_DRAWER_GENOMES=/genomes \
    CRISPR_DRAWER_RESULTS=/results \
    CHOPCHOP_HOME=/opt/chopchop

RUN groupadd --gid 10001 crispr \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin crispr \
    && mkdir -p /app /scratch /genomes /results /opt/chopchop \
    && chown -R 10001:10001 /app /scratch /genomes /results

WORKDIR /app

COPY requirements-runtime.txt ./
RUN python3 -m pip install -r requirements-runtime.txt

COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/
COPY streamlit_app/ ./streamlit_app/
COPY scripts/container-entrypoint.sh /usr/local/bin/container-entrypoint
COPY vendor/chopchop/ /opt/chopchop/

RUN python3 -m pip install --no-deps .

USER 10001:10001
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3).read()"]

ENTRYPOINT ["container-entrypoint"]
CMD ["streamlit", "run", "streamlit_app/Home.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--browser.gatherUsageStats=false"]

FROM python3-runtime AS test

USER root
COPY requirements-dev.txt ./
RUN python3 -m pip install -r requirements-dev.txt
COPY tests/ ./tests/
USER 10001:10001

CMD ["pytest", "-q"]
