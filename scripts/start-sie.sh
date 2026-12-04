#!/bin/sh
set -eu
umask 077

runtime_dir=${RELEASECHECK_SIE_DIR:-"$HOME/.cache/releasecheck/sie"}
server="$runtime_dir/venv/bin/sie-server"
port=${SIE_PORT:-18093}
model=${SIE_MODEL:-cross-encoder/ms-marco-MiniLM-L-6-v2}

if [ ! -x "$server" ]; then
    cat >&2 <<EOF
SIE is not installed in $runtime_dir/venv.
Run these commands with native Python 3.12, then rerun this script.
  python3.12 -m venv "$runtime_dir/venv"
  "$runtime_dir/venv/bin/python" -m pip install 'sie-server[local]==0.11.1'
EOF
    exit 1
fi

mkdir -p "$runtime_dir/hf" "$runtime_dir/cache"
export HF_HOME="$runtime_dir/hf"
export XDG_CACHE_HOME="$runtime_dir/cache"
export HF_HUB_DISABLE_TELEMETRY=1
export SIE_IPC_SOCKET_PATH="/tmp/releasecheck-sie-$(id -u)-$port.sock"
exec "$server" serve \
    --host 127.0.0.1 \
    --port "$port" \
    --device "${SIE_DEVICE:-auto}" \
    --preload "$model"
