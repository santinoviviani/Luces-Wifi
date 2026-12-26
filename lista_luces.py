"""Qué luces tiene la app: luces.json, en la carpeta de los datos (en el .gitignore; no abrir).

Se escribe recién al agregar, renombrar o quitar una luz desde la pantalla. Cada ficha:
  id          al azar; no es el de la luz
  nombre      cómo se ve en la app (lo usan los moods, los grupos y los horarios)
  tipo        "magic" o "tuya"
  ip, mac     Magic Home. Con "config": la IP está en config_local.json
  en_devices, version, blanco, planes   Tuya: su nombre en devices.json (ahí está la clave) y qué puede hacer
  solo_blanco, sin_temperatura   Tuya que no tiene color; que además no cambia entre cálido y frío
  propia      Tuya agregada desde la app: su clave está en luces_tuya.json (ver luces_tuya.py)
  quitada     no se muestra, pero se puede volver a agregar
"renombres" es la historia de los cambios de nombre: el vínculo la pasa al otro equipo, así los
moods y los horarios siguen encontrando la misma luz. Cada cambio dice de qué ficha es ("luz") y cuándo
fue: así llega aunque en el otro equipo esa luz tenga otro nombre.
"""
import ipaddress
import json
import os
import socket
import tempfile
import time
import uuid

VERSION = 1
NOMBRE = "luces.json"
MAXIMO = 40  # letras


class ListaIlegible(Exception):
    """luces.json existe pero no se puede usar. Nunca se pisa."""


def ruta(carpeta):
    return os.path.join(carpeta, NOMBRE)


def hay(carpeta):
    """¿Hay luces propias? Si no, la app muestra las de ejemplo."""
    return any(os.path.exists(os.path.join(carpeta, n)) for n in (NOMBRE, "devices.json"))


def _valida(f):
    return (isinstance(f, dict) and all(isinstance(f.get(k), str) and f[k] for k in ("id", "nombre"))
            and (f.get("tipo") == "magic" and (f.get("config") is True or isinstance(f.get("ip"), str))
                 or f.get("tipo") == "tuya" and (f.get("propia") is True or isinstance(f.get("en_devices"), str))))


def leer(archivo):
    """{"luces": [...], "renombres": [...]}, o None si todavía no existe."""
    if not os.path.exists(archivo):
        return None
    try:
        with open(archivo, encoding="utf-8") as f:
            d = json.load(f)
        if d["version"] != VERSION or not all(map(_valida, d["luces"])) or not renombres_validos(d["renombres"]):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise ListaIlegible("luces.json está dañado o es de una versión más nueva. No se tocó.")
    return {"luces": d["luces"], "renombres": d["renombres"]}


def renombres_validos(lista):
    return isinstance(lista, list) and all(
        isinstance(r, dict) and all(isinstance(r.get(k), str) and r[k] for k in ("id", "de", "a")) for r in lista)


def nuevo_renombre(ficha, a):
    return {"id": nuevo_id(), "de": ficha["nombre"], "a": a, "luz": ficha["id"], "cuando": int(time.time() * 1000)}


def nombre_final(ficha, renombres):
    """Cómo se tiene que llamar según el último cambio, o None si nadie le cambió el nombre."""
    suyos = [r for r in renombres if r.get("luz") == ficha["id"] and isinstance(r.get("cuando"), int)]
    return max(suyos, key=lambda r: (r["cuando"], r["id"]))["a"] if suyos else None


def escribir(archivo, datos):
    guardar_json(archivo, {"version": VERSION, **datos})


def guardar_json(archivo, datos):
    """De una sola vez: nunca queda a medias."""
    os.makedirs(os.path.dirname(archivo), exist_ok=True)
    fd, temporal = tempfile.mkstemp(dir=os.path.dirname(archivo), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
        os.replace(temporal, archivo)
    except BaseException:
        try:
            os.remove(temporal)
        except OSError:
            pass
        raise


def nuevo_id():
    return uuid.uuid4().hex[:12]


def revisar_nombre(nombre, luces, salvo=None):
    """El nombre limpio, o ValueError. `salvo`: el id de la luz que se renombra."""
    nombre = " ".join(str(nombre or "").split())
    if not nombre:
        raise ValueError("La luz necesita un nombre.")
    if len(nombre) > MAXIMO:
        raise ValueError(f"El nombre puede tener hasta {MAXIMO} letras.")
    if nombre[0] in "*(" or "|" in nombre:
        raise ValueError("El nombre no puede empezar con * o (, ni llevar |.")
    if any(f["id"] != salvo and f["nombre"].lower() == nombre.lower() for f in luces):
        raise ValueError(f"Ya hay una luz «{nombre}».")
    return nombre


def _redes():
    """Las redes de casa a las que está conectado este equipo ("192.168.x."), sin VPN ni redes públicas."""
    ips = set()
    try:
        ips |= {x[4][0] for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # no manda nada: solo dice por qué red saldría
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    ips = {ipaddress.ip_address(i) for i in ips}
    return sorted({str(i).rsplit(".", 1)[0] + "." for i in ips if i.is_private and not i.is_loopback and not i.is_link_local})


def buscar_magic(segundos=5, conocidas=(), redes=None):
    """Las Magic Home que contestan en la wifi: [{ip, mac, modelo}]. Solo pregunta; no cambia nada.

    El buscador de flux_led manda la pregunta «a todos», y con una VPN Windows la manda por ahí. Acá se
    le pregunta además a cada dirección de la red: esa respuesta el firewall la deja pasar. Se manda de a
    pocas y escuchando en el medio: Android se traba si salen todas juntas a direcciones sin nadie."""
    from flux_led import BulbScanner
    b = BulbScanner()
    todos = ["255.255.255.255"] if redes is None else []
    redes = _redes() if redes is None else redes
    destinos = [*conocidas, *(todos if redes or conocidas else []), *(r + "255" for r in redes), *(f"{r}{n}" for r in redes for n in range(1, 255))]
    if not destinos:
        raise OSError("sin red")
    try:
        s = b._create_socket()
    except OSError:  # otro programa usa ese puerto
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind(("", 0))

    def mandar(mensaje, ip):
        """False: no hay lugar para mandar ahora, hay que insistir en un momento."""
        try:
            s.sendto(mensaje, (ip, b.DISCOVERY_PORT))
        except (BlockingIOError, TimeoutError):
            return False
        except OSError:
            pass
        return True

    with s:
        empezo, vueltas, vistas, cola = time.monotonic(), 0, set(), []
        primeras = destinos[:len(destinos) - 254 * len(redes)]  # las conocidas y «a todos»: se insiste más
        while time.monotonic() - empezo < segundos:
            if vueltas < 4 and time.monotonic() - empezo >= vueltas * segundos / 5:  # varias, por si algo se pierde
                cola = [*primeras, *cola] if vueltas in (1, 3) else list(destinos)
                vueltas += 1
            s.settimeout(0)
            for _ in range(12):
                if not cola or not mandar(b.DISCOVER_MESSAGE, cola[0]):
                    break
                cola.pop(0)
            s.settimeout(0.02 if cola else 0.2)
            try:
                datos, de = s.recvfrom(b.RESPONSE_SIZE)
            except OSError:  # nadie todavía; o Windows avisa que una dirección no escucha
                continue
            try:
                b._process_response(datos, de, None, b._discoveries)
            except Exception:
                continue  # contestó otra cosa
            if de[0] not in vistas:
                vistas.add(de[0])
                mandar(b.VERSION_MESSAGE, de[0])  # para saber el modelo
    return [{"ip": x["ipaddr"], "mac": (x.get("id") or "").upper(), "modelo": x.get("model_description") or x.get("model") or ""}
            for x in b.getBulbInfo() if x.get("ipaddr") and x.get("id")]


def reconocer(halladas, luces, ip_config=None):
    """Junta lo encontrado con las fichas: por la dirección fija (mac) o por la IP (ip_config: la de
    config_local.json). Si una luz cambió de IP, corrige su ficha. Devuelve ([(hallada, ficha o None)],
    si hay que guardar)."""
    salida, cambio = [], False
    magics = [f for f in luces if f["tipo"] == "magic"]
    ip_de = lambda f: ip_config if f.get("config") else f.get("ip")
    for h in halladas:
        suyas = ([f for f in magics if h["mac"] and f.get("mac") == h["mac"]]
                 + [f for f in magics if ip_de(f) == h["ip"] and not (f.get("mac") and h["mac"])])
        # Si está dos veces, la más vieja: es la que usan los moods
        ficha = min(suyas, key=lambda f: (bool(f.get("quitada")), magics.index(f)), default=None)
        if ficha is not None:
            if h["mac"] and ficha.get("mac") != h["mac"]:
                ficha["mac"], cambio = h["mac"], True
            if ip_de(ficha) != h["ip"]:
                ficha["ip"], cambio = h["ip"], True
                ficha.pop("config", None)
        salida.append((h, ficha))
    return salida, cambio
