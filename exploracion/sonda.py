"""Sonda temporal (30): por qué no se leen desde GitHub los boletines de Alicante, Cuenca, Ciudad Real y Albacete."""
import json, os, socket, subprocess, urllib.request

OUT = "exploracion/m30"
os.makedirs(OUT, exist_ok=True)
salida = {}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "es-ES,es;q=0.9"}
URLS = {"alicante": ["https://www.dip-alicante.es/bop2/", "https://www.dip-alicante.es/"],
        "cuenca": ["https://www.dipucuenca.es/", "https://www.dipucuenca.es/bop"],
        "ciudadreal": ["https://bop.dipucr.es/", "https://www.dipucr.es/"],
        "albacete": ["https://www.dipualba.es/WebBop/", "https://www.dipualba.es/"]}
salida["ip"] = subprocess.run(["curl", "-s", "-m", "15", "https://ipinfo.io/json"], capture_output=True).stdout.decode()[:400]
for sitio, urls in URLS.items():
    for n, u in enumerate(urls):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
                d = r.read(300000)
                info = {"estado": r.status, "final": r.url, "bytes": len(d), "servidor": r.headers.get("server"), "inicio": d[:300].decode("utf-8", "replace")}
                open(f"{OUT}/{sitio}-{n}.html", "wb").write(d)
        except urllib.error.HTTPError as e:
            info = {"estado": e.code, "cabeceras": dict(e.headers), "cuerpo": e.read(600).decode("utf-8", "replace")}
        except Exception as e:  # noqa: BLE001
            info = {"error": repr(e)[:300]}
        salida[f"{sitio} {u}"] = info
    host = urls[0].split("/")[2]
    try:
        salida[sitio + " dns"] = socket.gethostbyname_ex(host)[2]
        r = subprocess.run(f"echo | openssl s_client -connect {host}:443 -servername {host} 2>&1 | grep -E 'depth|verify|subject|issuer|Verification' | head -12", shell=True, capture_output=True)
        salida[sitio + " certificado"] = r.stdout.decode()[:900]
    except Exception as e:  # noqa: BLE001
        salida[sitio + " dns"] = repr(e)
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
