#!/usr/bin/env bash
set -euo pipefail
umask 077

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
env_file=${TENUTE_ENV_FILE:-.env}
if [[ ! -r "$env_file" ]]; then
    printf 'File di ambiente non leggibile: %s\n' "$env_file" >&2
    exit 1
fi
if [[ "$env_file" != /* ]]; then
    env_file="./$env_file"
fi
set -a
source "$env_file"
set +a

backup_dir="$HOME/backups"
media_dir=${TENUTE_BACKUP_MEDIA_DIR:-"$PWD/media"}
daily_keep=${TENUTE_BACKUP_DAILY:-7}
weekly_keep=${TENUTE_BACKUP_WEEKLY:-4}
monthly_keep=${TENUTE_BACKUP_MONTHLY:-12}
export TZ=${TENUTE_BACKUP_TZ:-Europe/Rome}

for limit in "$daily_keep" "$weekly_keep" "$monthly_keep"; do
    if [[ ! "$limit" =~ ^(0|[1-9][0-9]{0,5})$ ]]; then
        printf 'La rotazione richiede numeri interi non negativi.\n' >&2
        exit 1
    fi
done

if [[ ! -d "$media_dir" ]]; then
    printf 'Cartella media non trovata: %s\n' "$media_dir" >&2
    exit 1
fi

mkdir -p -- "$backup_dir"/{daily,weekly,monthly}
exec 9>"$backup_dir/.lock"
flock -n 9 || exit 0

read -r day week month < <(date '+%F %G-W%V %Y-%m')
daily_file="$backup_dir/daily/tenute-$day.tar"
weekly_file="$backup_dir/weekly/tenute-$week.tar"
monthly_file="$backup_dir/monthly/tenute-$month.tar"

if [[ ! -f "$daily_file" ]]; then
    staging=$(mktemp -d -- "$backup_dir/.backup.XXXXXX")
    trap 'rm -rf -- "$staging"' EXIT

    PGPASSWORD=${DB_PASSWORD:-} PGCONNECT_TIMEOUT=15 pg_dump --no-password --format=custom \
        --host="${DB_HOST:-localhost}" --port="${DB_PORT:-5432}" \
        --username="${DB_USER:-tenute_carnevale}" --dbname="${DB_NAME:-tenute_carnevale}" \
        --file="$staging/database.dump"
    pg_restore --list "$staging/database.dump" > /dev/null
    tar -czf "$staging/media.tar.gz" -C "$media_dir" .
    gzip -t "$staging/media.tar.gz"
    tar -cf "$staging/backup.tar" -C "$staging" database.dump media.tar.gz
    mv -T -- "$staging/backup.tar" "$daily_file"
fi

# Promuove la prima copia riuscita del periodo tramite hard link.
[[ -f "$weekly_file" ]] || ln -T -- "$daily_file" "$weekly_file"
[[ -f "$monthly_file" ]] || ln -T -- "$daily_file" "$monthly_file"

# Mantiene i file più recenti con il formato previsto per la singola fascia.
prune_backups() {
    local directory=$1 pattern=$2 limit=$3 file
    local -a backups=()
    while IFS= read -r -d '' file; do
        backups+=("$file")
    done < <(find "$directory" -regextype posix-extended -maxdepth 1 -type f \
        -regex ".*/tenute-${pattern}\\.tar" -print0 | LC_ALL=C sort -zr)
    if (( ${#backups[@]} > limit )); then
        rm -- "${backups[@]:limit}"
    fi
}

prune_backups "$backup_dir/daily" '[0-9]{4}-[0-9]{2}-[0-9]{2}' "$daily_keep"
prune_backups "$backup_dir/weekly" '[0-9]{4}-W[0-9]{2}' "$weekly_keep"
prune_backups "$backup_dir/monthly" '[0-9]{4}-[0-9]{2}' "$monthly_keep"

printf 'Backup PostgreSQL e media completato per il %s.\n' "$day"
