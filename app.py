"""Abre Luces WiFi en una ventana propia (Edge en modo app, sin barra de direcciones).

Uso:  python app.py          (luces reales)
      python app.py --demo   (luces simuladas, para probar el diseño)
Sin consola: pythonw app.py (para el acceso directo).
"""
import logging, os, shutil, subprocess, sys, tempfile, threading, time, webbrowser

from werkzeug.serving import make_server

import servidor

# Al cerrar la ventana, la página avisa "adiós". Si en este tiempo no llega otro
# pedido (al recargar sí llega), la app termina.
ESPERA_TRAS_ADIOS = 3
# Red de seguridad si el aviso no llega (por ejemplo, si Edge se cuelga): sin señales
# por este tiempo, la app se cierra sola. Es largo porque Edge frena los avisos de una
# ventana minimizada (hasta 1 por minuto).
ESPERA_SIN_LATIDO = 180


def buscar_edge():
    candidatos = [shutil.which("msedge")]
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidatos.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    return next((c for c in candidatos if c and os.path.exists(c)), None)


def main():
    demo = "--demo" in sys.argv
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # sin un renglón por cada pedido

    app = servidor.crear_app(demo=demo)
    # Puerto 0: el sistema elige uno libre. Solo escucha en esta compu.
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    url = f"http://127.0.0.1:{srv.server_port}/?t={app.config['TOKEN']}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    edge = buscar_edge()
    inicio = time.monotonic()
    if edge:
        # Perfil propio: la ventana queda separada del Edge de siempre
        perfil = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "LucesWifi", "edge")
        # Edge suele relanzarse a sí mismo y la ventana queda en otro proceso: por
        # eso no esperamos a este proceso, sino a los avisos de la página
        subprocess.Popen([
            edge, f"--app={url}", f"--user-data-dir={perfil}",
            "--window-size=1180,900", "--no-first-run", "--no-default-browser-check",
        ])
    else:
        print("No encontré Edge: abro el navegador común.", flush=True)
        webbrowser.open(url)

    print(f"Luces WiFi en {url.split('?')[0]} (cerrá la ventana o apretá Ctrl+C para salir)", flush=True)
    try:
        while True:
            time.sleep(0.5)
            ahora = time.monotonic()
            adios = app.config["ADIOS"]
            if adios is not None and ahora - adios > ESPERA_TRAS_ADIOS:
                break  # cerraste la ventana
            ultimo = app.config["ULTIMO_LATIDO"]
            if ahora - (ultimo if ultimo is not None else inicio) > ESPERA_SIN_LATIDO:
                break
    except KeyboardInterrupt:
        pass
    srv.shutdown()


if __name__ == "__main__":
    main()
