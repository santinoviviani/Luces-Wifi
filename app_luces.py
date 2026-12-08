import json, os, queue, re, subprocess, sys, threading, time
import tkinter as tk
from tkinter import colorchooser
from concurrent.futures import ThreadPoolExecutor

import tinytuya

CARPETA = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_DEVICES = os.path.join(CARPETA, "devices.json")
ARCHIVO_ESTADO = os.path.join(CARPETA, "estado_luces.json")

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

# ---------- estado guardado ----------

def cargar_estado():
    try:
        with open(ARCHIVO_ESTADO, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def guardar_estado(datos):
    with open(ARCHIVO_ESTADO, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2)


# ---------- trabajo en segundo plano ----------

cola = queue.Queue()


def en_segundo_plano(trabajo, listo):
    def correr():
        try:
            resultado, error = trabajo(), None
        except Exception as e:
            resultado, error = None, e
        cola.put(lambda: listo(resultado, error))
    threading.Thread(target=correr, daemon=True).start()


def procesar_cola():
    while not cola.empty():
        cola.get()()
    ventana.after(100, procesar_cola)


def texto_error(e):
    return "No responde" if isinstance(e, NoResponde) else "Error"


# ---------- botones de todas las luces ----------

def leer_seguro(luz):
    try:
        return luz.leer_estado()
    except Exception:
        return None


def apagar_seguro(luz):
    try:
        luz.apagar()
        return True
    except Exception:
        return False


def trabajo_apagar_todas():
    with ThreadPoolExecutor() as pool:
        estados = list(pool.map(leer_seguro, LUCES))
        # Si ninguna estaba prendida, no pisamos el estado guardado
        if any(e and e["encendida"] for e in estados):
            guardado = cargar_estado()
            for luz, e in zip(LUCES, estados):
                if e is not None:
                    guardado[luz.nombre] = e
            guardar_estado(guardado)
        resultados = list(pool.map(apagar_seguro, LUCES))
    return [l.nombre for l, ok in zip(LUCES, resultados) if not ok]


def trabajo_prender_todas():
    guardado = cargar_estado()
    if not guardado:
        raise ValueError("Todavía no hay estado guardado: usá Apagar todas primero")

    def restaurar_seguro(luz):
        if luz.nombre not in guardado:
            return "sin estado guardado"
        try:
            luz.restaurar(guardado[luz.nombre])
            return None
        except NoResponde:
            return "no responde"
        except Exception as e:
            return f"error: {e}"

    with ThreadPoolExecutor() as pool:
        resultados = list(pool.map(restaurar_seguro, LUCES))
    return [f"{l.nombre} ({motivo})" for l, motivo in zip(LUCES, resultados) if motivo]


def accion_todas(trabajo, texto_inicio, texto_ok):
    mensaje.config(text=texto_inicio)

    def listo(fallaron, error):
        if isinstance(error, ValueError):
            mensaje.config(text=str(error))
        elif error is not None:
            mensaje.config(text="Error inesperado")
        elif fallaron:
            mensaje.config(text="Problemas: " + ", ".join(fallaron))
        else:
            mensaje.config(text=texto_ok)

    en_segundo_plano(trabajo, listo)


# ---------- ventana ----------

class Fila:
    def __init__(self, padre, luz, numero):
        self.luz = luz
        tk.Label(padre, text=luz.nombre, width=14, anchor="w").grid(row=numero, column=0, padx=8, pady=6)
        self.estado = tk.Label(padre, text="—", width=16, anchor="w")
        self.estado.grid(row=numero, column=1)
        tk.Button(padre, text="Prender", command=self.prender).grid(row=numero, column=2, padx=2)
        tk.Button(padre, text="Apagar", command=self.apagar).grid(row=numero, column=3, padx=2)
        tk.Button(padre, text="Color", command=self.elegir_color).grid(row=numero, column=4, padx=2)

    def accion(self, trabajo, texto_ok):
        self.estado.config(text="...")
        en_segundo_plano(
            trabajo,
            lambda res, err: self.estado.config(text=texto_ok if err is None else texto_error(err)),
        )

    def prender(self):
        self.accion(self.luz.encender, "Prendida")

    def apagar(self):
        self.accion(self.luz.apagar, "Apagada")

    def elegir_color(self):
        elegido = colorchooser.askcolor(title=f"Color de {self.luz.nombre}")
        if elegido[0] is None:
            return
        r, g, b = (int(x) for x in elegido[0])
        self.accion(lambda: self.luz.color(r, g, b), f"Color {r},{g},{b}")


ventana = tk.Tk()
ventana.title("Luces WiFi")

marco = tk.Frame(ventana)
marco.pack(padx=12, pady=12)
filas = [Fila(marco, luz, i) for i, luz in enumerate(LUCES)]

barra = tk.Frame(ventana)
barra.pack(pady=(0, 6))
tk.Button(
    barra, text="Apagar todas",
    command=lambda: accion_todas(trabajo_apagar_todas, "Guardando estado y apagando...", "Todas apagadas"),
).pack(side="left", padx=6)
tk.Button(
    barra, text="Prender todas",
    command=lambda: accion_todas(trabajo_prender_todas, "Restaurando...", "Todas restauradas"),
).pack(side="left", padx=6)

mensaje = tk.Label(ventana, text="", anchor="w")
mensaje.pack(padx=12, pady=(0, 10), fill="x")

procesar_cola()
ventana.mainloop()