#!/bin/sh
# Con la página arrancada: pregunta, confirma y mira que haya veredicto. Lo usa la CI con Docker.
set -eu
WEB="${1:-http://127.0.0.1:8000}"
JSON="Content-Type: application/json"
r=$(curl -sf "$WEB/api/chat" -H "$JSON" -d '{"mensajes": [{"de": "usuario",
  "texto": "La tasa de paro en España fue del 10,5 % en 2025"}]}')
echo "$r" | grep -q '"tipo":"confirmar"' || { echo "No pide confirmación: $r"; exit 1; }
hilo=$(echo "$r" | sed 's/.*"hilo":"\([^"]*\)".*/\1/')
# Con «No, es otra cosa» el agente busca en la base: así se prueban también los vectores.
b=$(curl -s "$WEB/api/confirmar" -H "$JSON" -d "{\"hilo\": \"$hilo\", \"opcion\": 0}")
case "$b" in
*"Búsqueda 1"*) ;;
*"El INE no responde"*) echo "Aviso: el INE no responde y la búsqueda se queda sin probar" ;;
*) echo "No busca en la base: $b" && exit 1 ;;
esac
r=$(curl -sf "$WEB/api/chat" -H "$JSON" -d '{"mensajes": [{"de": "usuario",
  "texto": "La tasa de paro en España fue del 10,5 % en 2025"}]}')
hilo=$(echo "$r" | sed 's/.*"hilo":"\([^"]*\)".*/\1/')
v=$(curl -sf "$WEB/api/confirmar" -H "$JSON" -d "{\"hilo\": \"$hilo\", \"opcion\": 1}")
echo "$v" | grep -q '"veredicto":"correcto"' || { echo "No da el veredicto: $v"; exit 1; }
echo "Funciona: pregunta, busca y juzga"
