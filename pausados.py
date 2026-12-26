"""Horarios pausados: una copia exacta guardada en la app mientras no están en la luz.

La Magic Home no tiene forma de pausar un horario (flux_led borra los inactivos al
escribir), así que pausar = guardar acá los bytes crudos y quitarlo de la luz.
Archivo: %APPDATA%\\LucesWifi\\horarios_pausados.json (fuera del repo). No guarda IPs ni claves.

Pensado también para Tuya: cada entrada dice su plataforma. Allá la nube tiene su
propio activado/desactivado; este archivo guardaría solo una copia de referencia.
"""
import datetime, json, os, tempfile, threading, uuid

VERSION = 1
NOMBRE = "horarios_pausados.json"
_CANDADO = threading.Lock()  # varias luces pueden pausar a la vez: el archivo es uno


def ruta_por_defecto():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "LucesWifi", NOMBRE)


class PausadosIlegibles(Exception):
    """El archivo existe pero no se puede usar. Nunca se pisa: hay que revisarlo a mano."""


def _valida(e):
    if not isinstance(e, dict):
        return False
    if not all(isinstance(e.get(k), str) and e.get(k) for k in ("id", "plataforma", "luz", "crudo")):
        return False
    try:
        crudo = bytes.fromhex(e["crudo"])
    except ValueError:
        return False
    if e.get("largo") not in (14, 15) or len(crudo) != e["largo"]:
        return False
    if e.get("tipo", "normal") not in ("normal", "una_vez"):
        return False
    if e.get("tipo") == "una_vez":
        # "Solo esta vez": cuándo vuelve (hora de la compu) y, en la forma B, cómo quedó en la luz
        if e.get("forma") not in ("A", "B") or not isinstance(e.get("hasta_pc"), str):
            return False
        try:
            datetime.datetime.fromisoformat(e["hasta_pc"])
        except ValueError:
            return False
        if e["forma"] == "B":
            try:
                en_luz = bytes.fromhex(e.get("crudo_en_luz") or "")
            except ValueError:
                return False
            if len(en_luz) != e["largo"]:
                return False
    return True


def leer(ruta):
    """Devuelve ("ok", lista), ("falta", []) si el archivo no existe.

    Si existe y está dañado, tira PausadosIlegibles con el motivo.
    """
    if not os.path.exists(ruta):
        return "falta", []
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        raise PausadosIlegibles("no es un archivo válido (dañado o no se puede leer)")
    if not isinstance(datos, dict) or datos.get("version") != VERSION:
        raise PausadosIlegibles("tiene un formato que esta app no conoce")
    lista = datos.get("pausados")
    if not isinstance(lista, list):
        raise PausadosIlegibles("no tiene la lista de pausados")
    for k, e in enumerate(lista, start=1):
        if not _valida(e):
            raise PausadosIlegibles(f"el pausado número {k} está dañado")
    return "ok", lista


def _escribir(ruta, lista):
    carpeta = os.path.dirname(ruta)
    os.makedirs(carpeta, exist_ok=True)
    fd, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "pausados": lista}, f, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)  # nunca queda un archivo a medias
    except BaseException:
        try:
            os.remove(temporal)
        except OSError:
            pass
        raise


def de_luz(ruta, luz):
    """Los pausados de una luz: ("ok" | "falta", lista). PausadosIlegibles si está dañado."""
    estado, lista = leer(ruta)
    return estado, [e for e in lista if e["luz"] == luz]


def agregar(ruta, plataforma, luz, crudo, lugar, respaldo, extra=None):
    """Anota un horario pausado y devuelve su entrada. Si el archivo está dañado no lo pisa.

    `extra`: campos de "Solo esta vez" (tipo, forma, hasta_pc, proximo, crudo_en_luz...).
    """
    with _CANDADO:
        _, lista = leer(ruta)
        entrada = {"id": uuid.uuid4().hex[:12], "plataforma": plataforma, "luz": luz,
                   "largo": len(crudo), "crudo": bytes(crudo).hex().upper(), "lugar": lugar,
                   "fecha": datetime.datetime.now().isoformat(timespec="seconds"),
                   "respaldo": respaldo, "tipo": "normal", **(extra or {})}
        _escribir(ruta, lista + [entrada])
        return entrada


def quitar(ruta, id_):
    """Saca un pausado (al reactivarlo, o si la pausa no llegó a la luz). True si estaba."""
    with _CANDADO:
        _, lista = leer(ruta)
        nueva = [e for e in lista if e["id"] != id_]
        if len(nueva) == len(lista):
            return False
        _escribir(ruta, nueva)
        return True


def actualizar(ruta, id_, campos):
    """Cambia campos de un pausado (por ejemplo la huella de la luz después de verificar)."""
    with _CANDADO:
        _, lista = leer(ruta)
        for e in lista:
            if e["id"] == id_:
                e.update(campos)
                _escribir(ruta, lista)
                return True
        return False


def renombrar(ruta, de, a):
    """Una luz cambió de nombre."""
    with _CANDADO:
        _, lista = leer(ruta)
        suyos = [e for e in lista if e["luz"] == de]
        for e in suyos:
            e["luz"] = a
        if suyos:
            _escribir(ruta, lista)


def buscar(ruta, luz, id_):
    _, lista = leer(ruta)
    for e in lista:
        if e["id"] == id_ and e["luz"] == luz:
            return e
    return None
