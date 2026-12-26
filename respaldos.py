"""Respaldos de los horarios de una luz, antes de cada escritura.

Cada respaldo es un archivo JSON en respaldos_horarios/ (ignorado por git): cómo
estaban los 6 lugares (bytes en hexadecimal y cómo se ven en pantalla), qué se pidió
y qué se esperaba que quedara. No guarda la IP ni claves.
"""
import datetime, json, os, re, tempfile

CARPETA = os.path.join(os.environ.get("HILIGHTS_DATOS") or os.path.dirname(os.path.abspath(__file__)),
                       "respaldos_horarios")
VERSION = 1


def _limpio(texto):
    # Para el nombre del archivo: solo letras, números y guiones
    return re.sub(r"[^A-Za-z0-9-]+", "-", texto).strip("-") or "luz"


def guardar(luz, motivo, datos, carpeta=None):
    """Guarda un respaldo y devuelve el nombre del archivo. Si falla, tira OSError.

    Se escribe en un archivo temporal y recién al final toma su nombre: nunca queda
    un respaldo a medias con el nombre bueno.
    """
    carpeta = carpeta or CARPETA
    os.makedirs(carpeta, exist_ok=True)
    ahora = datetime.datetime.now()
    base = f"{ahora:%Y-%m-%d_%H-%M-%S}_{_limpio(luz)}_{_limpio(motivo)}"
    contenido = {"version": VERSION, "luz": luz, "motivo": motivo,
                 "fecha_pc": ahora.isoformat(timespec="seconds"), **datos}
    fd, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(contenido, f, ensure_ascii=False, indent=2)
        # Dos respaldos en el mismo segundo: el segundo lleva _2, _3… (nunca pisa otro).
        # Cada luz escribe con su candado y el nombre lleva la luz: no hay dos a la vez.
        for n in range(1, 100):
            nombre = base + (f"_{n}" if n > 1 else "") + ".json"
            if not os.path.exists(os.path.join(carpeta, nombre)):
                break
        else:
            raise OSError("Demasiados respaldos con el mismo nombre")
        os.replace(temporal, os.path.join(carpeta, nombre))
    except BaseException:
        try:
            os.remove(temporal)
        except OSError:
            pass
        raise
    return nombre


def a_hex(crudos):
    return [bytes(c).hex().upper() for c in crudos]


class RespaldoInvalido(Exception):
    """El archivo de respaldo no se puede usar (dañado, de otra luz, de otro controlador...)."""


_NOMBRE_VALIDO = re.compile(r"^[A-Za-z0-9_-]+\.json$")


def _ruta(nombre, carpeta):
    # Solo nombres simples de la carpeta de respaldos: nunca rutas que vengan de la pantalla
    if not isinstance(nombre, str) or not _NOMBRE_VALIDO.match(nombre):
        raise RespaldoInvalido("Ese nombre de respaldo no es válido")
    if nombre not in os.listdir(carpeta):
        raise RespaldoInvalido("No existe ese respaldo")
    return os.path.join(carpeta, nombre)


def _cargar(ruta, luz, largo=None):
    """Lee y revisa un respaldo. Devuelve (datos, crudos de 'antes'). Si no sirve, RespaldoInvalido."""
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        raise RespaldoInvalido("El archivo está dañado o no se puede leer")
    if not isinstance(datos, dict) or datos.get("version") != VERSION:
        raise RespaldoInvalido("Tiene un formato que esta app no conoce")
    if datos.get("luz") != luz:
        raise RespaldoInvalido("Es de otra luz")
    largo_archivo = datos.get("largo")
    if largo_archivo not in (14, 15):
        raise RespaldoInvalido("No dice de qué tipo de controlador es")
    if largo is not None and largo_archivo != largo:
        raise RespaldoInvalido("Es de un controlador con otro formato de horarios")
    antes = datos.get("antes")
    if not isinstance(antes, list) or len(antes) != 6:
        raise RespaldoInvalido("No tiene los 6 lugares")
    crudos = []
    for k, texto in enumerate(antes, start=1):
        try:
            crudo = bytes.fromhex(texto) if isinstance(texto, str) else None
        except ValueError:
            crudo = None
        if crudo is None or len(crudo) != largo_archivo:
            raise RespaldoInvalido(f"El lugar {k} está dañado")
        crudos.append(crudo)
    return datos, crudos


def leer(nombre, luz, largo, carpeta=None):
    """Un respaldo de `luz`, revisado. Devuelve (datos, crudos). Si no sirve, RespaldoInvalido."""
    carpeta = carpeta or CARPETA
    if not os.path.isdir(carpeta):
        raise RespaldoInvalido("No hay respaldos")
    return _cargar(_ruta(nombre, carpeta), luz, largo)


def listar(luz, carpeta=None, maximo=20):
    """Los respaldos de `luz`, del más nuevo al más viejo: (total, los primeros `maximo`).

    Cada uno: {"nombre", "fecha_pc", "motivo", "crudos"} o, si no sirve, {"nombre", "problema"}.
    Un archivo dañado cuenta como de esta luz si su nombre lo dice. No borra nada.
    """
    carpeta = carpeta or CARPETA
    if not os.path.isdir(carpeta):
        return 0, []
    marca = f"_{_limpio(luz)}_"
    encontrados = []
    for nombre in os.listdir(carpeta):
        if not _NOMBRE_VALIDO.match(nombre):
            continue  # temporales y otros archivos
        ruta = os.path.join(carpeta, nombre)
        try:
            datos, crudos = _cargar(ruta, luz)
            encontrados.append({"nombre": nombre, "fecha_pc": str(datos.get("fecha_pc", "")),
                                "motivo": str(datos.get("motivo", "")), "crudos": crudos})
        except RespaldoInvalido as e:
            if str(e) == "Es de otra luz" or marca not in nombre:
                continue
            encontrados.append({"nombre": nombre, "problema": str(e)})
    # El nombre empieza con fecha y hora (al segundo); dentro del mismo segundo desempata
    # la hora de modificación del archivo. Del más nuevo al más viejo.
    def orden(r):
        try:
            mtime = os.stat(os.path.join(carpeta, r["nombre"])).st_mtime_ns
        except OSError:
            mtime = 0
        return (r["nombre"][:19], mtime, r["nombre"])
    encontrados.sort(key=orden, reverse=True)
    return len(encontrados), encontrados[:maximo]


def renombrar(de, a, carpeta=None):
    """Una luz cambió de nombre: sus respaldos pasan a ser de `a`. Los dañados quedan como están."""
    carpeta = carpeta or CARPETA
    if not os.path.isdir(carpeta):
        return
    for nombre in os.listdir(carpeta):
        if not _NOMBRE_VALIDO.match(nombre):
            continue
        ruta = os.path.join(carpeta, nombre)
        try:
            with open(ruta, encoding="utf-8") as f:
                datos = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(datos, dict) or datos.get("luz") != de:
            continue
        datos["luz"], cuando = a, os.stat(ruta)
        fd, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
        os.utime(temporal, ns=(cuando.st_atime_ns, cuando.st_mtime_ns))  # el orden sale de la fecha
        os.replace(temporal, ruta)
