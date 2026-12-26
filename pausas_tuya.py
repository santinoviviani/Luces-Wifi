"""Planes de sueño y despertar y horarios simples de las Tuya apagados «solo esta vez»:
cuándo los reactiva la app.

Archivo: %APPDATA%\\LucesWifi\\pausas_tuya.json (fuera del repo). Sin claves, IDs ni IPs:
de cada pausa guarda el nombre de la luz, el dato (sueno, despertar u horario), el contenido
(plan: sus bytes sin el de activado; horario: una huella de hora, días, acción y nombre,
de horarios_tuya.contenido), para reconocerlo sin su número ni su ID, y la hora de vuelta.
Lo apagado está en la nube; acá solo queda lo pendiente.
"""
import datetime, json, os, re, tempfile, threading, uuid

VERSION = 1
NOMBRE = "pausas_tuya.json"
_CANDADO = threading.Lock()


def ruta_por_defecto():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "LucesWifi", NOMBRE)


class PausasIlegibles(Exception):
    """El archivo existe pero no se puede usar. Nunca se pisa: hay que revisarlo a mano."""


def _valida(e):
    if not isinstance(e, dict):
        return False
    if not all(isinstance(e.get(k), str) and e.get(k) for k in ("id", "luz", "dato", "contenido", "vuelve")):
        return False
    if e["dato"] not in ("sueno", "despertar", "horario", "comida") or not re.fullmatch(r"(?:[0-9A-F]{2}){10,11}", e["contenido"]):
        return False
    try:
        datetime.datetime.fromisoformat(e["vuelve"])
    except ValueError:
        return False
    return e.get("fallo") is None or isinstance(e.get("fallo"), str)


def leer(ruta):
    """La lista de pausas ([] si el archivo no existe). Dañado: PausasIlegibles."""
    if not os.path.exists(ruta):
        return []
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        raise PausasIlegibles("no es un archivo válido (dañado o no se puede leer)")
    if not isinstance(datos, dict) or datos.get("version") != VERSION or not isinstance(datos.get("pausas"), list):
        raise PausasIlegibles("tiene un formato que esta app no conoce")
    for k, e in enumerate(datos["pausas"], start=1):
        if not _valida(e):
            raise PausasIlegibles(f"la pausa número {k} está dañada")
    return datos["pausas"]


def _escribir(ruta, lista):
    carpeta = os.path.dirname(ruta)
    os.makedirs(carpeta, exist_ok=True)
    fd, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "pausas": lista}, f, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)  # nunca queda un archivo a medias
    except BaseException:
        try:
            os.remove(temporal)
        except OSError:
            pass
        raise


def agregar(ruta, luz, dato, contenido, vuelve):
    """Anota una pausa y la devuelve. Si ya había una del mismo plan, la reemplaza."""
    with _CANDADO:
        lista = [e for e in leer(ruta) if not (e["luz"] == luz and e["dato"] == dato and e["contenido"] == contenido)]
        entrada = {"id": uuid.uuid4().hex[:12], "luz": luz, "dato": dato, "contenido": contenido,
                   "vuelve": vuelve.isoformat(timespec="seconds"),
                   "fecha": datetime.datetime.now().isoformat(timespec="seconds"), "fallo": None}
        _escribir(ruta, lista + [entrada])
        return entrada


def quitar(ruta, condicion):
    """Saca las pausas que cumplen `condicion(entrada)`. Devuelve cuántas sacó."""
    with _CANDADO:
        lista = leer(ruta)
        nueva = [e for e in lista if not condicion(e)]
        if len(nueva) != len(lista):
            _escribir(ruta, nueva)
        return len(lista) - len(nueva)


def actualizar(ruta, id_, campos):
    """Cambia campos de una pausa. True si estaba."""
    with _CANDADO:
        lista = leer(ruta)
        for e in lista:
            if e["id"] == id_:
                e.update(campos)
                _escribir(ruta, lista)
                return True
        return False


def renombrar(ruta, de, a):
    """Una luz cambió de nombre."""
    with _CANDADO:
        lista = leer(ruta)
        suyas = [e for e in lista if e["luz"] == de]
        for e in suyas:
            e["luz"] = a
        if suyas:
            _escribir(ruta, lista)
