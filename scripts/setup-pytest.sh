#!/bin/sh
set -eu

releasecheck_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
releasecheck_python=${RELEASECHECK_PYTHON:-python3}

for releasecheck_version in 9.1.0 9.1.1; do
    releasecheck_env="$releasecheck_root/.venv/pytest-$releasecheck_version"
    if [ ! -x "$releasecheck_env/bin/python" ]; then
        "$releasecheck_python" -m venv "$releasecheck_env"
    fi
    "$releasecheck_env/bin/python" -m pip --isolated install --disable-pip-version-check \
        --only-binary=:all: --index-url https://pypi.org/simple "pytest==$releasecheck_version"
    "$releasecheck_env/bin/python" -I -c \
        'import sys, pytest; assert pytest.__version__ == sys.argv[1], pytest.__version__; print(f"Verified pytest {pytest.__version__}")' \
        "$releasecheck_version"
done
