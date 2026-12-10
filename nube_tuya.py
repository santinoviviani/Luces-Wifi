"""Lee los horarios de las luces Tuya por la nube (solo lectura).

- Claves: %APPDATA%\\LucesWifi\\tuya_nube.json (modelo: tuya_nube.example.json), pasadas
  explícitamente a tinytuya.Cloud. Si faltan, se frena: nunca usa un tinytuya.json.
- Un solo pedido: GET /v2.0/cloud/timer/device/{id}. No escribe nada.
- Los pedidos de tinytuya no tienen tiempo límite: acá se les pone uno (TIEMPO_LIMITE),
  así una red colgada no deja tomado el candado de la luz.
- Los errores son ErrorNube con textos fijos para la pantalla: sin claves, IDs ni URLs.
"""
import json
import os
import sys
import threading

from horarios_tuya import ErrorNube

REGIONES = ("us", "us-e", "eu", "eu-w", "in", "sg", "cn")  # las que entiende tinytuya
TIEMPO_LIMITE = 10  # segundos por pedido a la nube

CODIGOS_PERMISO = {1106, 28841101, 28841102, 28841105, 28841106}
CODIGOS_CLAVES = {1004, 1005, 1010, 1011, 1012}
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
        return ErrorNube("Sin permisos para leer los horarios en la nube: revisá Device Timer e IoT Core en la "
                         "plataforma de Tuya y que la cuenta de SmartLife esté vinculada" + detalle + ".", "permisos")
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


def leer_horarios(id_dispositivo, ruta=None):
    """El "result" crudo de la nube para este dispositivo. Errores: ErrorNube."""
    claves = leer_claves(ruta)
    secretos = (claves[1], claves[2], id_dispositivo)
    with _candado:
        cliente = _cliente(claves)
        try:
            r = cliente.cloudrequest(f"/v2.0/cloud/timer/device/{id_dispositivo}")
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
