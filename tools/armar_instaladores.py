"""Arma los dos archivos para bajar: instaladores/Hi-lights.exe y instaladores/Hi-lights.apk.

Uso, desde la raíz:  <python con pyinstaller, flask, tinytuya y flux_led> tools/armar_instaladores.py [exe] [apk]
El APK necesita lo mismo que `gradle :app:assembleDebug` (ver README), con `gradle` a mano o en GRADLE.
Antes de terminar revisa que no haya quedado adentro ningún archivo con claves. No publica nada.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

RAIZ = pathlib.Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "instaladores"
PRIVADOS = re.compile(r"(devices|snapshot|estado_luces|grupos|moods|orden|config_local|horarios_pausados|pausas_tuya|"
                      r"tuya_nube|vinculo|luces|luces_tuya|tuya-raw|tinytuya|programaciones)\.json|captura|\.env$", re.I)


def revisar(nombres, donde):
    malos = [n for n in nombres if PRIVADOS.search(n)]
    if malos:
        sys.exit(f"{donde}: hay archivos privados adentro, no se usa: {malos}")


def exe():
    trabajo = RAIZ / "build" / "exe"
    web = trabajo / "web"
    shutil.rmtree(trabajo, ignore_errors=True)
    web.mkdir(parents=True)
    for n in ("index.html", "app.js", "estilos.css", "logo.svg"):  # lista cerrada, como en el APK
        shutil.copy(RAIZ / "web" / n, web / n)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--onefile", "--windowed",
                    "--name", "Hi-lights", "--icon", str(RAIZ / "luces.ico"), "--add-data", f"{web}{os.pathsep}web",
                    "--exclude-module", "tkinter", "--paths", str(RAIZ), "--distpath", str(trabajo / "dist"),
                    "--workpath", str(trabajo / "temporal"), "--specpath", str(trabajo), str(RAIZ / "app.py")], check=True)
    hecho = trabajo / "dist" / "Hi-lights.exe"
    from PyInstaller.archive.readers import CArchiveReader
    revisar(CArchiveReader(str(hecho)).toc, "exe")
    shutil.copy(hecho, SALIDA / hecho.name)


def apk():
    gradle = os.environ.get("GRADLE") or shutil.which("gradle") or sys.exit("No encuentro gradle.")
    subprocess.run([gradle, "--no-daemon", "--console=plain", "-q", ":app:assembleRelease"], cwd=RAIZ / "android", check=True, shell=os.name == "nt")
    hecho = RAIZ / "android/app/build/outputs/apk/release/app-release.apk"
    with zipfile.ZipFile(hecho) as z:
        nombres = z.namelist()
        for n in [n for n in nombres if n.endswith(".imy")]:  # el código de la app va en un zip adentro
            with z.open(n) as f, zipfile.ZipFile(f) as adentro:
                nombres += adentro.namelist()
    revisar(nombres, "apk")
    shutil.copy(hecho, SALIDA / "Hi-lights.apk")


if __name__ == "__main__":
    SALIDA.mkdir(exist_ok=True)
    for que in sys.argv[1:] or ("exe", "apk"):
        {"exe": exe, "apk": apk}[que]()
        print(que, "listo", flush=True)
