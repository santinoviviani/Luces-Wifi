"""Se fija si la nube de Magic Home ve la Cama y cómo está. SOLO LEE. Lo corre el usuario.

Uso:  python tools/leer_cama_nube.py

Pide el mail y la contraseña de la app Magic Home (la contraseña no se ve al escribirla). No guarda nada
y no muestra claves, IDs, direcciones ni el mail. No le manda ninguna orden a la luz: solo entra a la
cuenta y pide la lista de aparatos con su estado.

La nube de Magic Home no tiene documentación oficial: esto sigue lo que hace la librería python-magichue
(MIT), sin usarla. La contraseña viaja como MD5, dentro de HTTPS: así la pide Magic Home.
"""
import getpass
import hashlib
import json
import secrets
import string
import sys
import urllib.error
import urllib.request

BASE = "https://wifij01us.magichue.net/app"


class Falla(Exception):
    """El texto se le muestra al usuario: sin datos privados."""


class SinDesvios(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # el permiso de la cuenta no se manda a otra dirección


def pedir(camino, cuerpo=None, permiso=None):
    cabeceras = {"User-Agent": "Hi-lights", "Accept": "application/json"}
    if cuerpo is not None:
        cabeceras["Content-Type"] = "application/json; charset=utf-8"
    if permiso:
        cabeceras["token"] = permiso
    pedido = urllib.request.Request(BASE + camino, headers=cabeceras,
                                    data=None if cuerpo is None else json.dumps(cuerpo).encode())
    try:
        with urllib.request.build_opener(SinDesvios).open(pedido, timeout=15) as r:
            texto = r.read(2_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise Falla(f"La nube contestó con el error {e.code}.") from None
    except (OSError, ValueError) as e:
        raise Falla(f"No se pudo hablar con la nube ({type(e).__name__}). Fijate que haya internet.") from None
    try:
        d = json.loads(texto.strip().rstrip("."))  # a veces termina con un punto
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise Falla("La nube contestó algo que no se entiende.")
    if d.get("code") != 0:
        codigo = d.get("code")
        raise Falla(f"La nube no aceptó el pedido (código {codigo if isinstance(codigo, int) else '?'}).")
    return d


def buscar(d, clave):
    """Todos los diccionarios de la respuesta que tienen esa clave."""
    if isinstance(d, dict):
        if clave in d:
            yield d
        d = list(d.values())
    if isinstance(d, list):
        for x in d:
            yield from buscar(x, clave)


def como_esta(crudo):
    """El estado en palabras. Son los mismos 14 bytes que la luz da por la wifi."""
    try:
        b = bytes.fromhex(crudo)
    except (TypeError, ValueError):
        return "no se entiende"
    if len(b) != 14 or b[0] != 0x81 or b[2] not in (0x23, 0x24):
        return f"en un formato que no conozco ({len(b)} bytes)"
    if b[2] == 0x24:
        return "apagada"
    return f"prendida (rojo {b[6]}, verde {b[7]}, azul {b[8]})"


def entrar():
    """Pide el mail y la contraseña y devuelve el permiso de la cuenta. No guarda ninguno."""
    usuario = input("Mail de Magic Home: ").strip()
    contrasena = getpass.getpass("Contraseña (no se ve al escribir): ")
    if not usuario or not contrasena:
        raise Falla("Hacen falta el mail y la contraseña.")
    letras = string.ascii_uppercase + string.digits
    try:
        r = pedir("/login/MagicHue", {"userID": usuario, "password": hashlib.md5(contrasena.encode()).hexdigest(),
                                      "clientID": "".join(secrets.choice(letras) for _ in range(32))})
    except Falla as e:
        raise Falla(f"No se pudo entrar a la cuenta. {e}\nRevisá el mail y la contraseña.") from None
    permiso = next((x["token"] for x in buscar(r, "token") if isinstance(x["token"], str) and x["token"]), None)
    if not permiso:
        raise Falla("Entró, pero la nube no dio el permiso que esperaba.")
    print("Entró a la cuenta: sí")
    return permiso


def leer_aparatos(permiso):
    return list(buscar(pedir("/getMyBindDevicesAndState/MagicHue", permiso=permiso), "macAddress"))


def titulo(a):
    """El nombre del aparato. Uno que lleva la dirección de la luz no se muestra."""
    nombre = next((a[k] for k in ("deviceName", "name") if isinstance(a.get(k), str) and a[k].strip()), "")
    mac = str(a["macAddress"]).replace(":", "").lower()
    if not nombre or mac[-4:] in nombre.replace(":", "").lower():
        return "(sin nombre propio)"
    return "".join(c for c in nombre if c.isprintable())[:40]


def main():
    print("Entra a tu cuenta de Magic Home y se fija qué ve. No cambia nada ni guarda nada.\n")
    aparatos = leer_aparatos(entrar())
    print(f"Aparatos en la cuenta: {len(aparatos)}")
    for i, a in enumerate(aparatos, 1):
        en_linea = {True: "sí", False: "no"}.get(a.get("isOnline"), "no lo dice")
        print(f"  {i}. {titulo(a)} · conectada: {en_linea} · estado: {como_esta(a.get('state'))}")
        print("     datos que trae (solo los títulos): " + ", ".join(sorted(k for k in a if k.isidentifier())))
    if not aparatos:
        print("La cuenta está vacía: la Cama está en la app, pero no asociada a esta cuenta.")
    print("\nListo. Podés pegarme todo lo que salió.")


if __name__ == "__main__":
    try:
        main()
    except Falla as e:
        sys.exit(str(e))
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nCancelado.")
