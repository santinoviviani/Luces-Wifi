import json, math, os, re, subprocess, sys, time

import tinytuya

CARPETA = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_DEVICES = os.path.join(CARPETA, "devices.json")

MAGIC_IP = "192.168.0.80"
CLAVES_TUYA = ("20", "21", "22", "23", "24")


class NoResponde(Exception):
    pass


class SinColor(NoResponde):
    # La luz contestó, pero no informó su color (por ejemplo, está en un efecto).
    # Es un NoResponde para que todo lo que ya lo atrapaba siga igual.
    pass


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


class LuzMagic:
    blanco = False  # solo color
    tiene_color = True

    def __init__(self, nombre, ip):
        self.nombre = nombre
        self.ip = ip

    def _comando(self, *args):
        try:
            r = subprocess.run(
                [sys.executable, "-m", "flux_led.fluxled", self.ip, *args],
                capture_output=True, text=True, timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise NoResponde()
        salida = r.stdout + r.stderr
        if "Error" in salida:
            raise NoResponde()
        return salida

    def encender(self):
        self._comando("--on")

    def apagar(self):
        self._comando("--off")

    def color(self, r, g, b):
        self._comando("-c", f"{r},{g},{b}")

    def leer_estado(self):
        salida = self._comando("-i")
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
        salida = self._comando("-i")
        p = re.search(r"\b(ON|OFF)\b", salida)
        if not p:
            raise NoResponde()
        controles = {"encendida": p.group(1) == "ON", "brillo": None}
        m = re.search(r"Color: \((\d+), (\d+), (\d+)\)", salida)
        if m:
            b = re.search(r"Brightness: (\d+)%", salida)
            if b:
                brillo = int(b.group(1))
            else:
                # Misma cuenta que brillo(): el canal más fuerte manda
                brillo = round(max(int(x) for x in m.groups()) * 100 / 255)
            controles["brillo"] = max(1, min(100, brillo))
        return controles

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

    def __init__(self, nombre, nombre_json, version, blanco=False):
        self.nombre = nombre
        self.version = version
        self.blanco = blanco  # True si además de color tiene modo blanco
        with open(ARCHIVO_DEVICES, encoding="utf-8") as f:
            d = next(x for x in json.load(f) if x["name"] == nombre_json)
        self.datos = (d["id"], d["ip"], d["key"])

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
        controles = {"encendida": bool(dps["20"]), "brillo": None, "modo": modo, "temperatura": None}
        try:
            if modo == "white" and "22" in dps:
                controles["brillo"] = mil_a_porcentaje(dps["22"], 1)
            elif modo == "colour" and isinstance(dps.get("24"), str) and len(dps["24"]) == 12:
                controles["brillo"] = mil_a_porcentaje(int(dps["24"][8:12], 16), 1)
            if "23" in dps:
                controles["temperatura"] = mil_a_porcentaje(dps["23"], 0)
        except (TypeError, ValueError):
            pass  # formato raro: esos controles quedan sin dato
        return controles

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
    LuzMagic("Cama", MAGIC_IP),
    LuzTuya("Velador", "velador", 3.4, blanco=True),
    LuzTuya("Techo", "Smart Music Strip Light", 3.3),
]
