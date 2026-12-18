"""Sonda temporal (31): direcciones reales de los boletines de Alicante y Albacete; certificado intermedio de Ciudad Real."""
import json, os, re, ssl, subprocess, urllib.request

OUT = "exploracion/m31"
os.makedirs(OUT, exist_ok=True)
salida = {}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "es-ES,es;q=0.9"}


def pide(u, ctx=None, n=600000):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40, context=ctx) as r:
        return r.status, r.url, r.read(n)


def enlaces(html, base):
    out = []
    for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        t = re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()
        if re.search(r"(?i)bop|bolet", m.group(1) + " " + t):
            out.append([t[:80], m.group(1)[:200]])
    return out[:40]


for nombre, u in (("alicante sede", "https://sede.diputacionalicante.es/"), ("alicante web", "https://www.diputacionalicante.es/"),
                  ("albacete web", "https://web.dipualba.es/"), ("albacete sede", "https://www.dipualba.es/"), ("ciudadreal web", "https://www.dipucr.es/")):
    try:
        e, final, d = pide(u)
        salida[nombre] = [e, final, enlaces(d.decode("utf-8", "replace"), final)]
    except Exception as ex:  # noqa: BLE001
        salida[nombre] = repr(ex)[:300]

# Ciudad Real: el servidor no envía el certificado intermedio. Se baja del emisor (dirección que da el
# propio certificado), se comprueba contra las raíces del sistema y se usa para verificar la conexión.
try:
    host = "bop.dipucr.es"
    pem = subprocess.run(f"echo | openssl s_client -connect {host}:443 -servername {host} 2>/dev/null | openssl x509", shell=True, capture_output=True).stdout
    open("/tmp/hoja.pem", "wb").write(pem)
    txt = subprocess.run("openssl x509 -in /tmp/hoja.pem -noout -text", shell=True, capture_output=True).stdout.decode()
    aia = re.search(r"CA Issuers - URI:(\S+)", txt).group(1)
    salida["cr aia"] = aia
    der = urllib.request.urlopen(aia, timeout=30).read()
    open("/tmp/inter.der", "wb").write(der)
    subprocess.run("openssl x509 -inform DER -in /tmp/inter.der -out /tmp/inter.pem || cp /tmp/inter.der /tmp/inter.pem", shell=True)
    salida["cr intermedio"] = subprocess.run("openssl x509 -in /tmp/inter.pem -noout -subject -issuer -enddate -fingerprint -sha256", shell=True, capture_output=True).stdout.decode()
    salida["cr verificacion intermedio"] = subprocess.run("openssl verify /tmp/inter.pem", shell=True, capture_output=True).stdout.decode() or "fallo"
    salida["cr verificacion hoja"] = subprocess.run("openssl verify -untrusted /tmp/inter.pem /tmp/hoja.pem", shell=True, capture_output=True).stdout.decode() or "fallo"
    open(f"{OUT}/ciudadreal-intermedio.pem", "w").write(open("/tmp/inter.pem").read())
    ctx = ssl.create_default_context()
    ctx.load_verify_locations("/tmp/inter.pem")
    e, final, d = pide("https://bop.dipucr.es/", ctx)
    h = d.decode("utf-8", "replace")
    open(f"{OUT}/ciudadreal-bop.html", "w", encoding="utf-8").write(h[:300000])
    salida["cr bop"] = [e, final, len(d), re.sub(r"<[^>]+>|\s+", " ", re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", "", h))[:1500],
                        [[re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()[:70], m.group(1)[:160]] for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', h, re.S)][:60]]
except Exception as ex:  # noqa: BLE001
    salida["cr error"] = repr(ex)[:400]
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
