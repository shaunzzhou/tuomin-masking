#!/usr/bin/env bash
# Developer convenience script for launching the masking service locally.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${ROOT_DIR}/.venv"

log() {
    printf '[dev.sh] %s\n' "$*" >&2
}

ensure_virtualenv() {
    if [ -d "${VENV_DIR}" ]; then
        return
    fi

    log "Creating virtual environment at ${VENV_DIR}"
    python3 -m venv "${VENV_DIR}"
}

install_dependencies() {
    if command -v uv >/dev/null 2>&1; then
        log "Installing dependencies with uv"
        uv pip install -r "${ROOT_DIR}/requirements.txt"
    else
        log "Installing dependencies with pip"
        "${VENV_DIR}/bin/pip" install --upgrade pip
        "${VENV_DIR}/bin/pip" install -r "${ROOT_DIR}/requirements.txt"
    fi
}

launch_service() {
    export PYTHONPATH="${ROOT_DIR}:${PYTHONPATH:-}"
    export LOG_FORMAT="${LOG_FORMAT:-plain}"
#    export API_KEYS="${API_KEYS:-dev-local-key}"
    export UPLOAD_DIR="${UPLOAD_DIR:-${ROOT_DIR}/data/uploads}"
    export OUTPUT_DIR="${OUTPUT_DIR:-${ROOT_DIR}/data/outputs}"

    mkdir -p "${UPLOAD_DIR}" "${OUTPUT_DIR}"

    local port="${PORT:-8000}"
    log "Starting FastAPI service on 0.0.0.0:${port}"
    exec uvicorn app:app --host 0.0.0.0 --port "${port}" --reload
}

main() {
    ensure_virtualenv
    # shellcheck disable=SC1090
    source "${VENV_DIR}/bin/activate"

    install_dependencies
    launch_service
}

main "$@"
