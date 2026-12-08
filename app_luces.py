import json, os, queue, threading
import tkinter as tk
from tkinter import colorchooser
from concurrent.futures import ThreadPoolExecutor

from luces_lib import LUCES, NoResponde

CARPETA = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_ESTADO = os.path.join(CARPETA, "estado_luces.json")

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
        # Volvemos a leer cada luz para que las filas muestren cómo quedaron
        for fila in filas:
            fila.leer()

    en_segundo_plano(trabajo, listo)


# ---------- ventana ----------

class Fila:
    def __init__(self, padre, luz, numero):
        self.luz = luz
        # Sube cada vez que tocás algo: una lectura vieja no pisa lo que hiciste
        self.version = 0
        tk.Label(padre, text=luz.nombre, width=14, anchor="w").grid(row=numero, column=0, padx=8, pady=6)
        self.estado = tk.Label(padre, text="—", width=16, anchor="w")
        self.estado.grid(row=numero, column=1)
        tk.Button(padre, text="Prender", command=self.prender).grid(row=numero, column=2, padx=2)
        tk.Button(padre, text="Apagar", command=self.apagar).grid(row=numero, column=3, padx=2)
        # Zona de color: el botón Color y, si la luz tiene blanco, el selector y la temperatura
        zona = tk.Frame(padre)
        zona.grid(row=numero, column=4, padx=2)
        self.boton_color = tk.Button(zona, text="Color", command=self.elegir_color)
        self.boton_color.pack(side="left")
        if luz.blanco:
            # Hasta que llegue la lectura, Color
            self.modo = tk.StringVar(value="colour")
            selector = tk.Frame(zona)
            selector.pack(side="left", before=self.boton_color, padx=(0, 6))
            for texto, valor in (("Blanco", "white"), ("Color", "colour")):
                tk.Radiobutton(
                    selector, text=texto, value=valor, variable=self.modo,
                    indicatoron=False, width=7, command=self.cambiar_modo,
                ).pack(side="left")
            # Izquierda = cálida (0), derecha = fría (100)
            self.deslizador_temp = tk.Scale(
                zona, from_=0, to=100, orient="horizontal", length=120,
                label="Cálida ← → Fría", showvalue=False,
            )
            self.deslizador_temp.set(50)
            self.deslizador_temp.bind("<ButtonRelease-1>", lambda evento: self.cambiar_temperatura())
        # Hasta que llegue la lectura, 100
        self.deslizador = tk.Scale(padre, from_=1, to=100, orient="horizontal", length=120, label="Brillo")
        self.deslizador.set(100)
        self.deslizador.grid(row=numero, column=5, padx=(8, 2))
        # Mandamos la orden al soltar, no en cada paso del arrastre
        self.deslizador.bind("<ButtonRelease-1>", lambda evento: self.cambiar_brillo())
        self.leer()

    def leer(self, solo_controles=False):
        # Cada fila lee en su propio hilo: una luz que no contesta no frena a las otras.
        # solo_controles: actualiza brillo/modo/temperatura sin tocar el texto de estado.
        if not solo_controles:
            self.estado.config(text="Consultando...")
        version = self.version

        def listo(controles, error):
            if self.version != version:
                return  # tocaste algo mientras leíamos: gana lo tuyo
            if error is not None:
                if not solo_controles:
                    self.estado.config(text=texto_error(error))
            else:
                self.aplicar(controles, solo_controles)

        en_segundo_plano(self.luz.leer_controles, listo)

    def aplicar(self, controles, solo_controles=False):
        # Mover los controles desde acá no manda órdenes (solo se mandan al soltar el mouse)
        if not solo_controles:
            self.estado.config(text="Prendida" if controles["encendida"] else "Apagada")
        if controles["brillo"] is None:
            self.deslizador.config(label="Brillo (sin dato)")
        else:
            self.deslizador.config(label="Brillo")
            self.deslizador.set(controles["brillo"])
        if self.luz.blanco:
            modo = controles.get("modo")
            # Escena o música: ningún modo marcado
            self.modo.set(modo if modo in ("white", "colour") else "")
            self.mostrar_modo()
            if controles.get("temperatura") is not None:
                self.deslizador_temp.set(controles["temperatura"])

    def accion(self, trabajo, texto_ok, despues=None):
        # despues: se llama solo si la orden salió bien
        self.version += 1
        self.estado.config(text="...")

        def listo(res, err):
            self.estado.config(text=texto_ok if err is None else texto_error(err))
            if err is None and despues:
                despues()

        en_segundo_plano(trabajo, listo)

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

    def mostrar_modo(self):
        # Blanco: deslizante de temperatura. Color (o escena/música): botón Color
        if self.modo.get() == "white":
            self.boton_color.pack_forget()
            self.deslizador_temp.pack(side="left")
        else:
            self.deslizador_temp.pack_forget()
            self.boton_color.pack(side="left")

    def cambiar_modo(self):
        self.mostrar_modo()
        # El brillo del blanco (DPS 22) y el del color (dentro del 24) son distintos:
        # después del cambio releemos la luz (solo lectura) para mostrar los del modo nuevo
        releer = lambda: self.leer(solo_controles=True)
        if self.modo.get() == "white":
            self.accion(self.luz.modo_blanco, "Modo blanco", despues=releer)
        else:
            self.accion(self.luz.modo_color, "Modo color", despues=releer)

    def cambiar_temperatura(self):
        p = self.deslizador_temp.get()
        self.accion(lambda: self.luz.temperatura(p), f"Blanco {p}% frío")

    def cambiar_brillo(self):
        p = self.deslizador.get()
        self.accion(lambda: self.luz.brillo(p), f"Brillo {p}%")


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