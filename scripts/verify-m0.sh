#!/usr/bin/env bash
set -euo pipefail

image_name="${CRISPR_DRAWER_TEST_IMAGE:-crispr-drawer:test}"
vcs_ref="$(git rev-parse HEAD)"

docker build --target test --build-arg "VCS_REF=${vcs_ref}" -t "${image_name}" .
docker run --rm "${image_name}" pytest -q
docker run --rm "${image_name}" ruff check src tests streamlit_app
docker run --rm "${image_name}" mypy src
docker run --rm "${image_name}" crispr-drawer --help
docker compose config --quiet
