import asyncio, colorsys, json, math, os, re, socket, time

import tinytuya

import lista_luces
import nube_magic
from horarios import MODOS_CON_BLANCO, HorariosIlegibles
from horarios_tuya import ErrorNube

# En el celular los datos van en la carpeta privada de la app (HILIGHTS_DATOS); en la compu, acá
CARPETA = os.environ.get("HILIGHTS_DATOS") or os.path.dirname(os.path.abspath(__file__))
ARCHIVO_DEVICES = os.path.join(CARPETA, "devices.json")
# Datos de esta casa que no van al repo (está en el .gitignore). Modelo: config_local.example.json
ARCHIVO_CONFIG = os.path.join(CARPETA, "config_local.json")
ARCHIVO_LUCES = lista_luces.ruta(CARPETA)
ARCHIVO_TUYA = os.path.join(CARPETA, "luces_tuya.json")  # las claves de las agregadas desde la app

CLAVES_TUYA = ("20", "21", "22", "23", "24")


class NoResponde(Exception):
    motivo = "no responde"


class SinColor(NoResponde):
    # La luz contestó, pero no informó su color (por ejemplo, está en un efecto).
    # Es un NoResponde para que todo lo que ya lo atrapaba siga igual.
    pass


class SoloEnCasa(NoResponde):
    # Estamos en otra red y esta luz no se puede manejar desde afuera
    motivo = "solo en casa"


class SinNube(NoResponde):
    # Fuera de casa, la nube (de Tuya o de Magic Home) no dejó: el mensaje dice por qué (sin claves ni IDs)
    pass


class FaltaConfig(Exception):
    # Falta un dato de config_local.json: el mensaje dice qué crear (y no muestra datos)
    pass


def leer_config(clave, archivo=ARCHIVO_CONFIG):
    """Devuelve (valor, None) o (None, mensaje) si falta el archivo o la clave."""
    modelo = "copiá config_local.example.json con ese nombre"
    try:
        with open(archivo, encoding="utf-8") as f:
            datos = json.load(f)
    except FileNotFoundError:
        return None, f'Falta config_local.json: {modelo} y poné la IP de la Magic Home en "{clave}".'
    except (OSError, ValueError):
        return None, 'No se pudo leer config_local.json: revisá que sea un JSON válido, como config_local.example.json.'
    valor = datos.get(clave) if isinstance(datos, dict) else None
    if not isinstance(valor, str) or not valor.strip():
        return None, f'Falta "{clave}" en config_local.json: poné la IP de la Magic Home, como en config_local.example.json.'
    return valor.strip(), None


def misma_red(ip):
    """False si esta compu (o el celular) está en otra red que esa IP. No manda nada."""
    if not re.fullmatch(r"(\d{1,3}\.){3}\d{1,3}", str(ip or "")):
        return True  # sin una IP para comparar: se prueba como siempre
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((ip, 9))  # UDP: solo elige por qué red saldría
            propia = s.getsockname()[0]
    except OSError:
        return False  # sin red
    return propia.rsplit(".", 1)[0] == ip.rsplit(".", 1)[0]


def validar_brillo(porcentaje):
    porcentaje = int(porcentaje)
    if not 1 <= porcentaje <= 100:
        raise ValueError("El brillo va de 1 a 100")
    return porcentaje


def escalar_color(color, porcentaje):
    # Lleva el canal más fuerte al porcentaje pedido y los otros en proporción
    mayor = max(color)
    if mayor == 0:
        color, mayor = (255, 255, 255), 255
    factor = porcentaje * 255 / 100 / mayor
    return [min(255, round(c * factor)) for c in color]


def mil_a_porcentaje(valor, minimo):
    # Los valores Tuya van de 0 a 1000; la ventana usa porcentajes
    return max(minimo, min(100, round(int(valor) / 10)))


def validar_estado(estado, blanco):
    # Estado en formato común (el de los moods). Devuelve el estado o tira ValueError.
    #   {"encendida": False}
    #   {"encendida": True, "modo": "color", "color": [r, g, b], "brillo": 1-100}
    #   {"encendida": True, "modo": "blanco", "temperatura": 0-100, "brillo": 1-100}
    if not isinstance(estado, dict) or not isinstance(estado.get("encendida"), bool):
        raise ValueError("falta prendida/apagada")
    if not estado["encendida"]:
        return estado
    b = estado.get("brillo")
    if not (isinstance(b, int) and 1 <= b <= 100):
        raise ValueError("brillo inválido")
    if estado.get("modo") == "color":
        c = estado.get("color")
        if not (isinstance(c, list) and len(c) == 3 and all(isinstance(x, int) and 0 <= x <= 255 for x in c)):
            raise ValueError("color inválido")
    elif estado.get("modo") == "blanco":
        if not blanco:
            raise ValueError("esta luz no tiene modo blanco")
        t = estado.get("temperatura")
        if not (isinstance(t, int) and 0 <= t <= 100):
            raise ValueError("temperatura inválida")
    else:
        raise ValueError("modo inválido")
    return estado


class LuzMagic:
    blanco = False  # solo color
    tiene_color = True
    tiene_horarios = True  # sus 6 horarios se leen en la sección Horarios
    # Pausar: la Magic Home no tiene "desactivado" que flux_led respete, así que la copia
    # queda en la app (pausados.py). Tuya, más adelante, usará el activado de su nube (True).
    pausa_en_luz = False

    def __init__(self, nombre, ip, falta=None):
        self.nombre = nombre
        self.ip = ip
        self.falta = falta  # sin IP: por qué (cada orden lo avisa y las demás luces siguen)
        self.ficha = None
        # Fuera de casa, si se entró a la cuenta de Magic Home (nube_magic.py)
        self._por_nube_hasta = 0  # hasta cuándo ni probar la wifi, porque recién no llegó
        self._crudo, self._mandado_en = None, -math.inf  # el último estado de la nube, con lo que se mandó después

    def _exigir_cerca(self):
        """Lo que solo anda por la wifi de casa: en otra red se avisa enseguida."""
        if misma_red(self.ip):
            return
        try:
            socket.create_connection((self.ip, 5577), 1.5).close()  # una red de casa más grande
        except OSError:
            raise SoloEnCasa("Solo en casa")

    def _comando(self, orden, *niveles):
        """Una orden ("prender", "apagar", "color" r g b) o "leer". Lo mismo que hace la línea de
        comandos de flux_led, pero sin abrir otro programa (en Android no se puede).
        Devuelve el estado de la luz como lo escribe flux_led."""
        if not self.ip:
            raise FaltaConfig(self.falta or "Falta la IP de la Magic Home en config_local.json.")
        if nube_magic.como_esta(self.ficha) == "no":
            self._exigir_cerca()
            return self._por_wifi(orden, *niveles)
        cerca = misma_red(self.ip)
        if cerca and time.monotonic() >= self._por_nube_hasta:
            try:
                return self._por_wifi(orden, *niveles)
            except NoResponde:
                pass  # se intenta por la nube
        try:
            salida = self._por_nube(orden, *niveles)
        except nube_magic.ErrorMagic as e:
            if cerca or e.tipo in ("conexion", "desconectada"):
                self._por_nube_hasta = 0
                raise NoResponde()
            raise SinNube(str(e))
        if cerca:
            self._por_nube_hasta = time.monotonic() + 60
        return salida

    def _por_nube(self, orden, *niveles):
        # Recién mandado, la nube todavía da lo de antes: vale lo que se mandó
        if self._crudo is None or orden == "leer" and time.monotonic() - self._mandado_en > 5:
            self._crudo = nube_magic.leer(self.ficha)
        if orden != "leer":
            mensajes, queda = nube_magic.armar(self._crudo, orden, *niveles)
            nube_magic.mandar(self.ficha, mensajes)
            self._crudo, self._mandado_en = queda, time.monotonic()
        return nube_magic.texto(self._crudo)

    def _por_wifi(self, orden, *niveles):
        from flux_led.aio import AIOWifiLedBulb

        async def hacer():
            luz = AIOWifiLedBulb(self.ip)
            try:
                await luz.async_setup(lambda *a: None)  # se conecta y lee el estado
                if orden == "color":
                    await luz.async_set_levels(*niveles, persist=True)
                elif orden == "prender":
                    await luz.async_turn_on()
                elif orden == "apagar":
                    await luz.async_turn_off()
                return str(luz)
            finally:
                await luz.async_stop()

        async def con_limite():
            return await asyncio.wait_for(hacer(), 8)

        try:
            return asyncio.run(con_limite())
        except Exception:
            raise NoResponde()

    def sondear(self):
        """Se conecta y solo lee: {"modelo", "color": si maneja colores}. NoResponde si no contesta."""
        from flux_led.aio import AIOWifiLedBulb

        async def hacer():
            luz = AIOWifiLedBulb(self.ip)
            try:
                await luz.async_setup(lambda *a: None)
                return {"modelo": str(luz.model or ""), "color": any("RGB" in m or m == "ADDRESSABLE" for m in luz.color_modes)}
            finally:
                await luz.async_stop()

        async def con_limite():
            return await asyncio.wait_for(hacer(), 8)

        try:
            return asyncio.run(con_limite())
        except Exception:
            raise NoResponde()

    def parpadear(self):
        """Cambia un momento entre prendida y apagada, para reconocerla, y la deja como estaba."""
        prendida = self.leer_controles()["encendida"]
        try:
            self.apagar() if prendida else self.encender()
            time.sleep(1.2)
        finally:
            self.encender() if prendida else self.apagar()

    def encender(self):
        self._comando("prender")

    def apagar(self):
        self._comando("apagar")

    def color(self, r, g, b):
        self._comando("color", r, g, b)

    def color_al_brillo(self, r, g, b):
        # El color elegido con el brillo que tiene la luz ahora (sin dato: al 100%)
        brillo = self.leer_controles()["brillo"] or 100
        self.color(*escalar_color((r, g, b), brillo))

    def leer_estado(self):
        salida = self._comando("leer")
        if not re.search(r"\b(ON|OFF)\b", salida):
            raise NoResponde()
        m = re.search(r"\b(ON|OFF)\b.*?Color: \((\d+), (\d+), (\d+)\)", salida)
        if not m:
            raise SinColor()
        estado = {
            "encendida": m.group(1) == "ON",
            "color": [int(m.group(2)), int(m.group(3)), int(m.group(4))],
        }
        b = re.search(r"Brightness: (\d+)%", salida)
        if b:
            estado["brillo"] = max(1, min(100, int(b.group(1))))
        return estado

    def brillo(self, porcentaje):
        porcentaje = validar_brillo(porcentaje)
        r, g, b = escalar_color(self.leer_estado()["color"], porcentaje)
        self.color(r, g, b)

    def leer_cerca(self):
        """Los controles, solo si estamos en la red de casa (si no, None). Nunca usa la nube."""
        if not self.ip or not misma_red(self.ip) or time.monotonic() < self._por_nube_hasta:
            return None
        return self._controles(self._por_wifi("leer"))

    def leer_controles(self):
        # Solo lee. Si la luz contesta pero no informa color (efecto o blanco),
        # igual decimos si está prendida y dejamos el brillo sin dato.
        return self._controles(self._comando("leer"))

    @staticmethod
    def _controles(salida):
        p = re.search(r"\b(ON|OFF)\b", salida)
        if not p:
            raise NoResponde()
        controles = {"encendida": p.group(1) == "ON", "brillo": None, "modo": None, "color": None}
        m = re.search(r"Color: \((\d+), (\d+), (\d+)\)", salida)
        if m:
            rgb = [int(x) for x in m.groups()]
            b = re.search(r"Brightness: (\d+)%", salida)
            if b:
                brillo = int(b.group(1))
            else:
                # Misma cuenta que brillo(): el canal más fuerte manda
                brillo = round(max(rgb) * 100 / 255)
            controles["brillo"] = max(1, min(100, brillo))
            controles["modo"] = "colour"
            # El color a intensidad máxima: la intensidad ya va en el brillo
            controles["color"] = escalar_color(rgb, 100)
        return controles

    def aplicar_controles(self, estado):
        # Lleva la luz a un estado en formato común (ver validar_estado)
        validar_estado(estado, self.blanco)
        if not estado["encendida"]:
            self.apagar()
            return
        # Igual que restaurar(): color con el brillo ya aplicado y después prender
        r, g, b = escalar_color(estado["color"], estado["brillo"])
        self.color(r, g, b)
        self.encender()

    def leer_horarios(self):
        """Solo lee: los 6 horarios (bytes crudos) y el reloj del controlador.

        Usa la API de Python de flux_led y no la línea de comandos. No escribe
        horarios ni pone en hora. Devuelve {"crudos": [bytes, ...], "reloj": datetime o None,
        "protocolo": el de flux_led (para simular un envío sin mandarlo),
        "admite_blanco": si el controlador informa canal blanco}.
        """
        if not self.ip:
            raise FaltaConfig(self.falta or "Falta la IP de la Magic Home en config_local.json.")
        self._exigir_cerca()
        from flux_led import WifiLedBulb
        from flux_led.protocol import ProtocolLEDENETOriginal

        luz = None
        try:
            luz = WifiLedBulb(self.ip, timeout=5)  # al conectarse lee el estado (solo lectura)
            protocolo = luz._protocol
            if (protocolo is None or isinstance(protocolo, ProtocolLEDENETOriginal)
                    or not hasattr(protocolo, "construct_get_timers")):
                raise HorariosIlegibles("Este controlador no informa horarios")
            reloj = luz.getClock()
            try:
                admite_blanco = bool(set(luz.color_modes) & MODOS_CON_BLANCO)
            except Exception:
                admite_blanco = False  # sin dato: no se ofrece blanco
            # Lo mismo que hace getTimers(), pero guardando los bytes tal cual vinieron
            # (para interpretarlos sin adivinar y, más adelante, para el respaldo)
            respuesta = luz._send_and_read_with_retry(
                protocolo.construct_get_timers(), protocolo.timer_response_len)
        except HorariosIlegibles:
            raise
        except Exception:
            raise NoResponde()
        finally:
            if luz is not None:
                luz.close()
        if not respuesta or not protocolo.is_valid_timers_response(respuesta):
            raise HorariosIlegibles("No se pudieron interpretar los horarios")
        largo = protocolo.timer_len
        crudos = [bytes(respuesta[2 + i * largo:2 + (i + 1) * largo])
                  for i in range(protocolo.timer_count)]
        return {"crudos": crudos, "reloj": reloj, "protocolo": protocolo, "admite_blanco": admite_blanco}

    def mandar_horarios(self, lista):
        """Escribe los 6 horarios con sendTimers() de flux_led. Solo manda: no lee ni verifica.

        Recibe objetos LedTimer y le pasa a sendTimers una copia de la lista (la
        librería cambia la lista que recibe). Los controles, el respaldo y la
        verificación los hace quien llama (servidor.py).
        """
        if not self.ip:
            raise FaltaConfig(self.falta or "Falta la IP de la Magic Home en config_local.json.")
        self._exigir_cerca()
        from flux_led import WifiLedBulb

        luz = None
        try:
            luz = WifiLedBulb(self.ip, timeout=5)
            luz.sendTimers(list(lista))
        except Exception:
            raise NoResponde()
        finally:
            if luz is not None:
                luz.close()

    def poner_en_hora(self):
        """Pone el reloj del controlador con la hora de la compu y lo vuelve a leer.

        Usa setClock() de flux_led (hora local y día de la semana de la compu). No
        toca los horarios. Devuelve la hora leída después (datetime o None).
        """
        if not self.ip:
            raise FaltaConfig(self.falta or "Falta la IP de la Magic Home en config_local.json.")
        self._exigir_cerca()
        from flux_led import WifiLedBulb

        luz = None
        try:
            luz = WifiLedBulb(self.ip, timeout=5)
            luz.setClock()  # no siempre contesta: flux_led cierra la conexión después
            return luz.getClock()  # se reconecta para leer la hora nueva
        except Exception:
            raise NoResponde()
        finally:
            if luz is not None:
                luz.close()

    def restaurar(self, estado):
        if estado["encendida"]:
            r, g, b = estado["color"]
            # Estados guardados antes del brillo no tienen "brillo": van como antes
            if "brillo" in estado:
                r, g, b = escalar_color(estado["color"], estado["brillo"])
            self.color(r, g, b)
            self.encender()
        else:
            self.apagar()


class LuzTuya:
    # Horarios: están en la nube de Tuya (nube_tuya.py): se leen y se manejan desde ahí.
    # tiene_horarios queda para los de la Magic Home (editar, pausar, respaldos); estos van aparte.
    horarios_nube = True
    pausa_en_luz = True  # nada de la pausa de la Magic Home (pausados.py) se les aplica

    def __init__(self, nombre, nombre_json, version, blanco=False, planes=False, propia=None,
                 solo_blanco=False, sin_temperatura=False):
        """propia: sus datos en luces_tuya.json, si se agregó desde la app (si no, están en devices.json)."""
        self.nombre = nombre
        # planes: tiene planes de sueño y despertar (sleep_mode y wakeup_mode, por la nube)
        self.planes_nube = planes
        self.blanco = blanco  # True si tiene modo blanco
        self.tiene_color = not solo_blanco
        self.tiene_temperatura = blanco and not sin_temperatura
        if propia is None:
            with open(ARCHIVO_DEVICES, encoding="utf-8") as f:
                d = next(x for x in json.load(f) if x["name"] == nombre_json)
        else:
            d = propia
        self.solo_nube = propia is not None and not d["ip"]  # no se la encontró en la wifi
        self.version = version or float(d["version"])  # None: la que anotó agregar_living.py
        self.datos = (d["id"], d["ip"], d["key"])
        # Fuera de casa va por la nube, con los mismos números (dps) que usa por la wifi
        self._por_nube_hasta = 0  # hasta cuándo ni probar la wifi, porque recién no llegó
        self._sin_modo = False  # la nube no le conoce work_mode: si se lo mandan, rechaza la orden entera
        self._codigos = None  # {dps: (código en la nube, mínimo, máximo)}
        self._visto = {}  # el último estado que dio la nube, con lo que se mandó después
        self._visto_en = self._mandado_en = -math.inf
        self._mandado = {}

    def leer_horarios_nube(self):
        """Los horarios de esta luz en la nube de Tuya ("result" crudo). Solo lee.
        Usa el ID que ya se cargó de devices.json; nunca lo devuelve a la pantalla."""
        import nube_tuya
        return nube_tuya.leer_horarios(self.datos[0])

    def leer_estado_nube(self):
        """El estado de esta luz en la nube ({código: valor}), para los planes. Solo lee."""
        import nube_tuya
        return nube_tuya.leer_estado(self.datos[0])

    def mandar_dato_nube(self, codigo, valor):
        """Manda un dato Raw (bytes) por la nube, una vez. Lo llama el servidor, con sus resguardos."""
        import nube_tuya
        nube_tuya.mandar_dato(self.datos[0], codigo, valor)

    # Horarios simples de la nube: los llama el servidor, con sus resguardos. El ID de la
    # luz nunca sale de acá; los de los horarios no van a la pantalla.
    def crear_horario_nube(self, cuerpo):
        import nube_tuya
        return nube_tuya.crear_horario(self.datos[0], cuerpo)

    def editar_horario_nube(self, cuerpo):
        import nube_tuya
        nube_tuya.editar_horario(self.datos[0], cuerpo)

    def estado_horario_nube(self, timer_id, activo):
        import nube_tuya
        nube_tuya.estado_horario(self.datos[0], timer_id, activo)

    def borrar_horario_nube(self, timer_id):
        import nube_tuya
        nube_tuya.borrar_horario(self.datos[0], timer_id)

    def _nuevo(self, **limites):
        dev = tinytuya.BulbDevice(*self.datos, **limites)
        dev.set_version(self.version)
        return dev

    def _hacer(self, por_wifi, por_nube):
        """Por la wifi de casa y, si no se llega, por la nube de Tuya. En la red de casa, si la
        nube tampoco puede, insiste por la wifi. Las órdenes se pueden repetir sin problema."""
        cerca = not self.solo_nube and misma_red(self.datos[1])
        if cerca and time.monotonic() >= self._por_nube_hasta:
            try:
                resp = por_wifi(self._nuevo(connection_timeout=3, connection_retry_limit=1))
                if not (isinstance(resp, dict) and "Error" in resp):
                    return resp
            except Exception:
                pass  # se intenta por la nube
        try:
            resp = por_nube()
        except ErrorNube as e:
            falla = e
        else:
            if cerca:
                self._por_nube_hasta = time.monotonic() + 60
            return resp
        if cerca:
            return self._intentar(por_wifi)
        import nube_tuya
        if falla.tipo == "config" and not os.path.isfile(nube_tuya.ruta_claves()):
            raise SoloEnCasa("Solo en casa")
        if falla.tipo in ("conexion", "desconectado"):
            raise NoResponde()
        raise SinNube(str(falla))

    def _leer_nube(self):
        """El estado por la nube, como lo da la luz por la wifi: {"20": True, "21": "colour", ...}"""
        import nube_tuya
        # Recién mandado, la nube todavía puede dar lo de antes: vale lo que se mandó
        if time.monotonic() - self._mandado_en < 4 and time.monotonic() - self._visto_en < 600:
            return dict(self._visto)
        estado = nube_tuya.leer_luz(self.datos[0])
        if not isinstance(estado.get("switch_led"), bool):
            raise ErrorNube("La nube respondió el estado con un formato que la app no conoce.", "formato")
        if self._codigos is None:
            self._codigos = self._buscar_codigos(estado)
        self._sin_modo = "work_mode" not in estado
        dps = {"20": estado["switch_led"], "21": estado.get("work_mode")}
        for dp, (codigo, _, maximo) in self._codigos.items():
            try:
                v = estado[codigo]
                if dp == "24":
                    v = json.loads(v) if isinstance(v, str) else v
                    dps[dp] = "%04x%04x%04x" % (int(v["h"]), round(v["s"] * 1000 / maximo), round(v["v"] * 1000 / maximo))
                else:
                    dps[dp] = round(v * 1000 / maximo)
            except (KeyError, TypeError, ValueError):
                pass  # ese dato queda sin mostrar
        if time.monotonic() - self._mandado_en < 6:
            dps.update(self._mandado)
        self._visto, self._visto_en = dps, time.monotonic()
        return dict(dps)

    def _buscar_codigos(self, estado):
        # Los que terminan en _v2 van de 0 a 1000, como por la wifi. Los otros dependen de la luz
        import nube_tuya
        codigos, rangos = {}, None
        for dp, nombre in (("22", "bright_value"), ("23", "temp_value"), ("24", "colour_data")):
            if nombre + "_v2" in estado:
                codigos[dp] = (nombre + "_v2", 0 if dp == "23" else 10, 1000)
            elif nombre in estado:
                rangos = nube_tuya.rangos_de_luz(self.datos[0]) if rangos is None else rangos
                r = rangos.get(nombre) or {}
                r = r.get("v") or {} if dp == "24" else r
                minimo, maximo = r.get("min", 0 if dp == "23" else 25), r.get("max", 255)
                if type(minimo) is not int or type(maximo) is not int or not 0 <= minimo < maximo:
                    raise ErrorNube("La nube respondió el estado con un formato que la app no conoce.", "formato")
                codigos[dp] = (nombre, minimo, maximo)
        return codigos

    def _mandar_nube(self, valores):
        """Manda por la nube valores como los de la wifi. Lo que la luz no tiene se saltea."""
        import nube_tuya
        if self._codigos is None:
            self._leer_nube()
        orden = {}
        for dp, v in valores.items():
            if dp == "20":
                orden["switch_led"] = v
            elif dp == "21":
                if not self._sin_modo:
                    orden["work_mode"] = v
            elif dp in self._codigos:
                codigo, minimo, maximo = self._codigos[dp]
                if dp == "24":
                    h, s, i = (int(v[k:k + 4], 16) for k in (0, 4, 8))
                    orden[codigo] = {"h": h, "s": round(s * maximo / 1000), "v": max(minimo, round(i * maximo / 1000))}
                else:
                    orden[codigo] = max(minimo, round(v * maximo / 1000))
        try:
            # El color va como texto; si la nube lo rechaza, como objeto
            nube_tuya.mandar_luz(self.datos[0], {c: json.dumps(v) if isinstance(v, dict) else v for c, v in orden.items()})
        except ErrorNube as e:
            if e.tipo != "otro" or not any(isinstance(v, dict) for v in orden.values()):
                raise
            nube_tuya.mandar_luz(self.datos[0], orden)
        ahora = time.monotonic()
        self._mandado = {**(self._mandado if ahora - self._mandado_en < 6 else {}), **valores}
        self._mandado_en = ahora
        self._visto.update(valores)

    @staticmethod
    def _hex_color(h, s, brillo):
        # h y s de 0 a 1; brillo de 1 a 100
        return "%04x%04x%04x" % (round(h * 360) % 360, round(s * 1000), brillo * 10)

    def _intentar(self, funcion):
        # La luz puede tardar en despertar: hasta 3 intentos con pausa
        for _ in range(3):
            resp = funcion(self._nuevo())
            if not (isinstance(resp, dict) and "Error" in resp):
                return resp
            time.sleep(1)
        raise NoResponde()

    def encender(self):
        self._hacer(lambda dev: dev.turn_on(), lambda: self._mandar_nube({"20": True}))

    def apagar(self):
        self._hacer(lambda dev: dev.turn_off(), lambda: self._mandar_nube({"20": False}))

    def color(self, r, g, b):
        self._intentar(lambda dev: dev.set_colour(r, g, b))

    def color_al_brillo(self, r, g, b):
        # El color elegido con el brillo que muestra la luz ahora: en color es
        # su intensidad, en blanco el brillo del blanco (sin dato: al 100%)
        brillo = self.leer_controles()["brillo"] or 100
        h, s, _ = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)

        def poner(dev):
            if not self._detectar(dev):
                return {"Error": "No se pudo detectar la luz"}
            # Igual que brillo(): no bajamos del mínimo de la luz
            minimo = math.ceil(dev.dpset["value_min"] * 100 / dev.dpset["value_max"])
            return dev.set_hsv(h, s, max(brillo, minimo) / 100)

        self._hacer(poner, lambda: self._mandar_nube(
            {"20": True, "21": "colour", "24": self._hex_color(h, s, brillo)}))

    @staticmethod
    def _detectar(dev):
        # Las funciones en porcentaje necesitan saber los rangos de la luz
        if not dev.bulb_configured:
            dev.detect_bulb()
        return dev.bulb_configured

    def brillo(self, porcentaje):
        porcentaje = validar_brillo(porcentaje)

        def poner(dev):
            # tinytuya respeta el modo: en blanco cambia el brillo del blanco,
            # en color baja o sube la intensidad sin cambiar el tono
            if not self._detectar(dev):
                return {"Error": "No se pudo detectar la luz"}
            # Por debajo del mínimo de la luz, tinytuya la apaga: no bajamos de ahí
            minimo = math.ceil(dev.dpset["value_min"] * 100 / dev.dpset["value_max"])
            return dev.set_brightness_percentage(max(porcentaje, minimo))

        def poner_nube():
            # Lo mismo: en color cambia la intensidad; si no, el brillo del blanco
            ahora = self._leer_nube()
            if ahora["21"] == "colour" and "24" in ahora:
                self._mandar_nube({"20": True, "21": "colour", "24": ahora["24"][:8] + "%04x" % (porcentaje * 10)})
            else:
                self._mandar_nube({"20": True, "21": "white", "22": porcentaje * 10})

        self._hacer(poner, poner_nube)

    def modo_blanco(self):
        # DPS 21 = "white": vuelve a la temperatura (23) y brillo (22) que tenía
        self._hacer(lambda dev: dev.set_mode("white"), lambda: self._mandar_nube({"20": True, "21": "white"}))

    def modo_color(self):
        # DPS 21 = "colour": vuelve al último color guardado en la luz (24)
        self._hacer(lambda dev: dev.set_mode("colour"), lambda: self._mandar_nube({"20": True, "21": "colour"}))

    def temperatura(self, porcentaje):
        # 0 = lo más cálido, 100 = lo más frío (DPS 23 de Tuya: 0 cálido, 1000 frío).
        # También pone la luz en modo blanco.
        porcentaje = int(porcentaje)
        if not 0 <= porcentaje <= 100:
            raise ValueError("La temperatura va de 0 a 100")

        def poner(dev):
            if not self._detectar(dev):
                return {"Error": "No se pudo detectar la luz"}
            return dev.set_colourtemp_percentage(porcentaje)

        self._hacer(poner, lambda: self._mandar_nube({"20": True, "21": "white", "23": porcentaje * 10}))

    def contesta(self):
        """¿Se la puede manejar por la wifi? Solo le pregunta cómo está."""
        for _ in range(3):
            try:
                if "20" in (self._nuevo(connection_timeout=3, connection_retry_limit=1).status().get("dps") or {}):
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

    def leer_estado(self):
        resp = self._intentar(lambda dev: dev.status())
        dps = resp.get("dps", {})
        return {
            "encendida": bool(dps.get("20")),
            "dps": {k: dps[k] for k in CLAVES_TUYA if k in dps},
        }

    def leer_controles(self):
        # Solo lee. DPS 20 prendida, 21 modo, 22 brillo del blanco (10-1000),
        # 23 temperatura (0 cálida - 1000 fría), 24 color "hhhhssssvvvv" en hex
        # donde vvvv es la intensidad del color (0-1000).
        return self._controles(self._hacer(lambda dev: dev.status(), lambda: {"dps": self._leer_nube()}).get("dps", {}))

    def leer_cerca(self):
        """Los controles con un solo intento por la wifi de casa; si no se llega, None. Nunca usa la nube."""
        if self.solo_nube or not misma_red(self.datos[1]) or time.monotonic() < self._por_nube_hasta:
            return None
        resp = self._nuevo(connection_timeout=3, connection_retry_limit=1).status()
        return self._controles(resp["dps"]) if isinstance(resp, dict) and "dps" in resp else None

    def _controles(self, dps):
        if "20" not in dps:
            raise NoResponde()
        if not self.tiene_color:
            dps = {k: v for k, v in dps.items() if k != "24"}
            if dps.get("21") in (None, "colour"):
                dps["21"] = "white"
            if not self.tiene_temperatura:
                dps["23"] = 500  # no la tiene: va la del medio, así los moods se guardan igual
        modo = dps.get("21")
        controles = {"encendida": bool(dps["20"]), "brillo": None, "modo": modo, "temperatura": None, "color": None}
        try:
            if modo == "white" and "22" in dps:
                controles["brillo"] = mil_a_porcentaje(dps["22"], 1)
            elif modo == "colour" and isinstance(dps.get("24"), str) and len(dps["24"]) == 12:
                controles["brillo"] = mil_a_porcentaje(int(dps["24"][8:12], 16), 1)
            if "23" in dps:
                controles["temperatura"] = mil_a_porcentaje(dps["23"], 0)
        except (TypeError, ValueError):
            pass  # formato raro: esos controles quedan sin dato
        try:
            # El color a intensidad máxima, desde el tono (hhhh, 0-360) y la saturación (ssss, 0-1000)
            h, s = int(dps["24"][0:4], 16), int(dps["24"][4:8], 16)
            if len(dps["24"]) == 12 and h <= 360 and s <= 1000:
                controles["color"] = [round(x * 255) for x in colorsys.hsv_to_rgb(h / 360, s / 1000, 1)]
        except (KeyError, TypeError, ValueError):
            pass
        return controles

    def aplicar_controles(self, estado):
        # Lleva la luz a un estado en formato común (ver validar_estado).
        # Orden para que no se vea un destello en blanco (u otro modo) antes del color:
        #   1. modo + color/temperatura + brillo, todo junto y SIN prender
        #   2. prender (la luz arranca ya con el estado del mood)
        #   3. los mismos valores otra vez, por si la luz ignoró el paso 1 por estar apagada
        validar_estado(estado, self.blanco)
        if not estado["encendida"]:
            self.apagar()
            return
        # Un color en una luz solo blanca: toma el brillo y sigue con la temperatura que tenía
        blanco = estado["modo"] == "blanco" or not self.tiene_color
        temperatura = estado["temperatura"] if estado["modo"] == "blanco" else None

        def poner(dev):
            if not self._detectar(dev):
                return {"Error": "No se pudo detectar la luz"}
            dp, maximo = dev.dpset, dev.dpset["value_max"]
            # Por debajo del mínimo de la luz, tinytuya la apaga: no bajamos de ahí
            minimo = math.ceil(dp["value_min"] * 100 / maximo)
            brillo = max(estado["brillo"], minimo)
            if blanco:
                valores = {
                    dp["mode"]: "white",                                   # DPS 21
                    dp["brightness"]: int(maximo * brillo // 100),         # DPS 22
                }
                if temperatura is not None:
                    valores[dp["colourtemp"]] = int(maximo * temperatura // 100)  # DPS 23
            else:
                # Tono y saturación exactos; la intensidad es el brillo (DPS 24)
                h, s, _ = colorsys.rgb_to_hsv(*(x / 255 for x in estado["color"]))
                valores = {
                    dp["mode"]: "colour",                                  # DPS 21
                    dp["colour"]: dev.hsv_to_hexvalue(h, s, brillo / 100, dp["value_hexformat"]),
                }
            valores = {k: v for k, v in valores.items() if k}  # sin lo que la luz no tiene
            for paso in (lambda: dev.set_multiple_values(valores), dev.turn_on,
                         lambda: dev.set_multiple_values(valores)):
                resp = paso()
                if isinstance(resp, dict) and "Error" in resp:
                    return resp
            return resp

        def poner_nube():
            if blanco:
                valores = {"22": estado["brillo"] * 10, **({} if temperatura is None else {"23": temperatura * 10})}
            else:
                h, s, _ = colorsys.rgb_to_hsv(*(x / 255 for x in estado["color"]))
                valores = {"24": self._hex_color(h, s, estado["brillo"])}
            self._mandar_nube({"20": True, "21": "white" if blanco else "colour", **valores})

        self._hacer(poner, poner_nube)

    def restaurar(self, estado):
        if not estado["encendida"]:
            self.apagar()
            return
        self.encender()
        dps = estado["dps"]
        modo = dps.get("21")
        if modo == "colour":
            pasos = ("24",)
        elif modo == "white":
            pasos = ("23", "22")
        else:
            pasos = ()
        for clave in pasos:
            if clave in dps:
                try:
                    self._intentar(lambda dev, c=clave: dev.set_value(c, dps[c]))
                except NoResponde:
                    pass
        if "21" in dps:
            try:
                self._intentar(lambda dev: dev.set_value("21", dps["21"]))
            except NoResponde:
                pass


# ---------- la lista de luces ----------

def _lista_de_antes():
    """Las de cuando la lista estaba acá (con devices.json y config_local.json). Vale hasta que se
    cambie algo desde la pantalla: ahí se guarda en luces.json."""
    if not os.path.exists(ARCHIVO_DEVICES):
        return []
    with open(ARCHIVO_DEVICES, encoding="utf-8") as f:
        hay = {d.get("name") for d in json.load(f)}
    return [{"id": "cama", "nombre": "Cama", "tipo": "magic", "config": True}] + [
        {"id": n.lower(), "nombre": n, "tipo": "tuya", "en_devices": en, "version": v, "blanco": blanco, "planes": blanco}
        for n, en, v, blanco in (("Velador", "velador", 3.4, True), ("Techo", "Smart Music Strip Light", 3.3, False),
                                 ("Living", "Living", None, True))  # Living: la suma tools/agregar_living.py
        if en in hay]


def _armar(f):
    """La luz de una ficha, o None si es una Tuya que ya no está en devices.json."""
    if f["tipo"] == "magic":
        luz = LuzMagic(f["nombre"], *(leer_config("magic_ip") if f.get("config") else (f["ip"],)))
    else:
        try:
            propia = None
            if f.get("propia"):
                import luces_tuya
                propia = luces_tuya.leer(ARCHIVO_TUYA)[f["id"]]
            luz = LuzTuya(f["nombre"], f.get("en_devices"), f.get("version"), propia=propia, blanco=bool(f.get("blanco")), planes=bool(f.get("planes")),
                          solo_blanco=bool(f.get("solo_blanco")), sin_temperatura=bool(f.get("sin_temperatura")))
        except (OSError, StopIteration, KeyError, lista_luces.ListaIlegible):
            return None
    luz.ficha = f["id"]
    return luz


def leer_lista():
    """Las fichas y los renombres, como los guarda lista_luces.py."""
    return lista_luces.leer(ARCHIVO_LUCES) or {"luces": _lista_de_antes(), "renombres": []}


LUCES = [luz for luz in (_armar(f) for f in leer_lista()["luces"] if not f.get("quitada")) if luz is not None]
