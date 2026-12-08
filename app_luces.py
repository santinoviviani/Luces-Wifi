import json, os, queue, threading
import tkinter as tk
from tkinter import colorchooser, messagebox, simpledialog
from concurrent.futures import ThreadPoolExecutor

from luces_lib import LUCES, NoResponde
from grupos import Grupos, accion_grupo
from moods import Moods, aplicar_mood, leer_para_mood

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


class FilaGrupo:
    def __init__(self, padre, grupo, numero):
        self.grupo = grupo
        tk.Label(padre, text=grupo["nombre"], width=14, anchor="w").grid(row=numero, column=0, padx=8, pady=6)
        self.estado = tk.Label(padre, text="—", width=24, anchor="w", justify="left", wraplength=200)
        self.estado.grid(row=numero, column=1)
        tk.Button(padre, text="Prender", command=self.prender).grid(row=numero, column=2, padx=2)
        tk.Button(padre, text="Apagar", command=self.apagar).grid(row=numero, column=3, padx=2)
        tk.Button(padre, text="Color", command=self.elegir_color).grid(row=numero, column=4, padx=2)
        # No muestra un valor leído: cada luz del grupo puede tener uno distinto
        self.deslizador = tk.Scale(padre, from_=1, to=100, orient="horizontal", length=120, label="Brillo")
        self.deslizador.set(100)
        self.deslizador.grid(row=numero, column=5, padx=(8, 2))
        self.deslizador.bind("<ButtonRelease-1>", lambda evento: self.cambiar_brillo())
        tk.Button(padre, text="Editar", command=lambda: dialogo_grupo(grupo)).grid(row=numero, column=6, padx=(8, 2))
        tk.Button(padre, text="Borrar", command=self.borrar).grid(row=numero, column=7, padx=2)

    def accion(self, orden, texto_ok, necesita_color=False):
        nombres = self.grupo["luces"]
        luces = [LUCES_POR_NOMBRE[n] for n in nombres if n in LUCES_POR_NOMBRE]
        desconocidas = [n for n in nombres if n not in LUCES_POR_NOMBRE]
        self.estado.config(text="...")

        def listo(resultado, error):
            if not self.estado.winfo_exists():
                return  # el grupo se editó o borró mientras tanto
            partes = []
            if error is not None:
                partes.append("Error inesperado")
            else:
                fallas, salteadas = resultado
                if fallas:
                    partes.append("Falló: " + ", ".join(fallas))
                if salteadas:
                    partes.append("Salteada: " + ", ".join(salteadas))
            if desconocidas:
                partes.append("No existe: " + ", ".join(desconocidas))
            self.estado.config(text="; ".join(partes) or texto_ok)
            # Las filas de las luces vuelven a leer cómo quedaron
            for luz in luces:
                FILAS_POR_NOMBRE[luz.nombre].leer()

        en_segundo_plano(lambda: accion_grupo(luces, orden, necesita_color), listo)

    def prender(self):
        self.accion(lambda luz: luz.encender(), "Prendido")

    def apagar(self):
        self.accion(lambda luz: luz.apagar(), "Apagado")

    def elegir_color(self):
        elegido = colorchooser.askcolor(title=f"Color de {self.grupo['nombre']}")
        if elegido[0] is None:
            return
        r, g, b = (int(x) for x in elegido[0])
        self.accion(lambda luz: luz.color(r, g, b), f"Color {r},{g},{b}", necesita_color=True)

    def cambiar_brillo(self):
        p = self.deslizador.get()
        self.accion(lambda luz: luz.brillo(p), f"Brillo {p}%")

    def borrar(self):
        nombre = self.grupo["nombre"]
        if not messagebox.askyesno("Borrar grupo", f'¿Borrar el grupo "{nombre}"?'):
            return
        try:
            grupos.borrar(nombre)
        except OSError as e:
            messagebox.showerror("Borrar grupo", f"No se pudo guardar grupos.json: {e}")
            return
        dibujar_grupos()


def dialogo_grupo(grupo=None):
    # Sirve para crear (grupo=None) y para editar: nombre y una casilla por luz
    dialogo = tk.Toplevel(ventana)
    dialogo.title("Editar grupo" if grupo else "Nuevo grupo")
    dialogo.transient(ventana)
    dialogo.resizable(False, False)

    tk.Label(dialogo, text="Nombre").grid(row=0, column=0, padx=8, pady=(10, 4), sticky="w")
    nombre = tk.Entry(dialogo, width=24)
    nombre.grid(row=0, column=1, padx=8, pady=(10, 4))
    if grupo:
        nombre.insert(0, grupo["nombre"])

    tk.Label(dialogo, text="Luces").grid(row=1, column=0, padx=8, sticky="nw")
    marcas = {}
    casillas = tk.Frame(dialogo)
    casillas.grid(row=1, column=1, padx=8, sticky="w")
    for luz in LUCES:
        marcas[luz.nombre] = tk.BooleanVar(value=bool(grupo) and luz.nombre in grupo["luces"])
        tk.Checkbutton(casillas, text=luz.nombre, variable=marcas[luz.nombre]).pack(anchor="w")

    error = tk.Label(dialogo, text="", fg="red", wraplength=260, justify="left")
    error.grid(row=2, column=0, columnspan=2, padx=8, sticky="w")

    def guardar():
        elegidas = [n for n, v in marcas.items() if v.get()]
        try:
            if grupo:
                grupos.editar(grupo["nombre"], nombre.get(), elegidas)
            else:
                grupos.crear(nombre.get(), elegidas)
        except ValueError as e:
            error.config(text=str(e))
            return
        except OSError as e:
            error.config(text=f"No se pudo guardar grupos.json: {e}")
            return
        dialogo.destroy()
        dibujar_grupos()

    botones = tk.Frame(dialogo)
    botones.grid(row=3, column=0, columnspan=2, pady=10)
    tk.Button(botones, text="Guardar", command=guardar).pack(side="left", padx=6)
    tk.Button(botones, text="Cancelar", command=dialogo.destroy).pack(side="left", padx=6)
    nombre.focus_set()
    dialogo.grab_set()


def dibujar_grupos():
    for hijo in marco_grupos.winfo_children():
        hijo.destroy()
    for i, grupo in enumerate(grupos.lista):
        FilaGrupo(marco_grupos, grupo, i)
    tk.Button(marco_grupos, text="Nuevo grupo", command=dialogo_grupo).grid(
        row=len(grupos.lista), column=0, padx=8, pady=6, sticky="w",
    )


class FilaMood:
    def __init__(self, padre, mood, numero):
        self.mood = mood
        # Un toque en el nombre aplica el mood
        tk.Button(padre, text=mood["nombre"], width=14, command=self.aplicar).grid(row=numero, column=0, padx=8, pady=6)
        self.estado = tk.Label(padre, text="—", width=30, anchor="w", justify="left", wraplength=240)
        self.estado.grid(row=numero, column=1)
        tk.Button(padre, text="Renombrar", command=self.renombrar).grid(row=numero, column=2, padx=2)
        tk.Button(padre, text="Borrar", command=self.borrar).grid(row=numero, column=3, padx=2)

    def aplicar(self):
        afectadas = [n for n in self.mood["luces"] if n in FILAS_POR_NOMBRE]
        self.estado.config(text="...")

        def listo(resultado, error):
            if not self.estado.winfo_exists():
                return  # el mood se renombró o borró mientras tanto
            if error is not None:
                self.estado.config(text="Error inesperado")
            else:
                fallas, desconocidas = resultado
                partes = []
                if fallas:
                    partes.append("Falló: " + ", ".join(fallas))
                if desconocidas:
                    partes.append("No existe: " + ", ".join(desconocidas))
                self.estado.config(text="; ".join(partes) or "Aplicado")
            # Las filas de las luces vuelven a leer cómo quedaron
            for nombre in afectadas:
                FILAS_POR_NOMBRE[nombre].leer()

        en_segundo_plano(lambda: aplicar_mood(self.mood, LUCES_POR_NOMBRE), listo)

    def renombrar(self):
        actual = self.mood["nombre"]
        nuevo = simpledialog.askstring("Renombrar mood", "Nombre nuevo:", initialvalue=actual, parent=ventana)
        if nuevo is None:
            return
        try:
            moods.renombrar(actual, nuevo)
        except ValueError as e:
            messagebox.showerror("Renombrar mood", str(e))
            return
        except OSError as e:
            messagebox.showerror("Renombrar mood", f"No se pudo guardar moods.json: {e}")
            return
        dibujar_moods()

    def borrar(self):
        nombre = self.mood["nombre"]
        if not messagebox.askyesno("Borrar mood", f'¿Borrar el mood "{nombre}"?'):
            return
        try:
            moods.borrar(nombre)
        except OSError as e:
            messagebox.showerror("Borrar mood", f"No se pudo guardar moods.json: {e}")
            return
        dibujar_moods()


def guardar_como_mood():
    # Primero leemos todas las luces (en segundo plano) y después abrimos el diálogo
    boton_guardar_mood.config(state="disabled", text="Leyendo luces...")

    def listo(lecturas, error):
        if boton_guardar_mood.winfo_exists():
            boton_guardar_mood.config(state="normal", text="Guardar como mood")
        if error is not None:
            messagebox.showerror("Guardar como mood", "No se pudieron leer las luces")
            return
        dialogo_mood(lecturas)

    en_segundo_plano(lambda: leer_para_mood(LUCES), listo)


def dialogo_mood(lecturas):
    dialogo = tk.Toplevel(ventana)
    dialogo.title("Guardar como mood")
    dialogo.transient(ventana)
    dialogo.resizable(False, False)

    tk.Label(dialogo, text="Nombre").grid(row=0, column=0, padx=8, pady=(10, 4), sticky="w")
    nombre = tk.Entry(dialogo, width=24)
    nombre.grid(row=0, column=1, padx=8, pady=(10, 4), sticky="w")

    tk.Label(dialogo, text="Luces").grid(row=1, column=0, padx=8, sticky="nw")
    casillas = tk.Frame(dialogo)
    casillas.grid(row=1, column=1, padx=8, sticky="w")
    marcas = {}  # nombre de luz -> (marca, estado), solo las que se pueden guardar
    for luz, estado, texto in lecturas:
        # Las que no se pueden guardar (efecto, no responde...) quedan deshabilitadas
        marca = tk.BooleanVar(value=estado is not None)
        tk.Checkbutton(
            casillas, text=f"{luz.nombre}: {texto}", variable=marca,
            state="normal" if estado is not None else "disabled",
        ).pack(anchor="w")
        if estado is not None:
            marcas[luz.nombre] = (marca, estado)

    error = tk.Label(dialogo, text="", fg="red", wraplength=300, justify="left")
    error.grid(row=2, column=0, columnspan=2, padx=8, sticky="w")

    def guardar():
        estados = {n: e for n, (m, e) in marcas.items() if m.get()}
        try:
            moods.crear(nombre.get(), estados)
        except ValueError as e:
            error.config(text=str(e))
            return
        except OSError as e:
            error.config(text=f"No se pudo guardar moods.json: {e}")
            return
        dialogo.destroy()
        dibujar_moods()

    botones = tk.Frame(dialogo)
    botones.grid(row=3, column=0, columnspan=2, pady=10)
    tk.Button(botones, text="Guardar", command=guardar).pack(side="left", padx=6)
    tk.Button(botones, text="Cancelar", command=dialogo.destroy).pack(side="left", padx=6)
    nombre.focus_set()
    dialogo.grab_set()


def dibujar_moods():
    global boton_guardar_mood
    for hijo in marco_moods.winfo_children():
        hijo.destroy()
    for i, mood in enumerate(moods.lista):
        FilaMood(marco_moods, mood, i)
    boton_guardar_mood = tk.Button(marco_moods, text="Guardar como mood", command=guardar_como_mood)
    boton_guardar_mood.grid(row=len(moods.lista), column=0, padx=8, pady=6, sticky="w")


ventana = tk.Tk()
ventana.title("Luces WiFi")

marco = tk.Frame(ventana)
marco.pack(padx=12, pady=12)
filas = [Fila(marco, luz, i) for i, luz in enumerate(LUCES)]
LUCES_POR_NOMBRE = {luz.nombre: luz for luz in LUCES}
FILAS_POR_NOMBRE = {fila.luz.nombre: fila for fila in filas}

grupos = Grupos(LUCES_POR_NOMBRE)
marco_grupos = tk.LabelFrame(ventana, text="Grupos")
marco_grupos.pack(padx=12, pady=(0, 12), fill="x")
dibujar_grupos()

# Moods arriba de las luces. Usan moods.json, nunca estado_luces.json
moods = Moods()
marco_moods = tk.LabelFrame(ventana, text="Moods")
marco_moods.pack(padx=12, pady=(12, 0), fill="x", before=marco)
dibujar_moods()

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
avisos = [a for a in (grupos.aviso, moods.aviso) if a]
if avisos:
    mensaje.config(text=" · ".join(avisos))

procesar_cola()
ventana.mainloop()