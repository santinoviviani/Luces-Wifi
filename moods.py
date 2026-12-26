import json, os, shutil
from concurrent.futures import ThreadPoolExecutor

from luces_lib import NoResponde

# En el celular los datos van en la carpeta privada de la app (HILIGHTS_DATOS); en la compu, acá
CARPETA = os.environ.get("HILIGHTS_DATOS") or os.path.dirname(os.path.abspath(__file__))
ARCHIVO_MOODS = os.path.join(CARPETA, "moods.json")

# Este módulo no lee ni escribe estado_luces.json: ese es de Prender/Apagar todas.
# Los moods usan su propio archivo y un formato común a todas las marcas
# (ver validar_estado en luces_lib.py).


# ---------- de lo que se lee de la luz a un estado de mood ----------

def estado_desde_controles(luz, controles):
    """Convierte lo que devuelve leer_controles() al formato común.
    Devuelve (estado, None) o (None, motivo) si ese estado no se puede guardar."""
    if not controles["encendida"]:
        return {"encendida": False}, None
    modo, brillo = controles.get("modo"), controles.get("brillo")
    if modo == "colour" and controles.get("color") and brillo:
        return {"encendida": True, "modo": "color", "color": list(controles["color"]), "brillo": brillo}, None
    if modo == "white" and luz.blanco and brillo and controles.get("temperatura") is not None:
        return {"encendida": True, "modo": "blanco", "temperatura": controles["temperatura"], "brillo": brillo}, None
    if modo in ("scene", "music"):
        return None, "en escena o música, no se puede guardar"
    if modo == "white" and not luz.blanco:
        return None, "en blanco, que la app no maneja en esta luz"
    if modo in ("colour", "white"):
        return None, "faltan datos, no se puede guardar"
    return None, "en un efecto, no se puede guardar"


def resumen(estado):
    if not estado["encendida"]:
        return "apagada"
    if estado["modo"] == "blanco":
        return f"blanco, brillo {estado['brillo']}%, temp {estado['temperatura']}%"
    r, g, b = estado["color"]
    return f"color {r},{g},{b}, brillo {estado['brillo']}%"


def leer_para_mood(luces):
    """Lee todas las luces a la vez. Devuelve una lista de (luz, estado, texto):
    estado es None si esa luz no se puede guardar, y texto dice por qué."""

    def una(luz):
        try:
            estado, motivo = estado_desde_controles(luz, luz.leer_controles())
        except NoResponde as e:
            return luz, None, getattr(e, "motivo", "no responde")
        except Exception as e:
            return luz, None, f"error: {e}"
        return luz, estado, motivo or resumen(estado)

    if not luces:
        return []
    with ThreadPoolExecutor(max_workers=len(luces)) as pool:
        return list(pool.map(una, luces))


# ---------- archivo ----------

class Moods:
    """Los moods guardados: nombre de cada luz y su estado, sin claves."""

    def __init__(self, archivo=ARCHIVO_MOODS, iniciales=None):
        self.archivo = archivo
        self.iniciales = iniciales or []  # la demo trae los suyos; la app real arranca sin moods
        self.aviso = None  # texto para mostrar si hubo un problema al cargar
        self._roto = False  # el archivo existe pero no se pudo leer
        self.lista = self._cargar()

    def _cargar(self):
        if not os.path.exists(self.archivo):
            # sin moods (o los de la demo) hasta que guardes el primero
            return [{"nombre": m["nombre"], "luces": dict(m["luces"])} for m in self.iniciales]
        try:
            with open(self.archivo, encoding="utf-8") as f:
                datos = json.load(f)
            lista = []
            for m in datos["moods"]:
                if not isinstance(m["luces"], dict):
                    raise TypeError()
                lista.append({"nombre": str(m["nombre"]), "luces": dict(m["luces"])})
        except (OSError, ValueError, KeyError, TypeError):
            # No lo pisamos ahora: se respalda en .bak al guardar el primer cambio
            self._roto = True
            self.aviso = "moods.json no se pudo leer: arranco sin moods"
            return []
        return lista

    def _escribir(self, lista):
        # Primero a un archivo temporal y después se reemplaza: si algo falla
        # a mitad de camino, moods.json no queda cortado
        temporal = self.archivo + ".tmp"
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump({"moods": lista}, f, indent=2, ensure_ascii=False)
        os.replace(temporal, self.archivo)

    def guardar(self):
        if self._roto:
            shutil.copyfile(self.archivo, self.archivo + ".bak")
            self._roto = False
        self._escribir(self.lista)

    # ---------- cambios ----------

    def buscar(self, nombre):
        return next((m for m in self.lista if m["nombre"] == nombre), None)

    def _validar_nombre(self, nombre, actual=None):
        nombre = nombre.strip()
        if not nombre:
            raise ValueError("El mood necesita un nombre")
        for m in self.lista:
            if m is not actual and m["nombre"].lower() == nombre.lower():
                raise ValueError(f'Ya hay un mood "{m["nombre"]}"')
        return nombre

    def crear(self, nombre, estados):
        """estados: {nombre de luz: estado en formato común}"""
        nombre = self._validar_nombre(nombre)
        if not estados:
            raise ValueError("Elegí al menos una luz")
        self.lista.append({"nombre": nombre, "luces": dict(estados)})
        self.guardar()

    def renombrar(self, nombre_actual, nombre):
        mood = self.buscar(nombre_actual)
        mood["nombre"] = self._validar_nombre(nombre, actual=mood)
        self.guardar()

    def ordenar(self, nombres):
        """Los moods en ese orden. Los que no estén en la lista quedan al final."""
        lugar = {n: i for i, n in enumerate(nombres)}
        self.lista.sort(key=lambda m: lugar.get(m["nombre"], len(lugar)))
        self.guardar()

    def borrar(self, nombre):
        self.lista.remove(self.buscar(nombre))
        self.guardar()


# ---------- aplicar ----------

def aplicar_mood(mood, luces_por_nombre):
    """Aplica el mood a todas sus luces a la vez. Si una falla, las demás siguen.
    Las luces que no están en el mood no se tocan.
    Devuelve (fallas, desconocidas): textos como "Techo (no responde)" y nombres."""
    pares = [(luces_por_nombre[n], e) for n, e in mood["luces"].items() if n in luces_por_nombre]
    desconocidas = [n for n in mood["luces"] if n not in luces_por_nombre]

    def una(par):
        luz, estado = par
        try:
            luz.aplicar_controles(estado)
            return None
        except NoResponde as e:
            return f"{luz.nombre} ({getattr(e, 'motivo', 'no responde')})"
        except ValueError as e:
            return f"{luz.nombre} (estado inválido: {e})"
        except Exception as e:
            return f"{luz.nombre} (error: {e})"

    fallas = []
    if pares:
        with ThreadPoolExecutor(max_workers=len(pares)) as pool:
            fallas = [f for f in pool.map(una, pares) if f]
    return fallas, desconocidas
