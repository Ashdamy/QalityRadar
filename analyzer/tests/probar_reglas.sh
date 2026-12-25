#!/bin/sh
# Pasa cada archivo de reglas por sus ejemplos (`ruleid:` debe avisar, `ok:` no).
# Uso: sh analyzer/tests/probar_reglas.sh, con `semgrep` en el PATH.
set -e
cd "$(dirname "$0")/.."
for reglas in reglas/*.yml; do
  nombre=$(basename "$reglas" .yml)
  ejemplos=$(ls tests/reglas/"$nombre".*)
  echo "== $nombre"
  semgrep scan --test --metrics off --config "$reglas" $ejemplos
done
