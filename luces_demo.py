"""Luces simuladas para ver la interfaz sin tocar las luces reales.

No lee devices.json ni manda nada a la red. Se usa con: python servidor.py --demo
Tiene lo mismo que luces_lib.py usa la interfaz (nombres, errores y métodos).
"""
import datetime, random, threading, time

from flux_led.protocol import ProtocolLEDENET8Byte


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
                 modo="colour", color=(255, 120, 40), brillo=80, temperatura=30,
                 horarios=None, nube=None):
        self.nombre = nombre
        # Horarios de la nube de Tuya (simulados, solo lectura): una lista como la que
        # devuelve la nube, o "permisos" para simular un error de permisos
        self._nube = nube
        self.horarios_nube = nube is not None
        if self.horarios_nube:
            self.pausa_en_luz = True
        # Horarios como los manda una Magic Home (bytes crudos); None = la luz no tiene
        self._horarios = horarios
        self.tiene_horarios = horarios is not None
        self._desfase = datetime.timedelta(minutes=-3)  # reloj simulado, unos minutos atrasado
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

    def leer_horarios(self):
        # Como luces_lib.LuzMagic.leer_horarios: bytes crudos y reloj simulado
        self._esperar()
        with self._lock:
            reloj = datetime.datetime.now() + self._desfase
            # Protocolo de 14 bytes por horario, como muchas Magic Home; con canal blanco
            # para que la demo muestre esa opción
            return {"crudos": [bytes(h) for h in self._horarios], "reloj": reloj,
                    "protocolo": ProtocolLEDENET8Byte(), "admite_blanco": True}

    def leer_horarios_nube(self):
        # Como luces_lib.LuzTuya.leer_horarios_nube: el "result" de la nube, simulado.
        # La nube contesta aunque la luz no responda en la red local
        time.sleep(random.uniform(0.3, 1.2))
        from horarios_tuya import ErrorNube
        if self._nube == "permisos":
            raise ErrorNube("Sin permisos para leer los horarios en la nube: revisá Device Timer e IoT Core en la "
                            "plataforma de Tuya y que la cuenta de SmartLife esté vinculada "
                            "(código 1106: permission deny). [demo]", "permisos")
        return [dict(h) for h in self._nube]

    def mandar_horarios(self, lista):
        # Como luces_lib.LuzMagic.mandar_horarios: arma el mensaje con la misma función
        # de flux_led que usa sendTimers y guarda en la luz simulada lo que quedaría
        self._esperar()
        protocolo = ProtocolLEDENET8Byte()
        mensaje = protocolo.construct_set_timers(list(lista))
        largo = protocolo.timer_len
        with self._lock:
            self._horarios = [bytes(mensaje[1 + i * largo:1 + (i + 1) * largo])
                              for i in range(protocolo.timer_count)]

    def poner_en_hora(self):
        # Como luces_lib.LuzMagic.poner_en_hora: el reloj simulado pasa a la hora de la compu
        self._esperar()
        with self._lock:
            self._desfase = datetime.timedelta(0)
            return datetime.datetime.now()

    def leer_controles(self):
        self._esperar()
        with self._lock:
            e = dict(self._estado, color=list(self._estado["color"]))
        if not self.blanco:
            e["temperatura"] = None
        return e


# Horarios de ejemplo con el formato de bytes de la Magic Home (ver horarios.py):
# activo, año, mes, día, hora, minuto, 0, días, acción, rojo, verde, azul, blanco, prender/apagar
HORARIOS_DEMO = [
    # 07:00 de lunes a viernes: prender en naranja
    [0xF0, 0, 0, 0, 7, 0, 0, 0x3E, 0x61, 255, 140, 40, 0, 0xF0],
    # 22:30 todos los días: atardecer de 30 minutos, del 100 % al 0 %
    [0xF0, 0, 0, 0, 22, 30, 0, 0xFE, 0xA2, 30, 255, 0, 0, 0xF0],
    # Una sola vez, 24/12/2026 a las 20:15: blanco cálido al 60 %
    [0xF0, 26, 12, 24, 20, 15, 0, 0x00, 0x61, 0, 0, 0, 153, 0xF0],
    # 01:00 viernes, sábado y domingo: apagar
    [0xF0, 0, 0, 0, 1, 0, 0, 0xE0, 0, 0, 0, 0, 0, 0x0F],
    # Desactivado pero con datos guardados (06:45 de lunes a viernes, verde): flux_led lo
    # trata como vacío y lo borraría al escribir, así que la app bloquea si se perdería
    [0x0F, 0, 0, 0, 6, 45, 0, 0x3E, 0x61, 0, 255, 0, 0, 0xF0],
    # 09:15 los lunes, con un código de acción que no existe: "no se pudo interpretar"
    [0xF0, 0, 0, 0, 9, 15, 0, 0x02, 0x7F, 10, 20, 30, 0, 0xF0],
]

# Una segunda luz con horarios, todos limpios (se puede editar sin bloqueos)
HORARIOS_DEMO_2 = [
    # 19:00 de lunes a viernes: prender como estaba (modo "default" de flux_led: acción 0x00, sin color)
    [0xF0, 0, 0, 0, 19, 0, 0, 0x3E, 0x00, 0, 0, 0, 0, 0xF0],
    # 23:30 todos los días: apagar
    [0xF0, 0, 0, 0, 23, 30, 0, 0xFE, 0, 0, 0, 0, 0, 0x0F],
    # 08:00 sábado y domingo: prender en azul
    [0xF0, 0, 0, 0, 8, 0, 0, 0xC0, 0x61, 0, 80, 255, 0, 0xF0],
    [0x0F, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    [0x0F, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    [0x0F, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
]

# Una tercera luz para ver lugares que se corren y se borran al escribir: flux_led quita
# los vacíos y los de "una vez" ya vencidos y corre los demás hacia arriba
HORARIOS_DEMO_3 = [
    [0x0F, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    # 07:30 de lunes a viernes: prender en turquesa
    [0xF0, 0, 0, 0, 7, 30, 0, 0x3E, 0x61, 0, 210, 190, 0, 0xF0],
    # Una sola vez, 05/01/2025 a las 21:00 (ya pasó): apagar
    [0xF0, 25, 1, 5, 21, 0, 0, 0x00, 0, 0, 0, 0, 0, 0x0F],
    # 23:00 todos los días: apagar
    [0xF0, 0, 0, 0, 23, 0, 0, 0xFE, 0, 0, 0, 0, 0, 0x0F],
    [0x0F, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    [0x0F, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
]

# Horarios de la nube de Tuya para la demo (como los devuelve GET /v2.0/cloud/timer/device/{id})
HORARIOS_NUBE_DEMO = [
    {"time": "07:15", "loops": "0111110", "date": "", "enable": True,
     "functions": [{"code": "switch_led", "value": True}]},
    {"time": "23:45", "loops": "1111111", "date": "", "enable": True,
     "functions": [{"code": "switch_led", "value": False}]},
    {"time": "19:30", "loops": "1000001", "date": "", "enable": False,
     "functions": [{"code": "switch_led", "value": True}]},
    {"time": "21:00", "loops": "0000000", "date": "20251130", "enable": True,
     "functions": [{"code": "switch_led", "value": False}]},
    {"time": "18:00", "loops": "0000010", "date": "", "enable": True,
     "functions": [{"code": "switch_led", "value": True}, {"code": "colour_data_v2", "value": "{...}"}]},
]

# Nombres genéricos de ejemplo: no son los de las luces reales (la demo sirve
# también para capturas que se suben al repo)
LUCES = [
    LuzDemo("Lámpara", color=(255, 57, 9), brillo=100, horarios=HORARIOS_DEMO),
    LuzDemo("Escritorio", blanco=True, modo="white", brillo=60, temperatura=20, nube=HORARIOS_NUBE_DEMO),
    LuzDemo("Repisa", color=(0, 210, 190), brillo=70, horarios=HORARIOS_DEMO_3),
    LuzDemo("Tira LED", encendida=False, color=(180, 60, 255), brillo=40, horarios=HORARIOS_DEMO_2),
    LuzDemo("Balcón (demo)", responde=False, nube="permisos"),  # horarios de la nube: error de permisos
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
