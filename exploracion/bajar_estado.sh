#!/bin/sh
# Temporal: descarga el XML de las convocatorias del Estado para desarrollar el lector por anexos.
mkdir -p exploracion/estado
while read ref; do
  [ -n "$ref" ] || continue
  curl -sS -f -A "Mozilla/5.0 OpoRadar" "https://www.boe.es/diario_boe/xml.php?id=$ref" -o "exploracion/estado/$ref.xml" || echo "fallo $ref"
  sleep 1
done < exploracion/refs_estado.txt
ls -la exploracion/estado | head -40
