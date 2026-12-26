"""Pasa las luces de esta compu a Hi-lights en el celular, por la wifi de casa.

Lo usa la app («Pasar al celular», con la clase Pase). También se puede correr suelto, y lo corre el usuario:
      C:\\Users\\<usuario>\\herramientas-android\\venv312\\Scripts\\python.exe pasar_al_celular.py

Muestra un QR en esta compu. Al escanearlo, el celular abre una página con un botón
que abre Hi-lights, y la app baja los datos y los guarda en su carpeta privada.
- Qué pasa: de devices.json solo las luces que usa la app (nombre, ID, IP y clave), la IP de la
  Magic Home, las claves de la nube de Tuya (si están), los moods, los grupos y el vínculo (si está).
- Va cifrado (AES-GCM) con una clave nueva cada vez. Esa clave está solo en el QR: ni la página
  ni el pedido de los datos la mandan por la red.
- Sirve una sola vez y se cierra solo a los 10 minutos.
- No habla con las luces ni con la nube, y no muestra claves, IDs ni IPs en la terminal.
"""
import base64
import http.server
import io
import json
import os
import secrets
import socket
import sys
import threading
import time
import webbrowser

MINUTOS = 10
PAQUETE = "app.hilights.prueba"  # la app que se abre (applicationId en android/app/build.gradle)
ASOCIADO = b"hi-lights 1"

PAGINA = """<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Hi-lights</title><body style="margin:0;min-height:100vh;display:grid;place-content:center;justify-items:center;
gap:20px;padding:24px;box-sizing:border-box;font:18px system-ui;background:#0d0d12;color:#fff;text-align:center">
<b style="font-size:26px">Hi-lights</b>
<a id="b" style="background:#0a84ff;color:#fff;padding:16px 28px;border-radius:14px;text-decoration:none">Traer mis luces</a>
<span style="color:#b9b9c2">Si no se abre nada, falta instalar la app.</span>
<script>
document.getElementById("b").href = "intent://traer?de=" + encodeURIComponent(location.origin + location.pathname) +
  "&clave=" + encodeURIComponent(location.hash.slice(1)) + "#Intent;scheme=hilights;package=%s;end";
</script>""" % PAQUETE


class ErrorPase(Exception):
    """No se puede pasar; el texto se le muestra al usuario (sin claves ni IPs)."""


def mi_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # no manda nada: solo elige la red en uso
        return s.getsockname()[0]


def leer_json(ruta):
    """El contenido, o None si no existe. Si está roto, ErrorPase sin mostrar qué tiene."""
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise ErrorPase(f"No se pudo leer {os.path.basename(ruta)}. No se pasó nada.") from None


def juntar():
    """{archivo: contenido} de lo que necesita el celular."""
    try:
        import luces_lib  # lee devices.json y config_local.json; no se conecta a nada
    except Exception as e:
        raise ErrorPase(f"No se pudo leer la lista de luces ({type(e).__name__}): revisá devices.json.") from None
    import grupos
    import moods
    import nube_magic
    import nube_tuya
    import vinculo
    usados = {luz.datos[0] for luz in luces_lib.LUCES if hasattr(luz, "datos")}
    lista = luces_lib.leer_lista()
    lista["luces"] = [f for f in lista["luces"] if not f.get("quitada")]
    datos = {"luces.json": {"version": 1, **lista}, "devices.json": [{k: d[k] for k in ("name", "id", "ip", "key", "version") if k in d or k != "version"}
                              for d in leer_json(luces_lib.ARCHIVO_DEVICES) or [] if d.get("id") in usados]}
    import luces_tuya
    propias = luces_tuya.leer(luces_lib.ARCHIVO_TUYA)
    propias = {f["id"]: propias[f["id"]] for f in lista["luces"] if f.get("propia") and f["id"] in propias}
    if propias:
        datos["luces_tuya.json"] = {"version": 1, "luces": propias}
    ip = luces_lib.leer_config("magic_ip")[0]
    if ip and any(f.get("config") for f in lista["luces"]):
        datos["config_local.json"] = {"magic_ip": ip}
    for nombre, ruta in (("moods.json", moods.ARCHIVO_MOODS), ("grupos.json", grupos.ARCHIVO_GRUPOS),
                         ("tuya_nube.json", nube_tuya.ruta_claves()), ("vinculo.json", vinculo.ruta_por_defecto())):
        contenido = leer_json(ruta)
        if nombre == "vinculo.json" and contenido is not None:
            contenido = {k: contenido.get(k) for k in ("token", "clave", "gist")}  # el celular hace su propia primera vuelta
        if contenido is not None:
            datos[nombre] = contenido
    fuera = nube_magic.leer_datos()  # el permiso de Magic Home, si se usa fuera de casa
    if fuera is not None:
        datos["magic_nube.json"] = fuera
    return datos


def cifrar(datos):
    """(clave para el QR, bytes cifrados)"""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    clave, nonce = AESGCM.generate_key(256), secrets.token_bytes(12)
    claro = json.dumps({"version": 1, "archivos": datos}, ensure_ascii=False).encode()
    return base64.urlsafe_b64encode(clave).decode().rstrip("="), nonce + AESGCM(clave).encrypt(nonce, claro, ASOCIADO)


def servidor(cifrado, clave, ip, puerto=0):
    """El servidor (sin arrancar) y la dirección del QR en esta compu. srv.listo: el celular ya guardó todo."""
    try:
        import segno
    except ImportError:
        raise ErrorPase("Falta segno, que dibuja el QR. En una terminal: python -m pip install segno") from None
    ruta, ruta_qr = "/" + secrets.token_urlsafe(9), "/qr-" + secrets.token_urlsafe(9)

    class Pedido(http.server.BaseHTTPRequestHandler):
        timeout = 15

        def log_message(self, *a):
            pass

        def mandar(self, tipo, cuerpo):
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(cuerpo)

        def do_GET(self):
            srv = self.server
            if srv.listo.is_set():
                self.send_error(410)
            elif self.path == ruta:
                self.mandar("text/html; charset=utf-8", PAGINA.encode())
            elif self.path == ruta + "/datos":
                self.mandar("application/octet-stream", cifrado)
            elif self.path == ruta_qr and self.client_address[0] == "127.0.0.1":
                self.mandar("text/html; charset=utf-8", (
                    "<!doctype html><meta charset='utf-8'><title>Hi-lights</title><body style='margin:0;min-height:100vh;display:grid;"
                    "place-content:center;justify-items:center;font:18px system-ui;background:#fff;color:#111'>"
                    "<p>Escanealo con la cámara del celular, en la wifi de casa.</p>").encode() + srv.dibujo() +
                    "<p>No le saques foto ni lo compartas: tiene la llave de tus luces.</p>".encode())
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path == ruta + "/listo" and not self.server.listo.is_set():
                self.mandar("text/plain", b"ok")
                self.server.listo.set()
            else:
                self.send_error(404)

    class Servidor(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = False  # en Windows, True dejaría compartir un puerto ya ocupado

    srv = Servidor(("0.0.0.0", puerto), Pedido)
    srv.listo = threading.Event()

    def dibujo():
        qr = io.BytesIO()
        segno.make(f"http://{ip}:{srv.server_port}{ruta}#{clave}").save(qr, kind="svg", scale=7, border=3, xmldecl=False)
        return qr.getvalue()
    srv.dibujo = dibujo
    return srv, f"http://127.0.0.1:{srv.server_port}{ruta_qr}"


def arrancar(datos, ip=None, puerto=8768):
    """El servidor andando y la dirección del QR."""
    try:
        ip = ip or mi_ip()
    except OSError:
        raise ErrorPase("Esta compu no está en una red. Conectala a la wifi de casa.") from None
    clave, cifrado = cifrar(datos)
    # El mismo puerto con el que se comparte el APK, si está libre: el firewall ya lo conoce
    try:
        srv, qr = servidor(cifrado, clave, ip, puerto)
    except OSError:
        srv, qr = servidor(cifrado, clave, ip)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, qr


class Pase:
    """El pase desde la app: uno por vez. Se corta al cancelar, al terminar o a los 10 minutos."""

    def __init__(self, juntar=juntar, ip=None, puerto=8768, segundos=MINUTOS * 60):
        self.juntar, self.ip, self.puerto, self.segundos = juntar, ip, puerto, segundos
        self.candado = threading.Lock()
        self.srv, self.estado, self.hasta = None, "no", 0

    def empezar(self):
        """El QR (SVG, bytes)."""
        with self.candado:
            self._cortar("no")
            srv, _ = arrancar(self.juntar(), self.ip, self.puerto)
            self.srv, self.estado, self.hasta = srv, "esperando", time.monotonic() + self.segundos
        threading.Thread(target=self._vigilar, args=(srv,), daemon=True, name="pase").start()
        return srv.dibujo()

    def _vigilar(self, srv):
        listo = srv.listo.wait(self.segundos)
        with self.candado:
            if self.srv is srv:
                self._cortar("listo" if listo else "vencido")

    def _cortar(self, estado):
        srv, self.srv, self.estado = self.srv, None, estado
        if srv:
            srv.listo.set()  # lo que llegue desde ahora se rechaza
            srv.shutdown()
            srv.server_close()

    def cancelar(self):
        with self.candado:
            self._cortar("no")

    def vista(self):
        with self.candado:
            return {"estado": self.estado, "resta": max(0, round(self.hasta - time.monotonic())) if self.srv else 0}


def main():
    try:
        datos = juntar()
        srv, qr = arrancar(datos)
    except ErrorPase as e:
        sys.exit(str(e))
    print("Para pasar: " + ", ".join({"luces.json": "la lista de luces", "devices.json": f"{len(datos['devices.json'])} luces Tuya", "config_local.json": "la Magic Home",
                                      "luces_tuya.json": "las luces de SmartLife agregadas desde la app",
                                      "moods.json": "los moods", "grupos.json": "los grupos",
                                      "tuya_nube.json": "las claves de la nube", "vinculo.json": "el vínculo"}[k] for k in datos) + ".")
    print("Se abrió un QR en el navegador. Escanealo con el celular, en la misma wifi.")
    print(f"Espero {MINUTOS} minutos (Ctrl+C para cancelar)…")
    webbrowser.open(qr)
    try:
        listo = srv.listo.wait(MINUTOS * 60)
    except KeyboardInterrupt:
        listo = False
    print("Listo: el celular ya tiene tus luces. El QR ya no sirve." if listo else "No se pasó. El QR ya no sirve.")
    srv.shutdown()
    return 0 if listo else 1


if __name__ == "__main__":
    sys.exit(main())
