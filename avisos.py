"""Avisos directos por la wifi entre la compu y el celular vinculados: «cambió algo, fijate».

Un aviso no dice qué cambió: quien lo recibe vuelve a leer las luces, o busca en GitHub lo que
llegó (vinculo.py). Va firmado con una clave que sale de la del vínculo, así que nadie más en la
wifi puede mandar uno que sirva. Si se pierde no pasa nada: igual se pregunta cada tanto.

Se manda a toda la red y, además, directo a los equipos que ya se escucharon: hay celulares y
routers que frenan lo que va a toda la red.
"""
import base64
import hashlib
import hmac
import ipaddress
import secrets
import socket
import struct
import threading
import time

PUERTO = 48771
HOLA, ACA, LUCES, DATOS = range(4)  # «estoy», «yo también», «cambió una luz», «hay algo nuevo en GitHub»
FORMATO = struct.Struct(">3s8sQB")
MARCA, LARGO_FIRMA = b"HL1", 16
VENTANA = 10 * 60  # segundos de diferencia tolerada entre los relojes
OLVIDO = 10 * 60  # a un equipo que no se escucha hace tanto no se le manda más
CADA_HOLA = 20


class Avisos:
    def __init__(self, clave, al_llegar, a_la_vista=lambda: True, puerto=PUERTO, en="0.0.0.0", destinos=None):
        """clave() → la del vínculo (base64) o None si no está vinculado; al_llegar(LUCES o DATOS).
        Las pruebas usan `en` y `destinos` para no salir de la compu."""
        self._clave, self._al_llegar, self._a_la_vista = clave, al_llegar, a_la_vista
        self._puerto, self._en, self._destinos = puerto, en, destinos
        self._yo = secrets.token_bytes(8)  # al azar en cada arranque: no identifica al equipo
        self._ultimo = 0
        self._vistos = {}  # quién → el último aviso, para no aceptar uno repetido
        self._equipos = {}  # dirección → cuándo se lo escuchó
        self._socket = None
        self._fin = False
        self._candado = threading.Lock()

    def empezar(self):
        threading.Thread(target=self._seguir, daemon=True, name="avisos").start()

    def terminar(self):
        self._fin = True  # la escucha se cierra sola en un segundo

    def conocer(self, otro):
        """Los equipos que ya había escuchado el que estaba antes."""
        self._equipos = dict(otro._equipos)

    def mandar(self, que):
        """Le avisa al otro equipo. Nunca falla ni espera respuesta."""
        clave = self._clave()
        if clave:
            with self._candado:
                equipos = [d for d, t in self._equipos.items() if time.monotonic() - t < OLVIDO]
            self._enviar(que, clave, [*(self._destinos or self._toda_la_red()), *equipos])

    # ---------- adentro ----------

    @staticmethod
    def _firma(clave, cuerpo):
        llave = hmac.digest(base64.b64decode(clave), b"hi-lights avisos 1", hashlib.sha256)
        return hmac.digest(llave, cuerpo, hashlib.sha256)[:LARGO_FIRMA]

    def _toda_la_red(self):
        destinos = [("255.255.255.255", self._puerto)]
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))  # no manda nada: solo dice por qué red saldría
                mia = s.getsockname()[0]
            if not ipaddress.ip_address(mia).is_private:
                return []  # no es una wifi de casa
            destinos.append((mia.rsplit(".", 1)[0] + ".255", self._puerto))
        except OSError:
            return []
        return destinos

    def _enviar(self, que, clave, destinos):
        with self._candado:
            self._ultimo = max(self._ultimo + 1, int(time.time() * 1000))
            cuerpo = FORMATO.pack(MARCA, self._yo, self._ultimo, que)
            propio = None
            s = self._socket
            try:
                if s is None:  # todavía no escucha (por ejemplo, un mood desde el widget)
                    s = propio = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                paquete = cuerpo + self._firma(clave, cuerpo)
                for d in dict.fromkeys(destinos):
                    try:
                        s.sendto(paquete, d)
                    except OSError:
                        pass
            except (OSError, ValueError):
                pass
            finally:
                if propio is not None:
                    propio.close()

    def _revisar(self, paquete, clave):
        """Qué avisa el paquete, o None si no es de un equipo vinculado, es propio, viejo o repetido."""
        if len(paquete) != FORMATO.size + LARGO_FIRMA:
            return None
        cuerpo, firma = paquete[:FORMATO.size], paquete[FORMATO.size:]
        if not hmac.compare_digest(firma, self._firma(clave, cuerpo)):
            return None
        marca, quien, cuando, que = FORMATO.unpack(cuerpo)
        if marca != MARCA or quien == self._yo or abs(time.time() - cuando / 1000) > VENTANA:
            return None
        if cuando <= self._vistos.get(quien, 0):
            return None
        if len(self._vistos) > 50:
            self._vistos = {q: t for q, t in self._vistos.items() if time.time() - t / 1000 <= VENTANA}
        self._vistos[quien] = cuando
        return que

    def _abrir(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.bind((self._en, self._puerto))
            s.settimeout(1)
        except OSError:
            s.close()
            raise
        return s

    def _cerrar(self):
        with self._candado:
            s, self._socket = self._socket, None
        if s is not None:
            s.close()

    def _seguir(self):
        proximo_hola = 0
        while not self._fin:
            clave = self._clave()
            if not clave:  # sin vínculo no se escucha nada
                self._cerrar()
                time.sleep(1)
                continue
            try:
                if self._socket is None:
                    nuevo = self._abrir()
                    with self._candado:
                        self._socket = nuevo
                    proximo_hola = 0
                if time.monotonic() >= proximo_hola and self._a_la_vista():
                    self.mandar(HOLA)
                    proximo_hola = time.monotonic() + CADA_HOLA
                paquete, de = self._socket.recvfrom(65535)  # con menos lugar, uno grande da error en Windows
            except TimeoutError:
                continue
            except ConnectionResetError:
                continue  # Windows avisa así que el otro equipo no estaba escuchando
            except OSError:
                self._cerrar()  # puerto ocupado o cambio de red
                time.sleep(2)
                continue
            try:
                que = self._revisar(paquete, clave)
                if que is None or not ipaddress.ip_address(de[0]).is_private:
                    continue
                with self._candado:
                    ahora = time.monotonic()
                    self._equipos = {d: t for d, t in self._equipos.items() if ahora - t < OLVIDO}
                    self._equipos[de] = ahora
                if que == HOLA:
                    self._enviar(ACA, clave, [de])
                elif que in (LUCES, DATOS):
                    self._al_llegar(que)
            except Exception:
                pass  # un paquete raro no corta la escucha
        self._cerrar()
