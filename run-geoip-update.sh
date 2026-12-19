#!/usr/bin/env bash
set -euo pipefail

config_file="${TENUTE_GEOIP_CONFIG:-/etc/GeoIP.conf}"
database_dir="${TENUTE_GEOIP_DIR:-/var/lib/geoip}"
gunicorn_service="${TENUTE_GUNICORN_SERVICE:-tenute-carnevale.service}"
edition="${TENUTE_GEOIP_EDITION:-GeoLite2-Country}"
case "$edition" in
    GeoLite2-Country|GeoLite2-City) ;;
    *)
        printf 'Edizione GeoIP non supportata: %s\n' "$edition" >&2
        exit 1
        ;;
esac
database_file="$database_dir/$edition.mmdb"
loaded_hash="$database_dir/.tenute-geoip-loaded.sha256"

mkdir -p -- "$database_dir"
exec 9>"$database_dir/.tenute-geoip-update.lock"
flock -n -E 75 9 || {
    status=$?
    if (( status == 75 )); then
        exit 0
    fi
    exit "$status"
}

geoipupdate -v -f "$config_file" -d "$database_dir"
if [[ ! -s "$database_file" ]]; then
    printf 'Database GeoIP assente o vuoto: %s\n' "$database_file" >&2
    exit 1
fi

checksum=$(sha256sum < "$database_file")
checksum="${checksum%% *}"
if [[ -f "$loaded_hash" ]] && [[ $(< "$loaded_hash") == "$checksum" ]]; then
    printf 'Database GeoIP invariato.\n'
    exit 0
fi

# Registra il checksum solo dopo il riavvio, così un errore viene ritentato.
pending_hash=$(mktemp -- "$database_dir/.tenute-geoip-loaded.XXXXXX")
trap 'rm -f -- "$pending_hash"' EXIT
printf '%s\n' "$checksum" > "$pending_hash"
systemctl restart "$gunicorn_service"
mv -T -- "$pending_hash" "$loaded_hash"
printf 'Database GeoIP caricato dal servizio %s.\n' "$gunicorn_service"
