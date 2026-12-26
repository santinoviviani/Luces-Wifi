"""Arranca el servidor de Hi-lights adentro del celular. Lo llama MainActivity.

Arranca con luces simuladas. Cuando se traen las luces de la compu (pasar_al_celular.py), sus datos
quedan en la carpeta privada de la app y desde ahí usa las reales.
"""
import base64
import datetime
import ipaddress
import json
import logging
import os
import re
import threading

_candado = threading.Lock()
_url = None
_app = None


def _datos(carpeta):
    return os.path.join(carpeta, "datos")


def reales(carpeta):
    """¿Ya hay luces propias (de la compu o agregadas acá)? ¿Ya se trajeron las luces de la compu?"""
    return any(os.path.exists(os.path.join(_datos(carpeta), n)) for n in ("devices.json", "luces.json"))


def iniciar(carpeta):
    """Devuelve la dirección de la pantalla. Si ya estaba andando, la misma."""
    global _url
    with _candado:
        if _url is None:
            os.environ["APPDATA"] = carpeta  # los archivos de la app van a su carpeta privada
            con_reales = reales(carpeta)
            os.makedirs(_datos(carpeta), exist_ok=True)
            os.environ["HILIGHTS_DATOS"] = _datos(carpeta)  # las luces propias, sus moods y grupos
            from werkzeug.serving import make_server
            import servidor
            if not os.path.exists(os.path.join(servidor.WEB, "index.html")):
                raise RuntimeError("Falta la pantalla (carpeta web) en el APK.")
            logging.getLogger("werkzeug").setLevel(logging.ERROR)
            puerta = servidor.Puerta(demo=not con_reales, volver_tarde=True, al_crear=_al_crear)
            # Puerto 0: uno libre. Solo escucha adentro del celular, y pide el código de la dirección.
            srv = make_server("127.0.0.1", 0, puerta, threaded=True)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            _url = f"http://127.0.0.1:{srv.server_port}/?t={puerta.app.config['TOKEN']}"
        return _url


def _al_crear(app, demo):
    """Con cada app nueva: al abrir, y cuando cambia la lista de luces."""
    global _app
    _app = app
    if demo:
        return

    @app.after_request
    def despues(respuesta):
        # Al tocar horarios pudo aparecer o irse un «solo esta vez»
        from flask import request
        if request.method == "POST" and any(x in request.path for x in ("horarios", "planes", "programaciones", "comidas")):
            _agendar(app)
        return respuesta

    _agendar(app)


def _espera(vuelta, ahora):
    """En cuántos segundos hay que despertar la app (-1: nunca)."""
    if vuelta is None:
        return -1
    falta = (vuelta - ahora).total_seconds()
    if falta > 0:
        return int(falta) + 5
    return 1800 if falta > -3 * 3600 else 7200  # no se llegó a la luz: se reintenta


def _agendar(app):
    """Le pide a Android que despierte la app cuando tenga que volver un «solo esta vez»."""
    try:
        from java import jclass
    except ImportError:
        return  # en la compu, para las pruebas
    try:
        donde = jclass("com.chaquo.python.Python").getPlatform().getApplication()
        jclass("app.hilights.Volver").programar(donde, _espera(app.proxima_vuelta(), datetime.datetime.now()))
    except Exception:
        logging.getLogger("hilights").exception("No se pudo agendar la vuelta")


def volver():
    """Lo llama Volver.java cuando Android despierta la app."""
    if _app is not None and getattr(_app, "volver_pendientes", None):
        _app.volver_pendientes()
        _agendar(_app)


def _pedir(metodo, ruta, datos=None):
    """Un pedido al servidor desde adentro, con los mismos controles que la pantalla."""
    r = getattr(_app.test_client(), metodo)(ruta, json=datos, headers={"X-Token": _app.config["TOKEN"]})
    return r.status_code, r.get_json(silent=True) or {}


def _color(estado):
    # Igual que colorDeEstado en web/app.js
    if not estado.get("encendida"):
        rgb = (74, 74, 79)
    elif estado.get("modo") == "blanco":
        t = estado["temperatura"] / 100
        rgb = [round(a + (b - a) * t) for a, b in zip((255, 186, 104), (214, 228, 255))]
    else:
        rgb = estado["color"]
    return rgb[0] << 16 | rgb[1] << 8 | rgb[2]


def moods():
    """Para el widget y el botón: [{nombre, colores}] en JSON. Sin claves ni datos de las luces."""
    codigo, r = _pedir("get", "/api/moods")
    if codigo != 200:
        raise RuntimeError("No se pudieron leer los moods")
    return json.dumps([{"nombre": m["nombre"], "colores": list(dict.fromkeys(map(_color, m["luces"].values())))}
                       for m in r["moods"]])


def aplicar(nombre):
    """Aplica un mood. Devuelve "" si salió bien, o qué falló."""
    codigo, r = _pedir("post", "/api/moods/aplicar", {"nombre": nombre})
    if codigo == 404:
        return "Ese mood ya no existe"
    if codigo != 200:
        return r.get("error") or "No se pudo aplicar"
    return "Falló: " + ", ".join(r["fallas"]) if r["fallas"] else ""


# ---------- traer las luces de la compu (pasar_al_celular.py) ----------

def _valido(datos):
    """Los archivos conocidos y con la forma esperada; cualquier otra cosa se rechaza."""
    if not isinstance(datos, dict) or datos.get("version") != 1 or not isinstance(datos.get("archivos"), dict):
        return None
    a = datos["archivos"]
    formas = {"devices.json": list, "config_local.json": dict, "moods.json": dict, "grupos.json": dict, "tuya_nube.json": dict,
              "vinculo.json": dict, "luces.json": dict, "luces_tuya.json": dict, "magic_nube.json": dict}
    if not {"devices.json", "luces.json"} & set(a) or any(k not in formas or not isinstance(v, formas[k]) for k, v in a.items()):
        return None
    return a


def traer(carpeta, direccion, clave):
    """Baja los datos, los descifra y los guarda en la carpeta privada. Devuelve "" o qué falló."""
    import http.client
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    m = re.fullmatch(r"http://(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})(/[A-Za-z0-9_-]{8,40})", direccion or "")
    try:
        if not m or not ipaddress.ip_address(m[1]).is_private:
            raise ValueError
        llave = base64.urlsafe_b64decode(clave + "=" * (-len(clave) % 4))
        if len(llave) != 32:
            raise ValueError
    except (TypeError, ValueError):
        return "Ese código no es de Hi-lights. Escaneá el QR de la compu de nuevo."

    def pedir(metodo, resto):
        c = http.client.HTTPConnection(m[1], int(m[2]), timeout=10)  # directo: sin proxy ni redirecciones
        try:
            c.request(metodo, m[3] + resto)
            r = c.getresponse()
            return r.status, r.read(2_000_000)
        finally:
            c.close()

    try:
        codigo, cifrado = pedir("GET", "/datos")
    except (OSError, http.client.HTTPException):
        return "No encuentro la compu. Fijate que el celular esté en la wifi de casa."
    if codigo != 200:
        return "Ese QR ya se usó o venció. Abrí uno nuevo en la compu."
    try:
        archivos = _valido(json.loads(AESGCM(llave).decrypt(cifrado[:12], cifrado[12:], b"hi-lights 1")))
    except (InvalidTag, ValueError):
        archivos = None
    if archivos is None:
        return "No se pudieron leer los datos. Abrí un QR nuevo en la compu."
    datos, nube = _datos(carpeta), os.path.join(carpeta, "LucesWifi")
    try:
        os.makedirs(datos, exist_ok=True)
        os.makedirs(nube, exist_ok=True)
        # La lista de luces al final: es la que dice que está todo
        for nombre in sorted(archivos, key=lambda n: n in ("devices.json", "luces.json")):
            ruta = os.path.join(nube if nombre in ("tuya_nube.json", "vinculo.json", "magic_nube.json") else datos, nombre)
            if "vinculo.json" in archivos and nombre in ("moods.json", "grupos.json") and os.path.exists(ruta):
                continue  # los del celular no se pisan: el vínculo los junta con los de la compu
            with open(ruta + ".tmp", "w", encoding="utf-8") as f:
                json.dump(archivos[nombre], f, ensure_ascii=False, indent=2)
            os.replace(ruta + ".tmp", ruta)
    except OSError:
        return "No se pudieron guardar los datos en el celular."
    try:
        pedir("POST", "/listo")  # la compu cierra el QR
    except (OSError, http.client.HTTPException):
        pass  # ya está todo guardado: el QR vence solo
    return ""


def revisar():
    """Para la prueba: si cargan las librerías que van a hacer falta con las luces reales."""
    salida = []
    for nombre in ("flux_led", "tinytuya", "cryptography"):
        try:
            __import__(nombre)
            salida.append(f"{nombre}: bien")
        except Exception as e:
            salida.append(f"{nombre}: {type(e).__name__}: {e}")
    return "\n".join(salida)
