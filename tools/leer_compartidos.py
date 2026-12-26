"""Lee (solo lee) los aparatos que otra cuenta de SmartLife le compartió a la tuya, por la nube.

Uso:  python tools/leer_compartidos.py
      python tools/leer_compartidos.py "Nombre en SmartLife"   (si hay más de una luz)

Qué hace:
- Toma las claves de %APPDATA%\\LucesWifi\\tuya_nube.json, igual que la app.
- Pide la lista de compartidos y muestra nombre, categoría y si está conectado.
- De la luz elegida pide funciones, estado, modelo de datos y horarios. Todos los pedidos son
  GET: no prende ni cambia nada y no guarda archivos.
- Nunca muestra claves, IDs ni IPs: de la clave local solo dice si vino o no.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import sys

import leer_comedero as lector
from horarios_tuya import ErrorNube

LUCES = {"dj", "dd", "fwd", "dc", "xdd", "tyndj", "gyd", "tgq", "tgkg"}  # categorías de luces de Tuya


def cuentas(propios):
    """El usuario de SmartLife vinculado: viene en cada aparato propio (o en su detalle)."""
    uids = {str(d["uid"]) for d in propios if d.get("uid")}
    if not uids and propios:
        i = propios[0]["id"]
        r = lector.leer(f"/v1.0/devices/{i}", i)
        uids = {str(r["uid"])} if isinstance(r, dict) and r.get("uid") else set()
    return sorted(uids)


def compartidos(uid):
    r = lector.leer(f"/v1.0/users/{uid}/devices", uid, **{"from": "sharing"})
    r = r.get("devices") or r.get("list") if isinstance(r, dict) else r
    return [d for d in r or [] if isinstance(d, dict) and d.get("id")]


def main(args):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    if len(args) > 1:
        print('Uso: python tools/leer_compartidos.py ["Nombre en SmartLife"]')
        return 1
    propios = []
    try:
        propios = lector.dispositivos()
        uids = cuentas(propios)
        if not uids:
            print("La nube no dijo cuál es tu usuario de SmartLife: no se puede pedir la lista de compartidos.")
            return 1
        lista = {d["id"]: d for uid in uids for d in compartidos(uid)}
    except ErrorNube as e:
        print(f"No se pudo leer la lista: {lector.texto_error(e, lector.privados(propios))}")
        return 1
    mios = {d["id"] for d in propios}
    lista = [d for i, d in lista.items() if i not in mios]
    secretos = lector.privados(propios + lista) + uids
    print("===== COPIÁ DESDE ACÁ =====")
    print("COMPARTIDOS CON TU CUENTA")
    for d in lista:
        print(f"  «{lector.limpio(d.get('name'), secretos)}» · categoría {d.get('category')} · "
              f"{'conectado' if d.get('online') else 'sin conexión'}")
    if not lista:
        print("  (ninguno: la nube no muestra nada compartido)")
        return 2
    elegidos = lector.elegir(lista, args[0]) if args else [d for d in lista if d.get("category") in LUCES]
    if len(elegidos) != 1:
        print("\nVolvé a correrlo con el nombre de la luz entre comillas, tal como figura arriba.")
        return 2
    d = elegidos[0]
    print(f"\nLUZ: «{lector.limpio(d.get('name'), secretos)}» · modelo {lector.limpio(d.get('product_name'), secretos)}")
    print(f"  clave local: {'vino' if d.get('local_key') else 'no vino'}")
    lector.leer_todo(d, secretos)
    print("\n===== HASTA ACÁ =====\nSolo se leyó: no se le mandó nada a la luz.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
