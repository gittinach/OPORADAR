"""Temporal: XML de actos posteriores (admitidos, fecha de examen, aprobados) y de sus convocatorias,
y sumarios de prueba de años anteriores, para desarrollar el histórico."""
import os, re, sys, time, urllib.request
sys.path.insert(0, ".")
import sync_boe

out = "exploracion/historico"
os.makedirs(out, exist_ok=True)

def bajar(ref):
    ruta = f"{out}/{ref}.xml"
    if os.path.exists(ruta):
        return open(ruta, encoding="utf-8").read()
    try:
        raw = sync_boe.fetch_url(f"https://www.boe.es/diario_boe/xml.php?id={ref}")
    except Exception as e:
        print("fallo", ref, e); return ""
    open(ruta, "w", encoding="utf-8").write(raw)
    time.sleep(0.5)
    return raw

refs = [r.strip() for r in open("exploracion/refs_historico.txt") if r.strip()]
for ref in refs:
    raw = bajar(ref)
    for ant in re.findall(r'<anterior referencia="(BOE-A-\d{4}-\d+)"', raw):
        bajar(ant)

# ¿Llega la API de sumarios a 2023? Cuenta de disposiciones de II.B en tres días sueltos.
os.makedirs(f"{out}/sumarios", exist_ok=True)
import datetime
for d in ("2023-03-15", "2024-06-12", "2025-10-08"):
    dia = datetime.date.fromisoformat(d)
    items, ok = sync_boe.fetch_summary_day(dia)
    with open(f"{out}/sumarios/{d}.txt", "w", encoding="utf-8") as f:
        f.write(f"ok={ok} n={len(items)}\n")
        for it in items:
            f.write(f"{it['id']}\t{it['title'][:300]}\n")
print(len(os.listdir(out)), "ficheros")
