#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

env_file="${TENUTE_ENV_FILE:-.env}"
if [[ ! -f "$env_file" || ! -r "$env_file" ]]; then
    printf 'File di ambiente mancante o illeggibile: %s\n' "$env_file" >&2
    exit 1
fi
if [[ "$env_file" != /* ]]; then
    env_file="./$env_file"
fi

set -a
source "$env_file"
set +a

python_bin="${TENUTE_VENV_DIR:-.venv}/bin/python"
if [[ ! -x "$python_bin" ]]; then
    printf 'Python della virtualenv mancante o non eseguibile: %s\n' "$python_bin" >&2
    exit 1
fi

# Evita che il cron avvii una seconda pulizia mentre la prima è in corso.
exec 9< "${BASH_SOURCE[0]}"
flock -n -E 75 9 || {
    status=$?
    if (( status == 75 )); then
        exit 0
    fi
    exit "$status"
}

status=0
for command in cleanup_ecoparcel_drafts clearsessions; do
    if ! "$python_bin" manage.py "$command"; then
        printf 'Pulizia fallita: %s\n' "$command" >&2
        status=1
    fi
done
exit "$status"
