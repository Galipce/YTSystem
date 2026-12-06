#!/bin/sh
# Runs pytest inside the ytsystem-test image (scripts/check.conf builds it).
#   --rm               resource hygiene: the container is gone when the run ends, red or green
#   --network none     hermetic: no test can reach a real API (cost, quota, determinism)
#   -v ...:/app:ro     data hygiene: a run cannot leave files in the repo for the next run
# Extra arguments go to pytest, e.g. tests/run.sh tests/test_quota.py -k budget
set -e
cd "$(dirname "$0")/.."
# dashboard/app/main.py creates data/media at import; the repo is read-only inside the container,
# and a fresh clone (CI) has no data/media (gitignored). Create the empty directory here, as
# production does at startup.
mkdir -p data/media
# Git Bash on Windows: docker.exe needs D:/... rather than /d/..., and no MSYS path rewriting.
here=$(pwd -W 2>/dev/null || pwd)
MSYS_NO_PATHCONV=1 exec docker run --rm --network none -v "$here:/app:ro" -w /app \
  -e PYTHONDONTWRITEBYTECODE=1 ytsystem-test \
  python -m pytest -q -p no:cacheprovider "$@"
