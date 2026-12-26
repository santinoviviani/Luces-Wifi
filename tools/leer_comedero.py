"""Lee (solo lee) qué puede hacer el comedero de Tuya, por la nube, para diseñar su tarjeta.

Uso:  python tools/leer_comedero.py
      python tools/leer_comedero.py "Nombre en SmartLife"   (si no lo encuentra solo)

Qué hace:
- Toma las claves de %APPDATA%\\LucesWifi\\tuya_nube.json, igual que la app.
- Busca el comedero en la lista de dispositivos de la cuenta: por su categoría o por el nombre.
  De los demás solo usa el nombre y la categoría, y los muestra nada más si no lo encuentra.
- Pide sus funciones, su estado, su modelo de datos y sus horarios. Todos los pedidos son GET:
  no da comida, no cambia nada y no guarda archivos.
- Nunca muestra claves, IDs ni IPs. Los valores que pueden ser privados (red, dirección,
  enlaces, claves) figuran como «oculto».
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import base64
import binascii
import json
import re
import sys

import nube_tuya
from horarios_tuya import ErrorNube

CATEGORIAS = {"cwwsq"}  # comederos de mascotas
PALABRAS = ("comedero", "feeder", "dispensador de comida", "puré", "pure")
PRIVADO = re.compile(r"ip|ssid|mac|token|url|key|secret|password|pwd|uuid|address|location|p2p|(^|_)id($|_)", re.I)
LARGO = 200


def leer(url, id_dispositivo="", **query):
    """El único pedido que hace este script: un GET."""
    return nube_tuya._pedir(url, id_dispositivo, action="GET", query=query or None)


def dispositivos():
    lista, query = [], {"size": "50"}
    for _ in range(10):  # páginas
        r = leer("/v1.0/iot-01/associated-users/devices", **query)
        r = r if isinstance(r, dict) else {}
        lista += [d for d in r.get("devices") or [] if isinstance(d, dict) and d.get("id")]
        if not r.get("has_more") or not r.get("last_row_key"):
            break
        query["last_row_key"] = r["last_row_key"]
    return lista


def elegir(lista, nombre=None):
    if nombre:
        return [d for d in lista if str(d.get("name", "")).strip().lower() == nombre.strip().lower()]
    por_categoria = [d for d in lista if d.get("category") in CATEGORIAS]
    return por_categoria or [d for d in lista if any(re.search(rf"\b{p}\b", str(d.get("name", "")).lower()) for p in PALABRAS)]


def en_hex(valor):
    """Los bytes de un valor en base64, en hex; None si no lo es."""
    try:
        b = base64.b64decode(valor, validate=True)
    except (binascii.Error, ValueError):
        return None
    return b.hex(" ").upper() if b else None


def mostrar_valor(codigo, valor, tipo="", secretos=()):
    if PRIVADO.search(str(codigo)) and not isinstance(valor, (bool, int)):
        return "oculto"
    if isinstance(valor, str) and str(tipo).lower() == "raw":
        h = en_hex(valor)
        if h:
            return f"{len(h.split())} bytes: {h[:LARGO * 3]}"
    return limpio(json.dumps(valor, ensure_ascii=False), secretos)


def limpio(texto, secretos=()):
    texto = str(texto)
    for s in secretos:
        if s:
            texto = texto.replace(s, "…")
    texto = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "oculto", texto)
    texto = re.sub(r"https?://[^\s\"]+", "oculto", texto)
    return texto if len(texto) <= LARGO else texto[:LARGO] + f"… ({len(texto)} caracteres)"


def parte(titulo, hacer, secretos):
    """Un pedido que falla no corta los demás."""
    print(f"\n{titulo}")
    try:
        if not hacer():
            print("  (nada)")
    except ErrorNube as e:
        print(f"  No se pudo leer: {texto_error(e, secretos)}")


def privados(lista):
    """Los datos privados de todos los dispositivos, para taparlos si aparecen en algún texto."""
    return [str(d[k]) for d in lista
            for k in ("id", "uid", "local_key", "uuid", "ip", "lat", "lon", "owner_id", "asset_id", "gateway_id")
            if d.get(k) and len(str(d[k])) > 3]


def texto_error(e, secretos=()):
    """El mensaje de la nube, sin nada que parezca un ID o una clave (letras y números, largo)."""
    return re.sub(r"\b(?=\w*\d)(?=\w*[A-Za-z])\w{14,}\b", "…", limpio(e, secretos))


def leer_todo(d, secretos):
    i = d["id"]
    tipos = {}

    def funciones():
        r = leer(f"/v1.0/devices/{i}/specifications", i)
        r = r if isinstance(r, dict) else {}
        for clave, que in (("functions", "se puede mandar"), ("status", "informa")):
            for f in r.get(clave) or []:
                tipos.setdefault(f.get("code"), f.get("type"))
                print(f"  {que}: {f.get('code')} · {f.get('type')} · {limpio(f.get('values'), secretos)}")
        return r.get("functions") or r.get("status")

    def modelo():
        r = leer(f"/v2.0/cloud/thing/{i}/model", i)
        m = r.get("model") if isinstance(r, dict) else None
        m = json.loads(m) if isinstance(m, str) else m
        n = 0
        for s in (m or {}).get("services") or []:
            for p in s.get("properties") or []:
                espec = p.get("typeSpec") or {}
                tipos[p.get("code")] = espec.get("type") or tipos.get(p.get("code"))
                print(f"  {p.get('abilityId')}: {p.get('code')} · {p.get('accessMode')} · {limpio(json.dumps(espec, ensure_ascii=False), secretos)}")
                n += 1
        return n

    def valores(lista):
        for s in lista or []:
            print(f"  {s.get('code')} = {mostrar_valor(s.get('code'), s.get('value'), tipos.get(s.get('code')), secretos)}")
        return lista

    def propiedades():
        r = leer(f"/v2.0/cloud/thing/{i}/shadow/properties", i)
        return valores((r if isinstance(r, dict) else {}).get("properties"))

    def horarios():
        r = leer(f"/v2.0/cloud/timer/device/{i}", i)
        for h in r if isinstance(r, list) else []:
            print(f"  {h.get('time')} · días {h.get('loops')} · {'activo' if h.get('enable') else 'apagado'} · "
                  f"{limpio(json.dumps(h.get('functions'), ensure_ascii=False), secretos)}")
            # Lo demás que trae cada uno, para comparar los de SmartLife con los de la app. Sin IDs
            for k in sorted(set(h) - {"time", "loops", "enable", "functions"}):
                oculto = "id" in k.lower() and k != "timezone_id"
                print(f"      {limpio(k)}: " + (f"(oculto, {len(str(h[k]))} caracteres)" if oculto else
                                               limpio(json.dumps(h[k], ensure_ascii=False), secretos)))
        return r

    def modelo_seguro():
        try:
            return modelo()
        except ValueError:
            raise ErrorNube("la respuesta no tiene el formato esperado.", "formato")

    parte("FUNCIONES", funciones, secretos)
    parte("MODELO DE DATOS (ro: solo informa · wr: solo se manda · rw: las dos)", modelo_seguro, secretos)
    parte("ESTADO", lambda: valores(leer(f"/v1.0/devices/{i}/status", i)), secretos)
    parte("ESTADO COMPLETO", propiedades, secretos)
    parte("HORARIOS EN LA NUBE", horarios, secretos)


def main(args):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    if len(args) > 1:
        print('Uso: python tools/leer_comedero.py ["Nombre en SmartLife"]')
        return 1
    try:
        lista = dispositivos()
    except ErrorNube as e:
        print(f"No se pudo leer la lista de dispositivos: {texto_error(e)}")
        return 1
    hallados = elegir(lista, args[0] if args else None)
    if len(hallados) != 1:
        print("No encontré el comedero." if not hallados else "Hay más de uno que puede ser el comedero.")
        print("Volvé a correrlo con su nombre entre comillas. En la cuenta están:")
        for d in hallados or lista:
            print(f"  «{limpio(d.get('name'))}» (categoría {d.get('category')})")
        return 2
    d = hallados[0]
    print("===== COPIÁ DESDE ACÁ =====")
    print(f"Comedero: «{limpio(d.get('name'))}» · categoría {d.get('category')} · modelo {limpio(d.get('product_name'))} · "
          f"{'conectado' if d.get('online') else 'sin conexión'}")
    leer_todo(d, privados(lista))
    print("\n===== HASTA ACÁ =====\nSolo se leyó: no se mandó nada al comedero.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
