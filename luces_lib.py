import asyncio, colorsys, json, math, os, re, time

import tinytuya

from horarios import MODOS_CON_BLANCO, HorariosIlegibles

# En el celular los datos van en la carpeta privada de la app (HILIGHTS_DATOS); en la compu, acá
CARPETA = os.environ.get("HILIGHTS_DATOS") or os.path.dirname(os.path.abspath(__file__))
ARCHIVO_DEVICES = os.path.join(CARPETA, "devices.json")
# Datos de esta casa que no van al repo (está en el .gitignore). Modelo: config_local.example.json
ARCHIVO_CONFIG = os.path.join(CARPETA, "config_local.json")

CLAVES_TUYA = ("20", "21", "22", "23", "24")


class NoResponde(Exception):
    pass


class SinColor(NoResponde):
    # La luz contestó, pero no informó su color (por ejemplo, está en un efecto).
    # Es un NoResponde para que todo lo que ya lo atrapaba siga igual.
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

    def _comando(self, orden, *niveles):
        """Una orden ("prender", "apagar", "color" r g b) o "leer". Lo mismo que hace la línea de
        comandos de flux_led, pero sin abrir otro programa (en Android no se puede).
        Devuelve el estado de la luz como lo escribe flux_led."""
        if not self.ip:
            raise FaltaConfig(self.falta or "Falta la IP de la Magic Home en config_local.json.")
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

    def leer_controles(self):
        # Solo lee. Si la luz contesta pero no informa color (efecto o blanco),
        # igual decimos si está prendida y dejamos el brillo sin dato.
        salida = self._comando("leer")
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
    tiene_color = True
    # Horarios: están en la nube de Tuya (nube_tuya.py): se leen y se manejan desde ahí.
    # tiene_horarios queda para los de la Magic Home (editar, pausar, respaldos); estos van aparte.
    horarios_nube = True
    pausa_en_luz = True  # nada de la pausa de la Magic Home (pausados.py) se les aplica

    def __init__(self, nombre, nombre_json, version, blanco=False, planes=False):
        self.nombre = nombre
        # planes: tiene planes de sueño y despertar (sleep_mode y wakeup_mode, por la nube)
        self.planes_nube = planes
        self.blanco = blanco  # True si además de color tiene modo blanco
        with open(ARCHIVO_DEVICES, encoding="utf-8") as f:
            d = next(x for x in json.load(f) if x["name"] == nombre_json)
        self.version = version or float(d["version"])  # None: la que anotó agregar_living.py
        self.datos = (d["id"], d["ip"], d["key"])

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

    def _nuevo(self):
        dev = tinytuya.BulbDevice(*self.datos)
        dev.set_version(self.version)
        return dev

    def _intentar(self, funcion):
        # La luz puede tardar en despertar: hasta 3 intentos con pausa
        for _ in range(3):
            resp = funcion(self._nuevo())
            if not (isinstance(resp, dict) and "Error" in resp):
                return resp
            time.sleep(1)
        raise NoResponde()

    def encender(self):
        self._intentar(lambda dev: dev.turn_on())

    def apagar(self):
        self._intentar(lambda dev: dev.turn_off())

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

        self._intentar(poner)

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

        self._intentar(poner)

    def modo_blanco(self):
        # DPS 21 = "white": vuelve a la temperatura (23) y brillo (22) que tenía
        self._intentar(lambda dev: dev.set_mode("white"))

    def modo_color(self):
        # DPS 21 = "colour": vuelve al último color guardado en la luz (24)
        self._intentar(lambda dev: dev.set_mode("colour"))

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

        self._intentar(poner)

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
        dps = self._intentar(lambda dev: dev.status()).get("dps", {})
        if "20" not in dps:
            raise NoResponde()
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

        def poner(dev):
            if not self._detectar(dev):
                return {"Error": "No se pudo detectar la luz"}
            dp, maximo = dev.dpset, dev.dpset["value_max"]
            # Por debajo del mínimo de la luz, tinytuya la apaga: no bajamos de ahí
            minimo = math.ceil(dp["value_min"] * 100 / maximo)
            brillo = max(estado["brillo"], minimo)
            if estado["modo"] == "blanco":
                valores = {
                    dp["mode"]: "white",                                   # DPS 21
                    dp["brightness"]: int(maximo * brillo // 100),         # DPS 22
                    dp["colourtemp"]: int(maximo * estado["temperatura"] // 100),  # DPS 23
                }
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

        self._intentar(poner)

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


LUCES = [
    LuzMagic("Cama", *leer_config("magic_ip")),
    LuzTuya("Velador", "velador", 3.4, blanco=True, planes=True),
    LuzTuya("Techo", "Smart Music Strip Light", 3.3),
]
try:
    # Compartida desde otra cuenta: está solo si se corrió agregar_living.py
    LUCES.append(LuzTuya("Living", "Living", None, blanco=True, planes=True))
except StopIteration:
    pass
