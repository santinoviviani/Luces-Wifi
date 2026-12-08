"""Luces simuladas para ver la interfaz sin tocar las luces reales.

No lee devices.json ni manda nada a la red. Se usa con: python servidor.py --demo
Tiene lo mismo que luces_lib.py usa la interfaz (nombres, errores y métodos).
"""
import random, threading, time


class NoResponde(Exception):
    pass


class SinColor(NoResponde):
    pass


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

    def brillo(self, porcentaje):
        self._cambiar(brillo=int(porcentaje))

    def modo_blanco(self):
        self._cambiar(encendida=True, modo="white")

    def modo_color(self):
        self._cambiar(encendida=True, modo="colour")

    def temperatura(self, porcentaje):
        self._cambiar(encendida=True, modo="white", temperatura=int(porcentaje))

    def leer_controles(self):
        self._esperar()
        with self._lock:
            e = dict(self._estado, color=list(self._estado["color"]))
        if not self.blanco:
            e["temperatura"] = None
        return e


LUCES = [
    LuzDemo("Cama", color=(255, 57, 9), brillo=100),
    LuzDemo("Velador", blanco=True, modo="white", brillo=60, temperatura=20),
    LuzDemo("Techo", encendida=False, color=(180, 60, 255), brillo=40),
    LuzDemo("Living (demo)", responde=False),
]
