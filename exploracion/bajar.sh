#!/bin/sh
mkdir -p exploracion/xml
while read ref; do
  [ -n "$ref" ] || continue
  curl -sS -f -A "Mozilla/5.0 OpoRadar" "https://www.boe.es/diario_boe/xml.php?id=$ref" -o "exploracion/xml/$ref.xml" || echo "fallo $ref"
  sleep 1
done < exploracion/refs.txt
