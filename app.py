"""Abre Hi-lights en una ventana propia (Edge en modo app, sin barra de direcciones).

Uso:  python app.py          (luces reales)
      python app.py --demo   (luces simuladas, para probar el diseño)
Sin consola: pythonw app.py (para el acceso directo).

Si no abre, el motivo queda en %LOCALAPPDATA%/LucesWifi/errores.log (sin claves ni IPs).
Una sola app abierta a la vez: si ya hay una, se trae su ventana al frente.
"""
import logging, os, re, shutil, subprocess, sys, tempfile, threading, time, traceback, webbrowser

# El .exe (tools/armar_instaladores.py) no tiene carpeta propia: los datos van a %APPDATA%\LucesWifi\datos.
# Sin luces propias ahí, abre con las de ejemplo.
EMPAQUETADA = bool(getattr(sys, "frozen", False))
if EMPAQUETADA:
    _datos = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "LucesWifi", "datos")
    os.makedirs(_datos, exist_ok=True)
    os.environ["HILIGHTS_DATOS"] = _datos

from werkzeug.serving import make_server

import lista_luces
import servidor

# Al cerrar la ventana, la página avisa "adiós". Si en este tiempo no llega otro
# pedido (al recargar sí llega), la app termina.
ESPERA_TRAS_ADIOS = 3
# Red de seguridad si el aviso no llega (por ejemplo, si Edge se cuelga): sin señales
# por este tiempo, la app se cierra sola. Es largo porque Edge frena los avisos de una
# ventana minimizada (hasta 1 por minuto).
ESPERA_SIN_LATIDO = 180

# Opacidad de la ventana (1 = opaca). Es pareja para toda la ventana, texto incluido:
# Edge no deja ver solo el fondo a través.
OPACIDAD = 0.95
TITULO_VENTANA = "Hi-lights"  # el <title> de web/index.html

# Datos de la app fuera del repo: perfil de Edge y log de errores
CARPETA_DATOS = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "LucesWifi")
ARCHIVO_LOG = os.path.join(CARPETA_DATOS, "errores.log")
LOG_MAXIMO = 200_000  # bytes; si pasa, se queda con la mitad más nueva


# ---------- log de errores de arranque ----------
# Con pythonw no hay consola: si algo falla al abrir, queda escrito acá.

def limpiar_texto(texto):
    """Tapa lo que no tiene que quedar en el log: IPs, el código de acceso de la
    dirección y textos largos tipo clave o ID."""
    texto = re.sub(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])", "x.x.x.x", texto)
    texto = re.sub(r"([?&]t=)[^\s&\"']+", r"\1[oculto]", texto)
    texto = re.sub(r"(?<![A-Za-z0-9])[A-Za-z0-9]{16,}(?![A-Za-z0-9])", "[oculto]", texto)
    # Entre comillas, sin espacios ni barras (no es una ruta) y de 16 o más: puede ser una clave
    texto = re.sub(r"(['\"])[^\s'\"\\/]{16,}\1", r"\1[oculto]\1", texto)
    return texto


def registrar_error(texto):
    try:
        os.makedirs(CARPETA_DATOS, exist_ok=True)
        if os.path.exists(ARCHIVO_LOG) and os.path.getsize(ARCHIVO_LOG) > LOG_MAXIMO:
            with open(ARCHIVO_LOG, encoding="utf-8", errors="replace") as f:
                nuevo = f.read()[-LOG_MAXIMO // 2:]
            with open(ARCHIVO_LOG, "w", encoding="utf-8") as f:
                f.write(nuevo)
        with open(ARCHIVO_LOG, "a", encoding="utf-8") as f:
            f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{limpiar_texto(texto).rstrip()}\n")
    except OSError:
        pass  # si ni el log se puede escribir, no hay mucho más que hacer


def avisar(texto):
    # Con consola, se imprime; sin consola (pythonw), un cartel de Windows
    if sys.stdout is not None:
        print(texto, flush=True)
    elif sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, texto, TITULO_VENTANA, 0x40)  # ícono de información


# ---------- una sola app abierta ----------
# Una marca de Windows con nombre (mutex): la primera app la crea; si al arrancar
# ya existe, hay otra abierta (real o demo). Se libera sola cuando la app termina.

_marca = None


def soy_la_unica():
    global _marca
    if sys.platform != "win32":
        return True
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k.CreateMutexW.restype = wintypes.HANDLE
    _marca = k.CreateMutexW(None, False, "Local\\LucesWifi")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def traer_ventana_existente():
    """Restaura y trae al frente la ventana "Hi-lights". Devuelve si encontró alguna."""
    u = _win()
    encontradas = ventanas_luces()
    for h in encontradas:
        if u.IsIconic(h):
            u.ShowWindow(h, 9)  # SW_RESTORE
        u.SetForegroundWindow(h)
    return bool(encontradas)


def buscar_edge():
    candidatos = [shutil.which("msedge")]
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidatos.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    return next((c for c in candidatos if c and os.path.exists(c)), None)


# ---------- opacidad de la ventana (solo Windows) ----------
# Edge puede abrir la ventana desde un proceso que ya estaba andando, así que no se
# busca por proceso sino por título, y solo entre las ventanas que aparecieron
# después de lanzar Edge (las que ya estaban abiertas no se tocan).

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x80000
LWA_ALPHA = 2
_user32 = None


def _win():
    global _user32
    if _user32 is None:
        import ctypes
        from ctypes import wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u.EnumWindows.argtypes = [u.EnumProc, wintypes.LPARAM]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetWindowLongW.restype = ctypes.c_long
        u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        u.SetWindowLongW.restype = ctypes.c_long
        u.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
        u.SetLayeredWindowAttributes.restype = wintypes.BOOL
        u.IsIconic.argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        _user32 = u
    return _user32


def ventanas_luces():
    import ctypes
    u = _win()
    encontradas = []

    def cada(h, _):
        if u.IsWindowVisible(h):
            largo = u.GetWindowTextLengthW(h)
            texto = ctypes.create_unicode_buffer(largo + 1)
            u.GetWindowTextW(h, texto, largo + 1)
            if texto.value == TITULO_VENTANA:
                encontradas.append(h)
        return True

    u.EnumWindows(u.EnumProc(cada), 0)
    return set(encontradas)


def poner_opacidad(h):
    import ctypes
    u = _win()
    estilo = u.GetWindowLongW(h, GWL_EXSTYLE)
    if not estilo & WS_EX_LAYERED:
        u.SetWindowLongW(h, GWL_EXSTYLE, estilo | WS_EX_LAYERED)
    if not u.SetLayeredWindowAttributes(h, 0, round(255 * OPACIDAD), LWA_ALPHA):
        raise ctypes.WinError(ctypes.get_last_error())


def vigilar_opacidad(antes):
    # Cada segundo: a las ventanas nuevas de la app sin opacidad (por ejemplo si Edge
    # volvió a crear la ventana) se la pone. No toca las que ya estaban antes.
    while True:
        try:
            for h in ventanas_luces() - antes:
                if not _win().GetWindowLongW(h, GWL_EXSTYLE) & WS_EX_LAYERED:
                    poner_opacidad(h)
        except OSError:
            pass  # la ventana se cerró justo o Windows no dejó: se reintenta
        time.sleep(1)


def main():
    pedida = "--demo" in sys.argv
    datos = os.environ.get("HILIGHTS_DATOS") or os.path.dirname(os.path.abspath(__file__))
    if not soy_la_unica():
        if not traer_ventana_existente():
            avisar("Hi-lights ya está abierta.")
        return
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # sin un renglón por cada pedido

    # Sin luces propias todavía, muestra las de ejemplo (y desde la pantalla se pasa a las propias)
    app = servidor.Puerta(demo=pedida or not lista_luces.hay(datos), cambiable=not pedida)
    # Puerto 0: el sistema elige uno libre. Solo escucha en esta compu.
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    url = f"http://127.0.0.1:{srv.server_port}/?t={app.app.config['TOKEN']}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    edge = buscar_edge()
    inicio = time.monotonic()
    con_opacidad = sys.platform == "win32" and OPACIDAD < 1
    antes = ventanas_luces() if con_opacidad else set()
    if edge:
        # Perfil propio: la ventana queda separada del Edge de siempre
        perfil = os.path.join(CARPETA_DATOS, "edge")
        # Edge suele relanzarse a sí mismo y la ventana queda en otro proceso: por
        # eso no esperamos a este proceso, sino a los avisos de la página
        subprocess.Popen([
            edge, f"--app={url}", f"--user-data-dir={perfil}",
            "--window-size=1180,900", "--no-first-run", "--no-default-browser-check",
        ])
        if con_opacidad:
            threading.Thread(target=vigilar_opacidad, args=(antes,), daemon=True).start()
    else:
        print("No encontré Edge: abro el navegador común.", flush=True)
        webbrowser.open(url)

    print(f"Hi-lights en {url.split('?')[0]} (cerrá la ventana o apretá Ctrl+C para salir)", flush=True)
    try:
        while True:
            time.sleep(0.5)
            ahora = time.monotonic()
            adios = app.app.config["ADIOS"]
            if adios is not None and ahora - adios > ESPERA_TRAS_ADIOS:
                break  # cerraste la ventana
            ultimo = app.app.config["ULTIMO_LATIDO"]
            if ahora - (ultimo if ultimo is not None else inicio) > ESPERA_SIN_LATIDO:
                break
    except KeyboardInterrupt:
        pass
    srv.shutdown()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        registrar_error(traceback.format_exc())
        avisar(f"No se pudo abrir Hi-lights. El motivo quedó en {ARCHIVO_LOG}")
        sys.exit(1)
