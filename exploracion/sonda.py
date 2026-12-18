"""Sonda temporal (4): prueba el emparejamiento con el CIDO sobre una copia del registro real y deja
un informe para revisarlo a mano. No toca datos/registro.sqlite."""
import shutil, subprocess, sys
shutil.copy("datos/registro.sqlite", "/tmp/registro.sqlite")
r = subprocess.run([sys.executable, "-m", "motor.fuentes.cido", "--registro", "/tmp/registro.sqlite",
                    "--informe", "exploracion/informe_cido.json"])
sys.exit(r.returncode)
