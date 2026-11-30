#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ -f .env ]]; then
    set -a
    source ./.env
    set +a
fi

venv_dir="${TENUTE_VENV_DIR:-.venv}"
if [[ ! -x "$venv_dir/bin/python" ]]; then
    python3 -m venv "$venv_dir"
fi
source "$venv_dir/bin/activate"

python -m pip install --upgrade -r requirements.txt
python manage.py migrate
exec python manage.py runserver "$@"
