# syntax=docker/dockerfile:1.7

FROM scratch AS bowtie-files
ARG BOWTIE_SOURCE=https://raw.githubusercontent.com/JokingHero/chopchop/a5638846852368ceb524241261fcfcf774942edf/bowtie
ADD --checksum=sha256:6650cb4cfeec16f9fd545b67d724962a95143a2809ca062c373d57b53ba4c700 \
    ${BOWTIE_SOURCE}/bowtie /bowtie/bowtie
ADD --checksum=sha256:a3001918fb9199e445dabf53d902ae177b610ea231fc1377a1fb40b198bd553d \
    ${BOWTIE_SOURCE}/bowtie-align-l /bowtie/bowtie-align-l
ADD --checksum=sha256:bee11cb21cd9445dda6716aebd145054ee696672f05d0f780d8f2772e5f6712b \
    ${BOWTIE_SOURCE}/bowtie-align-s /bowtie/bowtie-align-s
ADD --checksum=sha256:e90043a4a36353307805192c3ad9a56ac87484ea7a3a0aeeaad1fbb93fc245e7 \
    ${BOWTIE_SOURCE}/bowtie-build /bowtie/bowtie-build
ADD --checksum=sha256:52a0f39cfe5ffa1572ae2db7a4e089370c87af28dd3f2d3787a8db1eaf39445e \
    ${BOWTIE_SOURCE}/bowtie-build-l /bowtie/bowtie-build-l
ADD --checksum=sha256:a659d6e6fab1a661ad12766905ec9976d192ff87517267b4cd6da55570ef9b22 \
    ${BOWTIE_SOURCE}/bowtie-build-s /bowtie/bowtie-build-s

FROM scratch AS deepcpf1-files
ARG DEEPCPF1_SOURCE=https://raw.githubusercontent.com/MyungjaeSong/Paired-Library/dca76241182e29212d9b180f1c08f069da144d54/DeepCpf1/weights
ADD --checksum=sha256:120d8e1cf92c9d00703c1f87cb8b1ad1e17dce7535cab674c0fa45e38d1ffbe3 \
    ${DEEPCPF1_SOURCE}/Seq_deepCpf1_weights.h5 /models/Seq_deepCpf1_weights.h5

FROM python:2.7.18-slim-buster@sha256:6c1ffdff499e29ea663e6e67c9b6b9a3b401d554d2c9f061f9a45344e3992363 AS chopchop-runtime

ENV KERAS_BACKEND=theano \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    THEANO_FLAGS=blas.ldflags=,cxx=

COPY requirements-chopchop-binary.txt requirements-chopchop-theano.txt /
RUN python -m pip install --require-hashes --only-binary=:all: --no-deps \
        -r /requirements-chopchop-binary.txt \
    && python -m pip install --require-hashes --no-deps -r /requirements-chopchop-theano.txt

COPY vendor/chopchop/ /opt/chopchop/
RUN cp /opt/chopchop/chopchop.py /opt/chopchop/chopchop.runtime.py \
    && python /opt/chopchop/LOCAL_PATCHES/apply.py \
        /opt/chopchop/chopchop.runtime.py \
        /opt/chopchop/LOCAL_PATCHES/0001-scoring.patch \
    && python -c "import keras, sklearn, theano; print(keras.__version__, sklearn.__version__, theano.__version__)"

FROM quay.io/biocontainers/minimap2@sha256:fdc9ef8bfbd31bab59a61b2e90dd226647deed971556175a4cd004f0bcdc7608 AS minimap2-runtime

FROM python:3.12.11-slim-bookworm@sha256:519591d6871b7bc437060736b9f7456b8731f1499a57e22e6c285135ae657bf7 AS python3-runtime

ARG VCS_REF=unknown
ARG NCBI_DATASETS_VERSION=18.34.0
LABEL org.opencontainers.image.title="CRISPR Drawer" \
      org.opencontainers.image.revision="${VCS_REF}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    CRISPR_DRAWER_SCRATCH=/scratch \
    CRISPR_DRAWER_GENOMES=/genomes \
    CRISPR_DRAWER_RESULTS=/results \
    NICEGUI_STORAGE_PATH=/scratch/nicegui-storage \
    CHOPCHOP_HOME=/opt/chopchop \
    CHOPCHOP_PYTHON=/usr/local/bin/python2.7 \
    MINIMAP2=/usr/local/bin/minimap2 \
    NCBI_DATASETS=/usr/local/bin/datasets \
    CRISPR_DRAWER_NCBI_TIMEOUT_SECONDS=900 \
    KERAS_BACKEND=theano \
    THEANO_FLAGS=blas.ldflags=,cxx=

RUN groupadd --gid 10001 crispr \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin crispr \
    && mkdir -p /app /scratch /genomes /results /selections /opt/chopchop \
    && chown -R 10001:10001 /app /scratch /genomes /results /selections

WORKDIR /app

ADD --checksum=sha256:80201706460d0b97e32e33b0daa62fa6cb5093d69745170efb0531b5dec40751 \
    https://github.com/ncbi/datasets/releases/download/v${NCBI_DATASETS_VERSION}/linux-amd64.cli.package.zip \
    /opt/ncbi-datasets-cli.zip
RUN mkdir /opt/ncbi-datasets-cli \
    && python3 -m zipfile -e /opt/ncbi-datasets-cli.zip /opt/ncbi-datasets-cli \
    && install -m 0755 /opt/ncbi-datasets-cli/datasets /usr/local/bin/datasets \
    && datasets version \
    && rm -rf /opt/ncbi-datasets-cli /opt/ncbi-datasets-cli.zip

COPY requirements-runtime.txt ./
RUN python3 -m pip install -r requirements-runtime.txt

COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY licenses/ ./licenses/
COPY src/ ./src/
COPY scripts/container-entrypoint.sh /usr/local/bin/container-entrypoint
COPY --from=chopchop-runtime /usr/local/bin/python2.7 /usr/local/bin/python2.7
COPY --from=chopchop-runtime /usr/local/lib/libpython2.7.so.1.0 /usr/local/lib/libpython2.7.so.1.0
COPY --from=chopchop-runtime /usr/local/lib/python2.7/ /usr/local/lib/python2.7/
COPY --from=chopchop-runtime /usr/lib/x86_64-linux-gnu/libcrypto.so.1.1 /usr/lib/x86_64-linux-gnu/libcrypto.so.1.1
COPY --from=chopchop-runtime /usr/lib/x86_64-linux-gnu/libssl.so.1.1 /usr/lib/x86_64-linux-gnu/libssl.so.1.1
COPY --from=chopchop-runtime /opt/chopchop/ /opt/chopchop/
COPY --from=bowtie-files --chmod=0755 /bowtie/ /opt/chopchop/bowtie/
COPY --from=deepcpf1-files --chmod=0644 /models/ /opt/chopchop/models/
COPY --from=minimap2-runtime /usr/local/bin/minimap2 /usr/local/bin/minimap2

RUN ldconfig \
    && test "$(minimap2 --version)" = "2.30-r1287" \
    && python2.7 -c "import keras, sklearn, theano; print(keras.__version__, sklearn.__version__, theano.__version__)" \
    && python3 -m pip install --no-deps .

ENV PYTHONPATH=/app

USER 10001:10001
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/healthz', timeout=3).read()"]

ENTRYPOINT ["container-entrypoint"]
CMD ["crispr-drawer-ui", "--host", "0.0.0.0", "--port", "8501"]

FROM python3-runtime AS test

USER root
COPY requirements-dev.txt requirements-azimuth-reference.txt ./
RUN python3 -m pip install -r requirements-dev.txt
RUN python2.7 -m pip install --require-hashes --no-deps \
        -r requirements-azimuth-reference.txt
COPY tests/ ./tests/
USER 10001:10001

CMD ["pytest", "-q"]
