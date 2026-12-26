"""La nube de Magic Home, para manejar esas luces fuera de casa.

No tiene documentación oficial: sigue lo que hace la librería python-magichue (MIT), sin usarla. Puede
dejar de andar si Magic Home la cambia. Las órdenes son los mismos bytes que van por la wifi.

En %APPDATA%\\LucesWifi\\magic_nube.json (privado: no abrir) quedan el permiso de la cuenta y qué aparato
es cada luz. La contraseña no se guarda; viaja como MD5 dentro de HTTPS, que es como la pide Magic Home.
"""
import hashlib
import json
import os
import re
import secrets
import string
import threading
import time

import lista_luces

BASE = "https://wifij01us.magichue.net/app"
CANDADO = threading.Lock()
_probado = {}  # cuándo se probó por última vez un permiso vencido


class ErrorMagic(Exception):
    """tipo: "permiso" (hay que entrar de nuevo), "conexion", "desconectada" u "otro". El texto va a la pantalla."""

    def __init__(self, texto, tipo="otro", codigo=None):
        super().__init__(texto)
        self.tipo, self.codigo = tipo, codigo


VENCIDO = "Entrá de nuevo a Magic Home, desde Mis luces."


def ruta():
    return os.path.join(os.environ.get("APPDATA", ""), "LucesWifi", "magic_nube.json")


def leer_datos():
    """{"version", "permiso", "luces": {id de la ficha: aparato}, "vencido"?}, o None si no se usa."""
    try:
        with open(ruta(), encoding="utf-8") as f:
            d = json.load(f)
        if d["version"] == 1 and isinstance(d["permiso"], str) and d["permiso"] and isinstance(d["luces"], dict):
            return d
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def como_esta(ficha):
    """"no", "si" o "vencido": ¿esa luz se maneja también fuera de casa?"""
    d = leer_datos()
    if not d or ficha not in d["luces"]:
        return "no"
    return "vencido" if d.get("vencido") else "si"


def _marcar(permiso, vencido):
    with CANDADO:
        d = leer_datos()
        if d and d["permiso"] == permiso and bool(d.get("vencido")) != vencido:
            d["vencido"] = vencido
            try:
                lista_luces.guardar_json(ruta(), d)
            except OSError:
                pass


def pedir(camino, cuerpo=None, permiso=None):
    import requests
    try:
        r = requests.request("GET" if cuerpo is None else "POST", BASE + camino, json=cuerpo, timeout=(5, 10), allow_redirects=False,
                             headers={"User-Agent": "Hi-lights", **({"token": permiso} if permiso else {})})
    except (requests.RequestException, OSError):
        raise ErrorMagic("No hay conexión con la nube de Magic Home.", "conexion") from None
    if r.status_code != 200:
        raise ErrorMagic(f"La nube de Magic Home contestó con el error {r.status_code}.", "otro", "rechazo" if r.status_code in (401, 403) else None)
    try:
        d = json.loads(r.text.strip().rstrip("."))  # a veces termina con un punto
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise ErrorMagic("La nube de Magic Home contestó algo que la app no conoce.")
    if d.get("code") != 0:
        codigo = d["code"] if isinstance(d.get("code"), int) else "?"
        raise ErrorMagic(f"La nube de Magic Home no aceptó el pedido (código {codigo}).", "otro", "rechazo")
    return d


def aparatos(permiso):
    lista = pedir("/getMyBindDevicesAndState/MagicHue", permiso=permiso).get("data")
    return [a for a in lista if isinstance(a, dict) and a.get("macAddress")] if isinstance(lista, list) else []


def _mac(texto):
    return re.sub("[^0-9A-F]", "", str(texto or "").upper())


def entrar(mail, contrasena, fichas):
    """Entra a la cuenta y anota qué aparato es cada una de `fichas` ([{id, mac, ip}]). Devuelve las que encontró."""
    letras = string.ascii_uppercase + string.digits
    try:
        permiso = pedir("/login/MagicHue", {"userID": mail, "password": hashlib.md5(contrasena.encode()).hexdigest(),
                                            "clientID": "".join(secrets.choice(letras) for _ in range(32))}).get("token")
    except ErrorMagic as e:
        if e.codigo == "rechazo":
            raise ErrorMagic("Magic Home no aceptó el mail o la contraseña.") from None
        raise
    if not isinstance(permiso, str) or not permiso:
        raise ErrorMagic("Magic Home no dio el permiso que la app esperaba.")
    luces = {}
    for a in aparatos(permiso):
        for f in fichas:
            # Por su identificador; si la app no lo sabe, por su dirección en la wifi. Nunca se adivina
            if _mac(f["mac"]) == _mac(a["macAddress"]) if f.get("mac") else f.get("ip") and f["ip"] == a.get("localIP"):
                luces[f["id"]] = a["macAddress"]
    if luces:
        with CANDADO:
            lista_luces.guardar_json(ruta(), {"version": 1, "permiso": permiso, "luces": luces})
    return set(luces)


def salir(ficha):
    """Esa luz queda solo en casa. Con la última se borra el permiso."""
    with CANDADO:
        d = leer_datos()
        if d is None:
            return
        d["luces"].pop(ficha, None)
        if d["luces"]:
            lista_luces.guardar_json(ruta(), d)
        else:
            os.remove(ruta())


def _con_permiso(ficha, camino, cuerpo):
    d = leer_datos()
    if not d or ficha not in d["luces"]:
        raise ErrorMagic("Solo en casa", "otro")
    if d.get("vencido"):  # se prueba de vez en cuando, por si era la nube
        if time.monotonic() - _probado.get(d["permiso"], -60) < 60:
            raise ErrorMagic(VENCIDO, "permiso")
        _probado[d["permiso"]] = time.monotonic()
    try:
        r = pedir(camino, cuerpo(d["luces"][ficha]), d["permiso"])
    except ErrorMagic as e:
        if e.codigo != "rechazo":
            raise
        # ¿Venció el permiso o es la luz? La lista de la cuenta lo dice
        try:
            suyo = next((a for a in aparatos(d["permiso"]) if a["macAddress"] == d["luces"][ficha]), None)
        except ErrorMagic as otro:
            if otro.codigo != "rechazo":
                raise otro from None
            _marcar(d["permiso"], True)
            raise ErrorMagic(VENCIDO, "permiso") from None
        if suyo is None or suyo.get("isOnline") is False:
            raise ErrorMagic("No responde", "desconectada") from None
        raise
    if d.get("vencido"):
        _marcar(d["permiso"], False)
    return r


def leer(ficha):
    """Los 14 bytes del estado, los mismos que da la luz por la wifi. Solo pregunta."""
    r = _con_permiso(ficha, "/sendRequestCommand/MagicHue",
                     lambda mac: {"hexData": "818a8b96", "macAddress": mac, "responseCount": 14})
    try:
        b = bytes.fromhex(r.get("data"))
    except (TypeError, ValueError):
        b = b""
    if len(b) != 14 or b[0] != 0x81 or sum(b[:13]) & 0xFF != b[13]:
        raise ErrorMagic("No responde", "desconectada")
    return b


def mandar(ficha, mensajes):
    _con_permiso(ficha, "/sendCommandBatch/MagicHue",
                 lambda mac: {"dataCommandItems": [{"hexData": bytes(m).hex(), "macAddress": mac} for m in mensajes]})


# ---------- los bytes, con flux_led y sin conectarse ----------

def _luz(estado):
    from flux_led.base_device import LEDENETDevice
    luz = LEDENETDevice("0.0.0.0")
    luz._set_protocol_from_msg(estado, "LEDENET")
    if not luz.process_state_response(estado):
        raise ErrorMagic("La luz contestó algo que la app no conoce.")
    return luz


def texto(estado):
    """Como lo escribe flux_led: es lo que ya entiende LuzMagic."""
    return str(_luz(estado))


def armar(estado, orden, *niveles):
    """(mensajes, el estado que debería quedar) para una luz que está en `estado`."""
    from flux_led.const import STATE_BLUE, STATE_COOL_WHITE, STATE_GREEN, STATE_RED, STATE_WARM_WHITE
    luz, queda = _luz(estado), bytearray(estado)
    if orden == "color":
        r, g, b = (int(x) for x in niveles)
        mensajes = luz._generate_levels_change({STATE_RED: r, STATE_GREEN: g, STATE_BLUE: b, STATE_WARM_WHITE: None, STATE_COOL_WHITE: None})[0]
        queda[3], queda[6:9] = 0x61, bytes((r, g, b))
        if not luz.requires_turn_on:
            queda[2] = 0x23  # este modelo se prende solo con el color
    else:
        mensajes = [luz._protocol.construct_state_change(orden == "prender")]
        queda[2] = 0x23 if orden == "prender" else 0x24
    queda[13] = sum(queda[:13]) & 0xFF
    return mensajes, bytes(queda)
