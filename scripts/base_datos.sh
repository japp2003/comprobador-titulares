#!/bin/sh
# Arranca, para o crea la base de datos local del proyecto.
#   sh scripts/base_datos.sh arrancar | parar | estado
# Los datos van fuera del Escritorio: si iCloud los sincroniza, puede estropearlos.
# Sin red ni contraseña: solo se entra por un socket local y con tu usuario del sistema.
set -eu
BIN="${PG_BIN:-/Applications/Postgres.app/Contents/Versions/latest/bin}"
BASE="$HOME/.comprobador"
DATOS="$BASE/pg"

case "${1:-}" in
arrancar)
    if [ ! -d "$DATOS" ]; then
        mkdir -p "$BASE" && chmod 700 "$BASE"
        "$BIN/initdb" -D "$DATOS" -E UTF8 --locale=C --auth=peer >/dev/null
        printf "listen_addresses = ''\nunix_socket_directories = '%s'\n" "$BASE" \
            >>"$DATOS/postgresql.conf"
    fi
    "$BIN/pg_ctl" -D "$DATOS" status >/dev/null ||
        "$BIN/pg_ctl" -D "$DATOS" -l "$BASE/pg.log" -w start >/dev/null
    "$BIN/psql" -h "$BASE" -d postgres -tAc \
        "select 1 from pg_database where datname = 'comprobador'" | grep -q 1 ||
        "$BIN/createdb" -h "$BASE" comprobador
    "$BIN/psql" -h "$BASE" -d comprobador -qc "set client_min_messages = warning; create extension if not exists vector"
    echo "Base de datos lista"
    ;;
parar) "$BIN/pg_ctl" -D "$DATOS" -m fast stop ;;
estado) "$BIN/pg_ctl" -D "$DATOS" status ;;
*) echo "Uso: $0 arrancar | parar | estado" && exit 1 ;;
esac
