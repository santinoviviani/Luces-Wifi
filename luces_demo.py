"""Luces simuladas para ver la interfaz sin tocar las luces reales.

No lee devices.json ni manda nada a la red. Se usa con: python servidor.py --demo
Tiene lo mismo que luces_lib.py usa la interfaz (nombres, errores y métodos).
"""
import random, threading, time


class NoResponde(Exception):
    pass


class SinColor(NoResponde):
    pass


def validar_estado(estado, blanco):
    # Igual que luces_lib.validar_estado (acá no se importa luces_lib: leería devices.json)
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


class LuzDemo:
    tiene_color = True

    def __init__(self, nombre, blanco=False, responde=True, encendida=True,
                 modo="colour", color=(255, 120, 40), brillo=80, temperatura=30):
        self.nombre = nombre
        self.blanco = blanco
        self.responde = responde
        self._lock = threading.Lock()
        self._estado = {
            "encendida": encendida, "modo": modo, "color": list(color),
            "brillo": brillo, "temperatura": temperatura,
        }

    def _esperar(self):
        time.sleep(random.uniform(0.3, 1.2))  # como una luz real que tarda en contestar
        if not self.responde:
            time.sleep(2)
            raise NoResponde()

    def _cambiar(self, **valores):
        self._esperar()
        with self._lock:
            self._estado.update(valores)

    def encender(self):
        self._cambiar(encendida=True)

    def apagar(self):
        self._cambiar(encendida=False)

    def color(self, r, g, b):
        # Como en las luces reales: el color va a intensidad máxima y el brillo aparte
        mayor = max(r, g, b) or 255
        self._cambiar(encendida=True, modo="colour", color=[round(c * 255 / mayor) for c in (r, g, b)])

    def color_al_brillo(self, r, g, b):
        # Como en las luces reales: el color nuevo conserva el brillo que tenía la luz
        self.color(r, g, b)

    def brillo(self, porcentaje):
        self._cambiar(brillo=int(porcentaje))

    def modo_blanco(self):
        self._cambiar(encendida=True, modo="white")

    def modo_color(self):
        self._cambiar(encendida=True, modo="colour")

    def temperatura(self, porcentaje):
        self._cambiar(encendida=True, modo="white", temperatura=int(porcentaje))

    def aplicar_controles(self, estado):
        # Como en luces_lib: estado en formato común
        validar_estado(estado, self.blanco)
        if not estado["encendida"]:
            self.apagar()
        elif estado["modo"] == "blanco":
            self._cambiar(encendida=True, modo="white", brillo=estado["brillo"], temperatura=estado["temperatura"])
        else:
            self._cambiar(encendida=True, modo="colour", brillo=estado["brillo"], color=list(estado["color"]))

    def leer_controles(self):
        self._esperar()
        with self._lock:
            e = dict(self._estado, color=list(self._estado["color"]))
        if not self.blanco:
            e["temperatura"] = None
        return e


# Nombres genéricos de ejemplo: no son los de las luces reales (la demo sirve
# también para capturas que se suben al repo)
LUCES = [
    LuzDemo("Lámpara", color=(255, 57, 9), brillo=100),
    LuzDemo("Escritorio", blanco=True, modo="white", brillo=60, temperatura=20),
    LuzDemo("Repisa", color=(0, 210, 190), brillo=70),
    LuzDemo("Tira LED", encendida=False, color=(180, 60, 255), brillo=40),
    LuzDemo("Balcón (demo)", responde=False),
]

# Con qué arranca la demo si todavía no hay grupos ni moods guardados (en la carpeta temporal)
GRUPOS_INICIALES = [{"nombre": "Sala", "luces": ["Lámpara", "Repisa", "Tira LED"]}]
MOODS_INICIALES = [
    {"nombre": "Noche", "luces": {
        "Lámpara": {"encendida": True, "modo": "color", "color": [255, 57, 9], "brillo": 30},
        "Escritorio": {"encendida": False},
        "Repisa": {"encendida": False},
        "Tira LED": {"encendida": False},
    }},
    {"nombre": "Lectura", "luces": {
        "Escritorio": {"encendida": True, "modo": "blanco", "temperatura": 90, "brillo": 100},
    }},
]
