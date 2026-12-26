"""Mantiene iguales los moods, los grupos, las programaciones y el orden en la compu y el celular.

- Lo compartido va en una nota secreta (gist) de la cuenta de GitHub del usuario, cifrado
  (AES-GCM). La clave se crea en la compu y llega al celular con el QR de pasar_al_celular.py:
  GitHub nunca la ve. No van claves de las luces, IDs ni IPs.
- El permiso se pide con el código que muestra la app (github.com/login/device) y alcanza solo a
  las notas. Queda, con la clave, en %APPDATA%\\LucesWifi\\vinculo.json (fuera del repo; no abrir).
- Se junta de a una cosa: cada equipo recuerda cómo estaba todo la última vez, así se sabe quién
  cambió qué. Si los dos cambiaron lo mismo, queda lo de quien sincroniza después.
"""
import base64
import json
import os
import secrets
import tempfile
import threading
import time

# Identifica a Hi-lights ante GitHub. Es público, no una clave: no da acceso a nada por sí solo
APP_GITHUB = "Ov23liRb4dem1R72bqJc"
PERMISO = "gist"
ARCHIVO = "hi-lights.txt"
ASOCIADO = b"hi-lights vinculo 1"
VERSION = 2  # la 2 suma los cambios de nombre; sin ninguno se escribe como la 1, que entienden las apps de antes
TIEMPO_LIMITE = 10
API = "https://api.github.com/gists"

# Cómo se reconoce cada cosa en su lista. "orden" se compara entero
CLAVES = {"moods": "nombre", "grupos": "nombre", "programaciones": "id", "renombres": "id"}
SECCIONES = (*CLAVES, "orden")


class ErrorVinculo(Exception):
    """Mensaje para la pantalla, sin claves. `corta`: no tiene sentido reintentar solo."""

    def __init__(self, texto, corta=False, espera=0):
        super().__init__(texto)
        self.corta, self.espera = corta, espera


def ruta_por_defecto():
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "LucesWifi", "vinculo.json")


# ---------- juntar ----------

def _juntar_lista(base, aca, alla, clave):
    primera = base is None
    b, l, r = ({x[clave]: x for x in lista or []} for lista in (base, aca, alla))
    queda = {}
    for k in {**l, **r}:
        antes, mio, suyo = b.get(k), l.get(k), r.get(k)
        if mio == antes:
            v = suyo
        elif suyo == antes:
            v = mio
        elif mio is None or suyo is None:
            v = mio or suyo  # uno lo borró y el otro lo cambió: gana el cambio
        else:
            v = suyo if primera else mio
        if v is not None:
            queda[k] = v
    # El orden: el de quien lo cambió
    comunes = [k for k in b if k in l]
    movi = [k for k in l if k in b] != comunes
    guia, otra = (l, r) if movi else (r, l)
    return [queda[k] for k in [*[k for k in guia if k in queda], *[k for k in otra if k in queda and k not in guia]]]


def juntar(base, aca, alla):
    """Lo que tiene que quedar en los dos lados. Una sección None acá no se pudo leer: no se toca."""
    base, salida = base or {}, {}
    for s in SECCIONES:
        b, l, r = base.get(s), aca.get(s), alla.get(s)
        if l is None or r is None:
            v = r if l is None else l
            if v is not None and (v or s != "renombres"):
                salida[s] = v
        elif s in CLAVES:
            salida[s] = _juntar_lista(b, l, r, CLAVES[s])
        elif b is None:
            salida[s] = r or l
        else:
            salida[s] = r if l == b else l
    return salida


# ---------- cifrado ----------

def cifrar(clave, datos):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = secrets.token_bytes(12)
    claro = json.dumps({"v": 2 if datos.get("renombres") else 1, **datos}, ensure_ascii=False).encode()
    return base64.b64encode(nonce + AESGCM(base64.b64decode(clave)).encrypt(nonce, claro, ASOCIADO)).decode()


def descifrar(clave, texto):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        crudo = base64.b64decode(texto)
        datos = json.loads(AESGCM(base64.b64decode(clave)).decrypt(crudo[:12], crudo[12:], ASOCIADO))
    except (InvalidTag, ValueError, TypeError):
        raise ErrorVinculo("Lo guardado en GitHub no se puede leer con esta clave. Pasá las luces al celular de nuevo.", True)
    if datos.pop("v", None) not in (1, VERSION):
        raise ErrorVinculo("El otro equipo tiene una versión más nueva de la app: actualizá esta.", True)
    return datos


# ---------- el vínculo ----------

class Vinculo:
    def __init__(self, ruta, leer, escribir, app=None, http=None):
        """leer() → {sección: valor o None}; escribir(sección, valor, esperado) → False si en el
        medio cambió (se vuelve a intentar en la próxima vuelta)."""
        self.ruta, self._leer, self._escribir = ruta, leer, escribir
        self.app = APP_GITHUB if app is None else app
        self._http, self._sesion = http, None
        self._candado = threading.Lock()
        self.cambios = 0  # sube cada vez que llega algo del otro equipo
        self.subidas = 0  # sube cada vez que se guarda algo de acá en GitHub
        self.al_dia = None  # cuándo se sincronizó bien (time.time)
        self.error = ""
        self._cortado = False
        self._no_antes = 0
        self.pedido = None  # {codigo, url, vence} mientras se espera el permiso
        self.datos = self._cargar()

    def _cargar(self):
        try:
            with open(self.ruta, encoding="utf-8") as f:
                d = json.load(f)
            if all(isinstance(d[k], str) and d[k] for k in ("token", "clave", "gist")):
                return d
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def _guardar(self, datos):
        carpeta = os.path.dirname(self.ruta)
        os.makedirs(carpeta, exist_ok=True)
        fd, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False)
        os.replace(temporal, self.ruta)
        self.datos = datos

    def vista(self):
        """Para la pantalla: nunca el permiso ni la clave."""
        p = self.pedido
        return {"disponible": bool(self.app or self.datos), "vinculado": bool(self.datos), "cambios": self.cambios,
                "hace": None if self.al_dia is None else max(0, round(time.time() - self.al_dia)), "error": self.error,
                "pedido": {"codigo": p["codigo"], "url": p["url"]} if p else None}

    # ---------- pedidos a GitHub ----------

    def _pedir(self, metodo, url, token=None, **k):
        http = self._http or self._sesion
        if http is None:
            import requests
            http = self._sesion = requests.Session()  # deja la conexión abierta: se pregunta seguido
        cabeceras = {"Accept": "application/vnd.github+json" if token else "application/json", "User-Agent": "Hi-lights",
                     **({"Authorization": f"Bearer {token}"} if token else {}), **k.pop("headers", {})}
        try:
            r = http.request(metodo, url, headers=cabeceras, timeout=TIEMPO_LIMITE, **k)
        except Exception:
            self._sesion = None  # pudo cambiar la red: la próxima, conexión nueva
            raise ErrorVinculo("Sin conexión con GitHub.")
        if token and r.status_code in (403, 429):
            espera = r.headers.get("Retry-After", "")
            raise ErrorVinculo("GitHub pidió esperar un rato.", espera=int(espera) if espera.isdigit() else 300)
        if token and r.status_code == 401:
            raise ErrorVinculo("GitHub ya no acepta el permiso. Vinculá de nuevo.", True)
        if token and r.status_code == 404:
            raise ErrorVinculo("La nota de GitHub ya no está. Vinculá de nuevo.", True)
        if r.status_code >= 400:
            raise ErrorVinculo(f"GitHub respondió con un error ({r.status_code}).")
        return r

    @staticmethod
    def _cuerpo(r):
        try:
            d = r.json()
            return d if isinstance(d, dict) else {}
        except ValueError:
            return {}

    def _abrir(self, nota):
        """(versión, contenido descifrado) de una nota que devolvió GitHub"""
        try:
            return nota["history"][0]["version"], descifrar(self.datos["clave"], nota["files"][ARCHIVO]["content"])
        except (KeyError, IndexError, TypeError):
            raise ErrorVinculo("La nota de GitHub no tiene lo que la app esperaba.", True)

    # ---------- pedir permiso ----------

    def empezar(self):
        """Pide un código a GitHub y espera, en segundo plano, a que lo acepten."""
        if not self.app:
            raise ErrorVinculo("Esta versión todavía no se puede vincular.")
        d = self._cuerpo(self._pedir("POST", "https://github.com/login/device/code",
                                     data={"client_id": self.app, "scope": PERMISO}))
        if not d.get("device_code") or not d.get("user_code"):
            raise ErrorVinculo("GitHub no dio el código para vincular.")
        pedido = {"codigo": str(d["user_code"]), "url": "https://github.com/login/device", "secreto": d["device_code"],
                  "cada": max(5, int(d.get("interval") or 5)), "vence": time.monotonic() + int(d.get("expires_in") or 900)}
        self.pedido, self.error = pedido, ""
        threading.Thread(target=self._esperar_permiso, args=(pedido,), daemon=True).start()

    def cancelar(self):
        self.pedido = None

    def _esperar_permiso(self, pedido):
        try:
            while self.pedido is pedido:
                time.sleep(pedido["cada"])
                if self.pedido is not pedido:
                    return
                if time.monotonic() > pedido["vence"]:
                    raise ErrorVinculo("El código venció. Pedí otro.")
                try:
                    d = self._cuerpo(self._pedir("POST", "https://github.com/login/oauth/access_token", data={
                        "client_id": self.app, "device_code": pedido["secreto"],
                        "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}))
                except ErrorVinculo:
                    continue  # se cortó la conexión: sigue esperando
                if d.get("access_token"):
                    if self.pedido is pedido:
                        self._crear(d["access_token"])
                    return
                motivo = d.get("error")
                if motivo == "slow_down":
                    pedido["cada"] += 5
                elif motivo != "authorization_pending":
                    raise ErrorVinculo({"expired_token": "El código venció. Pedí otro.",
                                        "access_denied": "No se dio el permiso."}.get(motivo, "GitHub no dio el permiso."))
        except ErrorVinculo as e:
            if self.pedido is pedido:
                self.error = str(e)
        except Exception:
            if self.pedido is pedido:
                self.error = "No se pudo vincular."
        finally:
            if self.pedido is pedido:
                self.pedido = None

    def _crear(self, token):
        with self._candado:
            clave = base64.b64encode(secrets.token_bytes(32)).decode()
            aca = self._leer()
            contenido = {s: v for s, v in aca.items() if v is not None and (v or s != "renombres")}
            r = self._cuerpo(self._pedir("POST", API, token, json={
                "description": "Hi-lights: moods, grupos y horarios (cifrado)", "public": False,
                "files": {ARCHIVO: {"content": cifrar(clave, contenido)}}}))
            if not r.get("id"):
                raise ErrorVinculo("GitHub no guardó la nota.")
            self._guardar({"token": token, "clave": clave, "gist": r["id"], "base": contenido, "etag": "",
                           "version": (r.get("history") or [{}])[0].get("version", "")})
            self.al_dia, self.error, self._cortado, self._no_antes = time.time(), "", False, 0

    def desvincular(self):
        """Este equipo deja de sincronizar. Lo que tiene queda, y la nota también (para los otros)."""
        self.pedido = None
        with self._candado:
            try:
                os.remove(self.ruta)
            except FileNotFoundError:
                pass
            self.datos, self.al_dia, self.error, self._cortado = None, None, "", False

    # ---------- sincronizar ----------

    def sincronizar(self):
        """Una vuelta. No tira errores: quedan en self.error. Devuelve si salió bien."""
        if not self.datos or self._cortado or time.monotonic() < self._no_antes:
            return False
        with self._candado:
            if not self.datos:
                return False
            try:
                self._vuelta()
            except ErrorVinculo as e:
                self.error, self._cortado = str(e), e.corta
                self._no_antes = time.monotonic() + e.espera
                return False
            except Exception:
                self.error = "No se pudo sincronizar."
                return False
            self.error, self.al_dia = "", time.time()
            return True

    def _vuelta(self):
        d = dict(self.datos)
        url, token, base = f"{API}/{d['gist']}", d["token"], d.get("base")
        r = self._pedir("GET", url, token, headers={"If-None-Match": d["etag"]} if d.get("etag") and base else {})
        if r.status_code == 304:
            version, alla = d["version"], base
        else:
            version, alla = self._abrir(self._cuerpo(r))
            d["etag"] = r.headers.get("ETag", "")
        aca = self._leer()
        queda = juntar(base, aca, alla)
        for _ in range(4):
            if queda == alla:
                break
            # GitHub no deja decir «solo si nadie escribió antes»: después de escribir se mira cuál era
            # la versión anterior, y si no es la que leímos, se junta también lo que se pisó
            r = self._cuerpo(self._pedir("PATCH", url, token, json={"files": {ARCHIVO: {"content": cifrar(d["clave"], queda)}}}))
            historia = [h.get("version") for h in r.get("history") or []]
            if not historia:
                raise ErrorVinculo("GitHub no confirmó lo guardado.")
            self.subidas += 1
            d["etag"], previa = "", historia[1] if len(historia) > 1 else version
            if previa == version:
                version, alla = historia[0], queda
                break
            pisada = self._abrir(self._cuerpo(self._pedir("GET", f"{url}/{previa}", token)))[1]
            nueva = juntar(alla, queda, pisada)
            version, alla, queda = historia[0], queda, nueva
        else:
            raise ErrorVinculo("Los dos equipos están cambiando cosas a la vez.")
        llego = False
        for s in SECCIONES:
            if aca.get(s) is not None and queda.get(s) is not None and queda[s] != aca[s]:
                if not self._escribir(s, queda[s], aca[s]):
                    return  # cambió recién: la base queda como estaba y se junta en la próxima vuelta
                llego = True
        # De lo que acá no se pudo leer sigue valiendo la base anterior: no se sabe si acá cambió
        nueva_base = {s: queda.get(s) if aca.get(s) is not None else (base or {}).get(s) for s in SECCIONES}
        d.update(version=version, base={s: v for s, v in nueva_base.items() if v is not None})
        if any(aca.get(s) is None for s in SECCIONES):
            d["etag"] = ""  # la próxima se baja entera
        if d != self.datos:
            self._guardar(d)
        if llego:
            self.cambios += 1
