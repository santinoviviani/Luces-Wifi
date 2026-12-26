"""Suma a la app una luz que otra cuenta de SmartLife te compartió (por defecto, «Living»).

Uso:  python tools/agregar_living.py
      python tools/agregar_living.py "Nombre en SmartLife"

Qué hace, en orden:
1. Le pide a la nube la lista de compartidos (igual que leer_compartidos.py): solo lee.
2. Busca la luz en la wifi y le pregunta cómo está: solo lee, no la prende ni la cambia.
3. Si contestó, pide escribir AGREGAR y recién ahí la suma a devices.json con el nombre
   «Living» (o la actualiza, si ya estaba). Lo demás del archivo queda igual.

Antes de tocar devices.json guarda una copia en %APPDATA%\\LucesWifi\\ (fuera del repo).
Nunca muestra la clave, el ID ni la IP. Volver a correrlo sirve si cambió la clave o la IP.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import datetime
import json
import os
import sys

import leer_comedero as lector
import leer_compartidos
from horarios_tuya import ErrorNube

NOMBRE = "Living"  # el nombre que busca luces_lib.py en devices.json


class Corte(Exception):
    """No se puede seguir. El texto es para la pantalla."""


def buscar_compartida(nombre):
    propios = []
    try:
        propios = lector.dispositivos()
        lista = [d for uid in leer_compartidos.cuentas(propios) for d in leer_compartidos.compartidos(uid)]
    except ErrorNube as e:
        raise Corte(f"No se pudo leer la lista de compartidos: {lector.texto_error(e, lector.privados(propios))}")
    halladas = {d["id"]: d for d in lector.elegir(lista, nombre)}
    if len(halladas) != 1:
        raise Corte(f"No encontré «{nombre}» entre lo que te compartieron." if not halladas
                    else f"Hay más de un aparato compartido que se llama «{nombre}».")
    d = next(iter(halladas.values()))
    if not d.get("local_key"):
        raise Corte("La nube no dio la clave de esa luz: así no se la puede manejar por la wifi.")
    return d


def buscar_en_la_wifi(id_):
    """(ip, versión) de la luz, por los avisos que manda sola a la red."""
    import tinytuya
    r = tinytuya.find_device(dev_id=id_)
    if not r.get("ip"):
        raise Corte("No apareció en la wifi. Fijate que esté prendida desde la pared, que esta compu esté en la misma "
                    "wifi y que el firewall de Windows deje pasar a Python. Podés correrlo de nuevo.")
    try:
        return r["ip"], float(r.get("version") or 3.3)
    except ValueError:
        raise Corte("La luz apareció, pero no se entiende con qué versión habla.")


def contesta(id_, ip, clave, version):
    """Le pregunta cómo está. Solo lee."""
    import tinytuya
    luz = tinytuya.BulbDevice(id_, ip, clave)
    luz.set_version(version)
    luz.set_socketTimeout(5)
    for _ in range(3):
        r = luz.status()
        if isinstance(r, dict) and "20" in (r.get("dps") or {}):
            return bool(r["dps"]["20"])
    raise Corte("La luz apareció en la wifi, pero no contestó con esa clave. Cerrá SmartLife en los celulares y "
                "probá de nuevo.")


def con_la_luz(lista, nueva):
    """devices.json con la luz sumada, o puesta al día si ya estaba. Las demás no cambian."""
    otras = [d for d in lista if d.get("id") != nueva["id"] and d.get("name") != NOMBRE]
    vieja = next((d for d in lista if d.get("id") == nueva["id"]), {})
    return otras + [{**vieja, **nueva}], len(otras) != len(lista)


def guardar(ruta, texto_antes, lista):
    carpeta = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "LucesWifi")
    os.makedirs(carpeta, exist_ok=True)
    copia = f"devices_antes_{datetime.datetime.now():%Y-%m-%d_%H-%M-%S}.json"
    with open(os.path.join(carpeta, copia), "wb") as f:
        f.write(texto_antes)
    temporal = ruta + ".tmp"  # en el .gitignore
    try:
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(lista, f, ensure_ascii=False, indent=4)
        os.replace(temporal, ruta)  # nunca queda a medias
    finally:
        if os.path.exists(temporal):
            os.remove(temporal)
    return copia


def main(args):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    if len(args) > 1:
        print('Uso: python tools/agregar_living.py ["Nombre en SmartLife"]')
        return 1
    nombre = args[0] if args else NOMBRE
    try:
        import luces_lib
        ruta = luces_lib.ARCHIVO_DEVICES
        with open(ruta, "rb") as f:
            antes = f.read()
        lista = json.loads(antes.decode("utf-8-sig"))
        if not isinstance(lista, list) or not all(isinstance(d, dict) for d in lista):
            raise ValueError
    except Exception as e:
        print(f"No se pudo leer devices.json ({type(e).__name__}). No se cambió nada.")
        return 1
    try:
        print("1. Buscando la luz entre lo que te compartieron…")
        d = buscar_compartida(nombre)
        print("2. Buscándola en la wifi (puede tardar unos 20 segundos)…")
        ip, version = buscar_en_la_wifi(d["id"])
        prendida = contesta(d["id"], ip, d["local_key"], version)
    except Corte as e:
        print(f"\n{e}\nNo se cambió nada.")
        return 1
    except Exception as e:  # sin detalles: el texto podría traer la IP o el ID
        print(f"\nNo se pudo hablar con la luz ({type(e).__name__}). No se cambió nada.")
        return 1
    print(f"   Contestó: está {'prendida' if prendida else 'apagada'} (versión {version}).")
    nueva = {"name": NOMBRE, "id": d["id"], "key": d["local_key"], "ip": ip, "version": str(version)}
    lista, estaba = con_la_luz(lista, nueva)
    print(f"3. Falta {'ponerla al día' if estaba else 'sumarla'} en devices.json. Se guarda una copia antes.")
    try:
        respuesta = input("   Escribí AGREGAR para seguir: ")
    except EOFError:
        respuesta = ""
    if respuesta.strip().upper() != "AGREGAR":
        print("No se cambió nada.")
        return 1
    try:
        copia = guardar(ruta, antes, lista)
    except OSError as e:
        print(f"No se pudo guardar ({type(e).__name__}). devices.json quedó como estaba.")
        return 1
    print(f"Listo: «{NOMBRE}» está en devices.json. Cerrá y volvé a abrir la app.\n(Copia de antes: {copia}, en la carpeta LucesWifi de %APPDATA%)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
