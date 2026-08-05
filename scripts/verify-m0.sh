#!/usr/bin/env bash
set -euo pipefail

image_name="${CRISPR_DRAWER_TEST_IMAGE:-crispr-drawer:test}"
vcs_ref="$(git rev-parse HEAD)"

if [[ -n "$(git status --porcelain --untracked-files=normal)" ]]; then
    echo "Milestone 0 verification requires a clean committed tree" >&2
    exit 2
fi

git archive --format=tar "${vcs_ref}" \
    | docker build --target test --build-arg "VCS_REF=${vcs_ref}" -t "${image_name}" -
docker run --rm "${image_name}" pytest -q
docker run --rm "${image_name}" python2.7 tests/legacy/chopchop_scoring_checks.py
docker run --rm "${image_name}" ruff check src tests streamlit_app
docker run --rm "${image_name}" mypy src
docker run --rm "${image_name}" crispr-drawer --help
docker compose config --quiet
