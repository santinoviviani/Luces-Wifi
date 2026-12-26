"""Agregar luces de SmartLife desde la app: prueba las claves de la nube de Tuya, trae las luces de la
cuenta, mira qué puede hacer cada una y las busca en la wifi. Solo lee: no prende ni cambia nada.

- Las claves de cada luz agregada así quedan en luces_tuya.json, en la carpeta de los datos (en el
  .gitignore; no abrir): {"version": 1, "luces": {id de la ficha: {id, key, ip, version}}}.
  devices.json, el del asistente de tinytuya, no se toca.
- Sin ip: la luz no apareció en la wifi (o habla como los modelos viejos) y se maneja por la nube.
- La región no se pregunta: Tuya cambió el centro de datos de varios países, así que se prueban todos.
"""
import json
import os

import lista_luces
import nube_tuya
from horarios_tuya import ErrorNube

NOMBRE = "luces_tuya.json"
# Los de América primero. Son los mismos que nube_tuya.REGIONES
ORDEN = ("us", "us-e", "eu", "eu-w", "in", "sg", "cn")
ESPERA_WIFI = 10  # segundos escuchando los avisos que las Tuya mandan solas a la red


# ---------- las claves de cada luz ----------

def ruta(carpeta):
    return os.path.join(carpeta, NOMBRE)


def leer(archivo):
    """{id de la ficha: {id, key, ip, version}}. Errores: ListaIlegible (no se pisa)."""
    try:
        with open(archivo, encoding="utf-8") as f:
            d = json.load(f)
        if d["version"] != 1 or not all(isinstance(v, dict) and all(isinstance(v.get(k), str) for k in ("id", "key", "ip"))
                                        for v in d["luces"].values()):
            raise ValueError
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise lista_luces.ListaIlegible("luces_tuya.json está dañado o es de una versión más nueva. No se tocó.")
    return d["luces"]


def guardar(archivo, luces):
    lista_luces.guardar_json(archivo, {"version": 1, "luces": luces})


# ---------- la cuenta ----------

def aparatos(claves):
    """Los de la cuenta y los que le compartieron, como los manda la nube (con sus claves: no mostrar)."""
    lista, query = {}, {"size": "50"}
    for _ in range(10):  # páginas
        r = nube_tuya.pedir_con(claves, "/v1.0/iot-01/associated-users/devices", query=dict(query))
        r = r if isinstance(r, dict) else {}
        lista.update({d["id"]: d for d in r.get("devices") or [] if isinstance(d, dict) and d.get("id")})
        if not r.get("has_more") or not r.get("last_row_key"):
            break
        query["last_row_key"] = r["last_row_key"]
    for uid in {str(d["uid"]) for d in lista.values() if d.get("uid")}:
        try:
            r = nube_tuya.pedir_con(claves, f"/v1.0/users/{uid}/devices", query={"from": "sharing"})
        except ErrorNube:
            continue  # sin los compartidos se sigue igual
        r = (r.get("devices") or r.get("list")) if isinstance(r, dict) else r
        for d in r or []:
            if isinstance(d, dict) and d.get("id"):
                lista.setdefault(d["id"], d)
    return list(lista.values())


def probar_claves(access_id, access_secret):
    """(claves con su región, aparatos). Errores: ErrorNube; tipo "vacia" si las claves andan pero no
    hay ningún aparato en ningún centro de datos."""
    fallas = []
    for region in ORDEN:
        claves = (region, access_id, access_secret)
        try:
            lista = aparatos(claves)
        except ErrorNube as e:
            if e.tipo == "conexion":
                raise
            # Un centro de datos que no es el del proyecto contesta como si faltara un permiso
            fallas.append(ErrorNube(str(e), "config") if "data center" in str(e).lower() else e)
            continue
        if lista:
            return claves, lista
        fallas.append(ErrorNube("Las claves andan, pero el proyecto no tiene ningún aparato.", "vacia"))
    # Lo más cerca que se llegó dice qué paso falta
    for tipo in ("vacia", "permisos", "otro"):
        for e in fallas:
            if e.tipo == tipo:
                raise e
    raise fallas[0]


# ---------- qué puede hacer cada una ----------

def capacidades(claves, d):
    """{color, blanco, temperatura, planes, wifi} de una luz, o None si no es una luz que se pueda prender."""
    try:
        r = nube_tuya.pedir_con(claves, f"/v2.0/cloud/thing/{d['id']}/shadow/properties", secreto=d["id"])
        props = {p["code"]: p.get("dp_id") for p in r["properties"] if isinstance(p, dict) and p.get("code")}
    except (ErrorNube, KeyError, TypeError):
        props = {s["code"]: None for s in d.get("status") or [] if isinstance(s, dict) and s.get("code")}
    if "switch_led" not in props:
        return None
    tiene = lambda *nombres: any(n in props or n + "_v2" in props for n in nombres)
    color, brillo, temperatura = tiene("colour_data"), tiene("bright_value"), tiene("temp_value")
    return {"color": color, "temperatura": temperatura,
            # blanco: tiene un blanco que se puede ajustar. Con color, solo si también cambia la temperatura
            "blanco": brillo and (temperatura or not color),
            # Los planes de la app son de color: en una luz solo blanca no se sabe qué harían
            "planes": color and "sleep_mode" in props and "wakeup_mode" in props,
            # Por la wifi la app habla con números, y conoce los de los modelos nuevos (20 a 24).
            # Sin el del modo (21), tinytuya no reconoce la luz
            "wifi": str(props["switch_led"]) in ("20", "None") and "work_mode" in props}


def buscar_en_wifi(luces):
    """{id: (ip, versión)} de las que se escuchan en la wifi. No les pregunta nada."""
    from tinytuya import scanner
    # La lista va siempre: sin ella, tinytuya leería un devices.json de la carpeta donde se abrió la app
    conocidas = [{"id": d["id"], "name": "", "key": d.get("local_key") or ""} for d in luces]
    if not conocidas:
        return {}
    try:
        r = scanner.devices(verbose=False, scantime=ESPERA_WIFI, color=False, poll=False, byID=True,
                            wantids=[d["id"] for d in luces], tuyadevices=conocidas) or {}
    except (OSError, RuntimeError):
        return {}  # otro programa usa esos puertos, o no hay red: van por la nube
    return {i: (str(x["ip"]), str(x.get("version") or "3.3")) for i, x in r.items() if isinstance(x, dict) and x.get("ip")}


def luces(claves, lista):
    """[{id, key, nombre, ip, version, color, blanco, temperatura, planes}] de las luces de la cuenta. Para el servidor:
    a la pantalla van solo el nombre y qué puede hacer."""
    salida = []
    for d in lista:
        c = capacidades(claves, d)
        if c is not None:
            salida.append((d, c))
    cerca = buscar_en_wifi([d for d, c in salida if c["wifi"] and d.get("local_key")])
    return [{"id": d["id"], "key": str(d.get("local_key") or ""), "nombre": str(d.get("name") or "Luz").strip()[:lista_luces.MAXIMO],
             "ip": cerca.get(d["id"], ("", ""))[0], "version": cerca.get(d["id"], ("", "3.3"))[1],
             **{k: c[k] for k in ("color", "blanco", "temperatura", "planes")}} for d, c in salida]
