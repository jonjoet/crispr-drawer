#!/usr/bin/env bash
set -euo pipefail

crispr-drawer genome cleanup-staging >/dev/null
exec "$@"
