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

venv_dir="${TENUTE_VENV_DIR:-.venv}"
if [[ ! -x "$venv_dir/bin/python" ]]; then
    python3 -m venv "$venv_dir"
fi

"$venv_dir/bin/python" -m pip install --upgrade -r requirements.txt
"$venv_dir/bin/python" manage.py migrate --noinput
"$venv_dir/bin/python" manage.py collectstatic --noinput

sudo systemctl restart tenute-carnevale.service
sudo systemctl restart nginx.service
