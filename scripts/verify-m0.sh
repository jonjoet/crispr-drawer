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
docker run --rm "${image_name}" pytest -q tests/unit tests/integration --ignore=tests/integration/test_web_pages.py --ignore=tests/integration/test_picker_app.py
docker run --rm "${image_name}" pytest -q tests/integration/test_web_pages.py
docker run --rm "${image_name}" pytest -q tests/integration/test_picker_app.py
docker run --rm "${image_name}" pytest -q tests/container
docker run --rm "${image_name}" python2.7 tests/legacy/chopchop_scoring_checks.py
docker run --rm "${image_name}" ruff check src tests
docker run --rm "${image_name}" mypy src
docker run --rm "${image_name}" crispr-drawer --help
docker compose config --quiet
docker compose config --format json \
    | docker run --rm -i --entrypoint python3 "${image_name}" \
        tests/container/compose_contract.py 127.0.0.1 volume
CRISPR_DRAWER_BIND_ADDRESS=0.0.0.0 \
CRISPR_DRAWER_SCRATCH_MOUNT=/srv/crispr-drawer/scratch \
CRISPR_DRAWER_GENOMES_MOUNT=/srv/crispr-drawer/genomes \
CRISPR_DRAWER_RESULTS_MOUNT=/srv/crispr-drawer/results \
CRISPR_DRAWER_SELECTIONS_MOUNT=/srv/crispr-drawer/selections \
    docker compose config --format json \
    | docker run --rm -i --entrypoint python3 "${image_name}" \
        tests/container/compose_contract.py 0.0.0.0 bind
