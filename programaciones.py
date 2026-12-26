"""Programaciones de varias luces a la vez: qué horario puso la app en cada luz.

Archivo: %APPDATA%\\LucesWifi\\programaciones.json (fuera del repo). Sin claves, IDs ni IPs.
Cada programación guarda la hora, los días, si prende o apaga y sus piezas: una por luz, con
  luz        el nombre de la luz
  tipo       "magic" o "tuya"
  medio      "horario" (simple, de golpe) o, con fade, "despertar" o "sueno" (un plan de la Tuya)
  contenidos cómo reconocer su horario en la luz (Magic Home: sus bytes; Tuya: la huella de
             horarios_tuya.contenido; planes: planes_tuya.firma). Vacío: no se llegó a escribir. Más de uno: no se sabe
             cuál quedó (se mandó un cambio y no se pudo verificar)
  estado     "ok", "falta" (hay que escribirlo) o "sacar" (hay que borrarlo de la luz)
"fades" dice cuántos minutos de fade tiene cada luz (las que no están, de golpe).
Los horarios los ejecutan las luces: este archivo solo dice cuáles van juntos.
"""
import colorsys
import copy, datetime, json, os, re, tempfile, threading, uuid

VERSION = 1
NOMBRE = "programaciones.json"
ESTADOS = ("ok", "falta", "sacar")
MEDIOS = ("horario", "despertar", "sueno")
FADES = range(5, 121, 5)  # minutos
_CANDADO = threading.Lock()


def ruta_por_defecto():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "LucesWifi", NOMBRE)


class ProgramacionesIlegibles(Exception):
    """El archivo existe pero no se puede usar. Nunca se pisa: hay que revisarlo a mano."""


def validar_pedido(datos):
    """{hora "HH:MM", dias [7 bools, lunes primero], prender} revisado, o ValueError."""
    hora, dias, prender = datos.get("hora"), datos.get("dias"), datos.get("prender")
    if not (isinstance(hora, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hora)):
        raise ValueError("La hora no es válida (de 00:00 a 23:59).")
    if not (isinstance(dias, list) and len(dias) == 7 and all(isinstance(d, bool) for d in dias)):
        raise ValueError("Los días no son válidos.")
    if not any(dias):
        raise ValueError("Elegí al menos un día.")
    if not isinstance(prender, bool):
        raise ValueError("Elegí si prende o apaga.")
    fades = datos.get("fades") or {}
    if not isinstance(fades, dict) or not all(isinstance(n, str) and type(m) is int and (m == 0 or m in FADES)
                                              for n, m in fades.items()):
        raise ValueError("Los minutos de fade van de 5 a 120, de 5 en 5.")
    fades = {n: m for n, m in fades.items() if m}
    if fades:
        minutos, mayor = int(hora[:2]) * 60 + int(hora[3:]), max(fades.values())
        if prender and minutos < mayor:
            raise ValueError("Con ese fade empezaría el día anterior: elegí menos minutos u otra hora.")
        if not prender and minutos + mayor >= 24 * 60:
            raise ValueError("Con ese fade terminaría al día siguiente: elegí menos minutos u otra hora.")
    colores = datos.get("colores") or {}
    if not isinstance(colores, dict) or not all(isinstance(n, str) and _color_valido(c) for n, c in colores.items()):
        raise ValueError("El color o el brillo no son válidos.")
    colores = {n: {"color": list(c["color"]), "brillo": c["brillo"]} for n, c in colores.items()
               if prender or n in fades}  # al apagar de golpe no hay color
    apagados = (datos.get("apagados") or {}) if prender else {}
    if not isinstance(apagados, dict) or not all(
            isinstance(n, str) and isinstance(a, dict) and type(a.get("queda")) is int and a["queda"] in FADES
            and type(a.get("fade")) is int and (a["fade"] == 0 or a["fade"] in FADES) for n, a in apagados.items()):
        raise ValueError("Cuánto queda prendida y cuánto tarda en apagarse van de 5 a 120 minutos, de 5 en 5.")
    apagados = {n: {"queda": a["queda"], "fade": a["fade"]} for n, a in apagados.items() if n in fades}
    if any(int(hora[:2]) * 60 + int(hora[3:]) + a["queda"] + a["fade"] >= 24 * 60 for a in apagados.values()):
        raise ValueError("Se apagaría al día siguiente: elegí menos minutos u otra hora.")
    return {"hora": hora, "dias": list(dias), "prender": prender, "fades": fades, "colores": colores, "apagados": apagados}


def _color_valido(c):
    return (isinstance(c, dict) and isinstance(c.get("color"), list) and len(c["color"]) == 3
            and all(type(x) is int and 0 <= x <= 255 for x in c["color"]) and max(c["color"]) > 0
            and type(c.get("brillo")) is int and 1 <= c["brillo"] <= 100)


def clave(luz, medio):
    """Identifica una pieza dentro de la programación."""
    return luz if medio == "horario" else f"{luz}|{medio}"


def deseos(pedido, nombres):
    """{clave: (luz, medio, qué escribir)}. Con fade, un plan: al prender termina a la hora de la
    programación; al apagar empieza a esa hora. Sin fade, un horario simple: prende a la hora, y
    apaga cuando termina el último fade."""
    fades = {n: m for n, m in pedido["fades"].items() if n in nombres}
    hora = int(pedido["hora"][:2]) * 60 + int(pedido["hora"][3:])
    texto = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    simple = hora if pedido["prender"] else hora + max(fades.values(), default=0)
    salida = {}
    for n in nombres:
        if n in fades:
            medio = "despertar" if pedido["prender"] else "sueno"
            q = {"inicio": texto(hora - fades[n] if pedido["prender"] else hora), "dias": pedido["dias"],
                 "transicion": fades[n]}
            if pedido["prender"]:
                q["duracion"] = 0  # queda prendida
            if n in pedido.get("colores", {}):
                c = pedido["colores"][n]
                h, s, _ = colorsys.rgb_to_hsv(*(x / 255 for x in c["color"]))
                q.update(tono=round(h * 360) % 360, saturacion=round(s * 100), valor=c["brillo"])
            apagado = pedido.get("apagados", {}).get(n)
            if apagado and not apagado["fade"]:
                q["duracion"] = apagado["queda"]  # se apaga sola, sin fade
            elif apagado:
                # Con fade de salida: además, un plan de sueño que empieza cuando termina de estar prendida
                salida[clave(n, "sueno")] = (n, "sueno", {
                    "inicio": texto(hora + apagado["queda"]), "dias": pedido["dias"], "transicion": apagado["fade"],
                    **{k: q[k] for k in ("tono", "saturacion", "valor") if k in q}})
        else:
            medio, q = "horario", {"hora": texto(simple), "dias": pedido["dias"], "prender": pedido["prender"]}
            if n in pedido.get("colores", {}):
                q.update(pedido["colores"][n])  # color y brillo
        salida[clave(n, medio)] = (n, medio, q)
    return salida


def _pieza_valida(p):
    return (isinstance(p, dict) and isinstance(p.get("luz"), str) and p["luz"] != ""
            and p.get("tipo") in ("magic", "tuya") and p.get("medio", "horario") in MEDIOS and p.get("estado") in ESTADOS
            and isinstance(p.get("contenidos"), list)
            and all(isinstance(c, str) and re.fullmatch(r"[0-9A-F]+", c) for c in p["contenidos"]))


def _valida(e):
    try:
        validar_pedido(e)
    except (ValueError, AttributeError):
        return False
    return (isinstance(e.get("id"), str) and e["id"] != "" and isinstance(e.get("piezas"), list)
            and all(_pieza_valida(p) for p in e["piezas"]))


def leer(ruta):
    """La lista de programaciones ([] si el archivo no existe). Dañado: ProgramacionesIlegibles."""
    if not os.path.exists(ruta):
        return []
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        raise ProgramacionesIlegibles("no es un archivo válido (dañado o no se puede leer)")
    if (not isinstance(datos, dict) or datos.get("version") != VERSION
            or not isinstance(datos.get("programaciones"), list)):
        raise ProgramacionesIlegibles("tiene un formato que esta app no conoce")
    for k, e in enumerate(datos["programaciones"], start=1):
        if not _valida(e):
            raise ProgramacionesIlegibles(f"la programación número {k} está dañada")
        e.setdefault("fades", {})  # las guardadas antes del fade no lo tienen
        e.setdefault("colores", {})
        e.setdefault("apagados", {})
        for p in e["piezas"]:
            p.setdefault("medio", "horario")
    return datos["programaciones"]


def _escribir(ruta, lista):
    carpeta = os.path.dirname(ruta)
    os.makedirs(carpeta, exist_ok=True)
    fd, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "programaciones": lista}, f, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)  # nunca queda un archivo a medias
    except BaseException:
        try:
            os.remove(temporal)
        except OSError:
            pass
        raise


def nueva(pedido):
    return {"id": uuid.uuid4().hex[:12], **pedido, "piezas": [],
            "fecha": datetime.datetime.now().isoformat(timespec="seconds")}


def guardar(ruta, entrada):
    """Agrega la programación o reemplaza la del mismo id. Sin piezas, la saca."""
    with _CANDADO:
        lista = leer(ruta)
        k = next((k for k, e in enumerate(lista) if e["id"] == entrada["id"]), None)
        if not entrada["piezas"]:
            if k is None:
                return
            del lista[k]
        elif k is None:
            lista.append(copy.deepcopy(entrada))
        else:
            lista[k] = copy.deepcopy(entrada)
        _escribir(ruta, lista)


def reemplazar(ruta, lista, esperada):
    """Pone la lista que llegó del otro equipo, si acá sigue estando la esperada. Devuelve si la puso."""
    if not all(_valida(e) for e in lista):
        raise ValueError("Programaciones inválidas")
    with _CANDADO:
        if leer(ruta) != esperada:
            return False
        _escribir(ruta, lista)
        return True


def renombrar(ruta, de, a):
    """Una luz cambió de nombre."""
    with _CANDADO:
        lista = leer(ruta)
        antes = copy.deepcopy(lista)
        for e in lista:
            for p in e["piezas"]:
                if p["luz"] == de:
                    p["luz"] = a
            for que in ("fades", "colores", "apagados"):
                if de in e[que]:
                    e[que][a] = e[que].pop(de)
        if lista != antes:
            _escribir(ruta, lista)


def buscar(lista, id_):
    return next((e for e in lista if e["id"] == id_), None)


def reclamados(lista, luz, medio, salvo=None):
    """Los contenidos que otras programaciones tienen en esa luz."""
    return {c for e in lista if e["id"] != salvo for p in e["piezas"] if p["luz"] == luz and p["medio"] == medio
            for c in p["contenidos"]}
