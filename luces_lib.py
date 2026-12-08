import json, os, re, subprocess, sys, time

import tinytuya

CARPETA = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_DEVICES = os.path.join(CARPETA, "devices.json")

MAGIC_IP = "192.168.0.80"
CLAVES_TUYA = ("20", "21", "22", "23", "24")


class NoResponde(Exception):
    pass


class LuzMagic:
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
        m = re.search(r"\b(ON|OFF)\b.*?Color: \((\d+), (\d+), (\d+)\)", salida)
        if not m:
            raise NoResponde()
        return {
            "encendida": m.group(1) == "ON",
            "color": [int(m.group(2)), int(m.group(3)), int(m.group(4))],
        }

    def restaurar(self, estado):
        if estado["encendida"]:
            r, g, b = estado["color"]
            self.color(r, g, b)
            self.encender()
        else:
            self.apagar()


class LuzTuya:
    def __init__(self, nombre, nombre_json, version):
        self.nombre = nombre
        self.version = version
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

    def leer_estado(self):
        resp = self._intentar(lambda dev: dev.status())
        dps = resp.get("dps", {})
        return {
            "encendida": bool(dps.get("20")),
            "dps": {k: dps[k] for k in CLAVES_TUYA if k in dps},
        }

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
    LuzMagic("Magic Home", MAGIC_IP),
    LuzTuya("Velador", "velador", 3.4),
    LuzTuya("Techo", "Smart Music Strip Light", 3.3),
]
