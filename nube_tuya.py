"""Habla con la nube de Tuya: lee horarios y estado, y manda un dato (planes de sueño y despertar).

- Claves: %APPDATA%\\LucesWifi\\tuya_nube.json (modelo: tuya_nube.example.json), pasadas
  explícitamente a tinytuya.Cloud. Si faltan, se frena: nunca usa un tinytuya.json.
- Lee: GET /v2.0/cloud/timer/device/{id} (horarios) y GET /v1.0/devices/{id}/status
  (estado, para los planes de sueño y despertar).
- Escribe solo con mandar_dato: POST /v1.0/iot-03/devices/{id}/commands, una vez, sin
  reintentar. Lo usa el servidor después de sus resguardos (releer, comparar, respaldo).
- Horarios simples (Device Timer), cada uno un pedido, una vez, sin reintentar: crear_horario
  (POST), editar_horario (PUT, el horario completo: según la prueba real, editar lo
  reactiva), estado_horario (PUT .../state) y borrar_horario (DELETE .../batch con UN
  timer_id, en la consulta y en el cuerpo). Los usa el servidor después de sus resguardos.
- Luces fuera de casa: leer_luz, rangos_de_luz y mandar_luz. Las usa luces_lib.py cuando no
  llega a la luz por la wifi. Repetir una de estas órdenes no cambia nada (dejan un estado).
- Comedero: listar_dispositivos, esta_conectado y leer_propiedades leen; dar_de_comer manda
  manual_feed una vez, sin reintentar. Los usa comedero.py, después de sus resguardos.
- BLOQUEADO siempre (controlar_pedido, lo usan la app y los scripts): DELETE
  /v2.0/cloud/timer/device/{id} sin /batch, que según la documentación de Tuya borra TODOS
  los horarios de la luz; y un DELETE .../batch sin timer_ids.
- Los pedidos de tinytuya no tienen tiempo límite: acá se les pone uno (TIEMPO_LIMITE),
  así una red colgada no deja tomado el candado de la luz.
- Los errores son ErrorNube con textos fijos para la pantalla: sin claves, IDs ni URLs.
"""
import json
import os
import re
import sys
import threading

from horarios_tuya import ErrorNube

REGIONES = ("us", "us-e", "eu", "eu-w", "in", "sg", "cn")  # las que entiende tinytuya
TIEMPO_LIMITE = 10  # segundos por pedido a la nube

CODIGOS_PERMISO = {1106, 28841101, 28841102, 28841105, 28841106}
CODIGOS_CLAVES = {1004, 1005, 1010, 1011, 1012}
CODIGO_DESCONECTADO = 2001
PALABRAS_PERMISO = ("permission", "not subscribed", "not authorized", "no permissions", "unauthorized")
PALABRAS_CLAVES = ("sign invalid", "token invalid", "clientid", "client id", "secret", "token expired")

_candado = threading.Lock()
_nube = {"claves": None, "cliente": None}


def ruta_claves():
    return os.path.join(os.environ.get("APPDATA", ""), "LucesWifi", "tuya_nube.json")


def leer_claves(ruta=None):
    ruta = ruta or ruta_claves()
    if not os.path.isfile(ruta):
        raise ErrorNube("Faltan las claves de la nube de Tuya (tuya_nube.json en %APPDATA%\\LucesWifi).", "config")
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        raise ErrorNube("No se pudo leer tuya_nube.json (¿está bien escrito?).", "config")
    if not isinstance(datos, dict):
        raise ErrorNube("tuya_nube.json no tiene el formato esperado.", "config")
    region = str(datos.get("region") or "").strip().lower()
    access_id = str(datos.get("access_id") or "").strip()
    access_secret = str(datos.get("access_secret") or "").strip()
    if region not in REGIONES:
        raise ErrorNube("En tuya_nube.json, «region» no es una región válida.", "config")
    if not access_id or not access_secret or set(access_id.lower()) == {"x"} or set(access_secret.lower()) == {"x"}:
        raise ErrorNube("En tuya_nube.json faltan access_id o access_secret (o tienen el valor de ejemplo).", "config")
    return region, access_id, access_secret


class _RequestsConLimite:
    """Lo mismo que el módulo requests, pero cada pedido con tiempo límite."""

    def __init__(self, requests):
        self._r = requests

    def __getattr__(self, nombre):
        return getattr(self._r, nombre)

    def _con_limite(self, funcion):
        def llamar(*a, **k):
            k.setdefault("timeout", TIEMPO_LIMITE)
            return funcion(*a, **k)
        return llamar

    def get(self, *a, **k):
        return self._con_limite(self._r.get)(*a, **k)

    def post(self, *a, **k):
        return self._con_limite(self._r.post)(*a, **k)

    def request(self, *a, **k):
        return self._con_limite(self._r.request)(*a, **k)


def _poner_tiempo_limite():
    import tinytuya  # noqa: F401  (carga tinytuya.Cloud)
    modulo = sys.modules.get("tinytuya.Cloud")
    if modulo is not None and not isinstance(getattr(modulo, "requests", None), _RequestsConLimite):
        modulo.requests = _RequestsConLimite(modulo.requests)


def _tapar(texto, secretos):
    texto = str(texto or "")
    for s in secretos:
        if s:
            texto = texto.replace(s, "…")
    return texto


def _error_de_tuya(codigo, mensaje, secretos):
    mensaje = _tapar(mensaje, secretos)
    m = mensaje.lower()
    detalle = f" (código {codigo}: {mensaje})" if codigo is not None else (f" ({mensaje})" if mensaje else "")
    if codigo in CODIGOS_CLAVES or any(p in m for p in PALABRAS_CLAVES):
        return ErrorNube("La nube de Tuya rechazó las claves o la región de tuya_nube.json" + detalle + ".", "config")
    if codigo in CODIGOS_PERMISO or any(p in m for p in PALABRAS_PERMISO):
        return ErrorNube("Sin permisos para los horarios en la nube: revisá Device Timer e IoT Core en la "
                         "plataforma de Tuya y que la cuenta de SmartLife esté vinculada" + detalle + ".", "permisos")
    if codigo == CODIGO_DESCONECTADO or "offline" in m:
        return ErrorNube("El aparato no está conectado a internet.", "desconectado")
    return ErrorNube("La nube de Tuya respondió con un error" + detalle + ".", "otro")


def _cliente(claves):
    """La conexión (con su token) se guarda mientras la app está abierta y las claves no cambian."""
    if _nube["cliente"] is not None and _nube["claves"] == claves:
        return _nube["cliente"]
    _poner_tiempo_limite()
    import tinytuya
    region, access_id, access_secret = claves
    try:
        cliente = tinytuya.Cloud(apiRegion=region, apiKey=access_id, apiSecret=access_secret,
                                 configFile=os.devnull)
    except Exception:
        raise ErrorNube("Sin conexión con la nube de Tuya (no hay internet o tardó demasiado).", "conexion")
    if not cliente.token:
        error = cliente.error if isinstance(cliente.error, dict) else {}
        raise _error_de_tuya(None, error.get("Payload") or "no se pudo obtener el permiso de acceso",
                             (access_id, access_secret))
    _nube.update(claves=claves, cliente=cliente)
    return cliente


_HORARIOS_DE_LA_LUZ = re.compile(r"^/?v2\.0/cloud/timer/device/[^/?]+/?(?:\?.*)?$")
_BORRAR_VARIOS = re.compile(r"^/?v2\.0/cloud/timer/device/[^/?]+/batch/?(?:\?.*)?$")


def controlar_pedido(url, action=None, query=None):
    """Frena los pedidos que nunca se hacen. Errores: ErrorNube tipo "bloqueado".

    - DELETE /v2.0/cloud/timer/device/{id} (sin /batch): borra TODOS los horarios de la luz.
    - DELETE .../batch sin timer_ids en la consulta: no se sabe qué borraría."""
    accion = str(action or "GET").upper()
    url = str(url or "")
    if accion != "DELETE":
        return
    if _HORARIOS_DE_LA_LUZ.match(url):
        raise ErrorNube("Pedido bloqueado: borraría todos los horarios de la luz.", "bloqueado")
    if _BORRAR_VARIOS.match(url):
        ids = query.get("timer_ids") if isinstance(query, dict) else None
        if "timer_ids=" in url:
            ids = url.split("timer_ids=", 1)[1].split("&", 1)[0]
        if not ids or not str(ids).strip(", "):
            raise ErrorNube("Pedido bloqueado: borrar horarios sin decir cuáles.", "bloqueado")
    elif "/cloud/timer" in url:
        raise ErrorNube("Pedido bloqueado: ese borrado de horarios no está permitido.", "bloqueado")


def pedir_con(claves, url, query=None, secreto=""):
    """Un GET con unas claves que todavía no están guardadas (luces_tuya.py). Solo lee."""
    return _pedir(url, secreto, claves=claves, **({"query": query} if query else {}))


def guardar_claves(claves, ruta=None):
    """Escribe tuya_nube.json. Si ya había uno distinto, antes lo copia al lado."""
    ruta = ruta or ruta_claves()
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    if os.path.exists(ruta):
        import datetime
        import shutil
        shutil.copy2(ruta, os.path.join(os.path.dirname(ruta), f"tuya_nube_antes_{datetime.datetime.now():%Y-%m-%d_%H-%M-%S}.json"))
    with open(ruta + ".tmp", "w", encoding="utf-8") as f:
        json.dump(dict(zip(("region", "access_id", "access_secret"), claves)), f, indent=2)
    os.replace(ruta + ".tmp", ruta)


def _pedir(url, id_dispositivo, ruta=None, claves=None, **pedido):
    """Un pedido a la nube → "result". Errores: ErrorNube (sin claves, IDs ni URLs).
    `pedido`: action y post, solo para mandar_dato (por defecto, GET)."""
    controlar_pedido(url, pedido.get("action"), pedido.get("query"))  # antes de todo
    claves = claves or leer_claves(ruta)
    secretos = (claves[1], claves[2], id_dispositivo)
    with _candado:
        cliente = _cliente(claves)
        try:
            r = cliente.cloudrequest(url, **pedido)
        except Exception:
            _nube.update(cliente=None)
            raise ErrorNube("Sin conexión con la nube de Tuya (no hay internet o tardó demasiado).", "conexion")
    if not isinstance(r, dict) or ("Error" in r and "success" not in r):
        _nube.update(cliente=None)  # la próxima vez, conexión nueva
        raise ErrorNube("Sin conexión con la nube de Tuya (no hay internet o tardó demasiado).", "conexion")
    if r.get("success") is not True:
        error = _error_de_tuya(r.get("code"), r.get("msg"), secretos)
        if error.tipo == "config":
            _nube.update(cliente=None)
        raise error
    return r.get("result")


def leer_horarios(id_dispositivo, ruta=None):
    """El "result" crudo de la nube con los horarios de este dispositivo. Errores: ErrorNube."""
    return _pedir(f"/v2.0/cloud/timer/device/{id_dispositivo}", id_dispositivo, ruta)


def leer_estado(id_dispositivo, ruta=None):
    """El estado del dispositivo en la nube: {código: valor}. Solo lee. Errores: ErrorNube."""
    resultado = _pedir(f"/v1.0/devices/{id_dispositivo}/status", id_dispositivo, ruta)
    if not isinstance(resultado, list):
        raise ErrorNube("La nube respondió el estado con un formato que la app no conoce.", "formato")
    return {s.get("code"): s.get("value") for s in resultado if isinstance(s, dict) and s.get("code")}


def _horarios(id_dispositivo, resto=""):
    return f"/v2.0/cloud/timer/device/{id_dispositivo}{resto}"


def crear_horario(id_dispositivo, cuerpo, ruta=None):
    """Crea un horario simple (la nube lo crea activo). Devuelve el "result" (puede traer el ID)."""
    return _pedir(_horarios(id_dispositivo), id_dispositivo, ruta, action="POST", post=dict(cuerpo))


def editar_horario(id_dispositivo, cuerpo, ruta=None):
    """Reemplaza un horario: el cuerpo lleva timer_id y TODOS los campos. Lo deja activo."""
    if not cuerpo.get("timer_id"):
        raise ErrorNube("Pedido bloqueado: editar un horario sin decir cuál.", "bloqueado")
    _pedir(_horarios(id_dispositivo), id_dispositivo, ruta, action="PUT", post=dict(cuerpo))


def estado_horario(id_dispositivo, timer_id, activo, ruta=None):
    """Prende (activo=True) o apaga un horario."""
    if not timer_id or not isinstance(activo, bool):
        raise ErrorNube("Pedido bloqueado: prender o apagar un horario sin decir cuál.", "bloqueado")
    _pedir(_horarios(id_dispositivo, "/state"), id_dispositivo, ruta, action="PUT",
           post={"timer_id": str(timer_id), "enable": activo})


def borrar_horario(id_dispositivo, timer_id, ruta=None):
    """Borra UN horario (nunca «borrar todos»: controlar_pedido lo bloquea)."""
    timer_id = str(timer_id or "")
    if not timer_id or "," in timer_id:
        raise ErrorNube("Pedido bloqueado: se borra un solo horario, y hay que decir cuál.", "bloqueado")
    _pedir(_horarios(id_dispositivo, "/batch"), id_dispositivo, ruta, action="DELETE",
           post={"timer_ids": timer_id}, query={"timer_ids": timer_id})


def mandar_dato(id_dispositivo, codigo, valor, ruta=None):
    """Manda un dato Raw (bytes) a la luz por la nube, una sola vez. Errores: ErrorNube.

    Un error "conexion" quiere decir que no se sabe si llegó: hay que releer para ver."""
    import base64
    comando = {"commands": [{"code": codigo, "value": base64.b64encode(bytes(valor)).decode()}]}
    _pedir(f"/v1.0/iot-03/devices/{id_dispositivo}/commands", id_dispositivo, ruta,
           action="POST", post=comando)


# ---------- Las luces, fuera de casa ----------

def leer_luz(id_dispositivo, ruta=None):
    """El estado de una luz que está conectada: {código: valor}. Solo lee, en un pedido.
    Desconectada, la nube repite lo último que supo: ahí es ErrorNube "desconectado"."""
    r = _pedir(f"/v1.0/devices/{id_dispositivo}", id_dispositivo, ruta)
    if not isinstance(r, dict) or not isinstance(r.get("status"), list):
        raise ErrorNube("La nube respondió el estado con un formato que la app no conoce.", "formato")
    if r.get("online") is not True:
        raise ErrorNube("El aparato no está conectado a internet.", "desconectado")
    return {s["code"]: s.get("value") for s in r["status"] if isinstance(s, dict) and s.get("code")}


def rangos_de_luz(id_dispositivo, ruta=None):
    """{código: sus límites} de lo que acepta la luz. Solo lee."""
    r = _pedir(f"/v1.0/iot-03/devices/{id_dispositivo}/functions", id_dispositivo, ruta)
    rangos = {}
    for f in (r.get("functions") if isinstance(r, dict) else None) or []:
        try:
            v = json.loads(f["values"])
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(v, dict):
            rangos[f.get("code")] = v
    return rangos


def mandar_luz(id_dispositivo, valores, ruta=None):
    """Manda {código: valor} a una luz, todo junto."""
    _pedir(f"/v1.0/iot-03/devices/{id_dispositivo}/commands", id_dispositivo, ruta, action="POST",
           post={"commands": [{"code": c, "value": v} for c, v in valores.items()]})


# ---------- El comedero ----------

def listar_dispositivos(ruta=None):
    """[{id, nombre, categoria}] de la cuenta. Solo lee; lo demás que manda la nube se descarta."""
    lista, query = [], {"size": "50"}
    for _ in range(10):  # páginas
        r = _pedir("/v1.0/iot-01/associated-users/devices", "", ruta, query=dict(query))
        r = r if isinstance(r, dict) else {}
        lista += [{"id": d["id"], "nombre": str(d.get("name") or ""), "categoria": d.get("category")}
                  for d in r.get("devices") or [] if isinstance(d, dict) and d.get("id")]
        if not r.get("has_more") or not r.get("last_row_key"):
            break
        query["last_row_key"] = r["last_row_key"]
    return lista


def esta_conectado(id_dispositivo, ruta=None):
    r = _pedir(f"/v1.0/devices/{id_dispositivo}", id_dispositivo, ruta)
    return isinstance(r, dict) and r.get("online") is True


def leer_propiedades(id_dispositivo, ruta=None):
    """({código: valor}, {código: cuándo lo informó, en milisegundos}). Solo lee."""
    r = _pedir(f"/v2.0/cloud/thing/{id_dispositivo}/shadow/properties", id_dispositivo, ruta)
    lista = r.get("properties") if isinstance(r, dict) else None
    if not isinstance(lista, list):
        raise ErrorNube("La nube respondió el estado con un formato que la app no conoce.", "formato")
    lista = [p for p in lista if isinstance(p, dict) and p.get("code")]
    return {p["code"]: p.get("value") for p in lista}, {p["code"]: p.get("time") for p in lista}


def dar_de_comer(id_dispositivo, porciones, ruta=None):
    """Sirve esas porciones, una sola vez, sin reintentar. "conexion": no se sabe si llegó."""
    if type(porciones) is not int or not 1 <= porciones <= 12:
        raise ValueError("Porciones no válidas.")
    _pedir(f"/v1.0/iot-03/devices/{id_dispositivo}/commands", id_dispositivo, ruta,
           action="POST", post={"commands": [{"code": "manual_feed", "value": porciones}]})
