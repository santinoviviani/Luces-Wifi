import json, os, shutil
from concurrent.futures import ThreadPoolExecutor

from luces_lib import NoResponde, SinColor

# En el celular los datos van en la carpeta privada de la app (HILIGHTS_DATOS); en la compu, acá
CARPETA = os.environ.get("HILIGHTS_DATOS") or os.path.dirname(os.path.abspath(__file__))
ARCHIVO_GRUPOS = os.path.join(CARPETA, "grupos.json")

# Se crea solo si no existe grupos.json
GRUPOS_INICIALES = [{"nombre": "Pieza", "luces": ["Velador", "Techo", "Cama"]}]


class Grupos:
    """Los grupos guardados: solo nombres de grupos y de luces, sin claves."""

    def __init__(self, luces_conocidas, archivo=ARCHIVO_GRUPOS, iniciales=None):
        self.luces_conocidas = list(luces_conocidas)
        self.archivo = archivo
        self.iniciales = GRUPOS_INICIALES if iniciales is None else iniciales  # la demo trae los suyos
        self.aviso = None  # texto para mostrar si hubo un problema al cargar
        self._roto = False  # el archivo existe pero no se pudo leer
        self.lista = self._cargar()

    # ---------- archivo ----------

    def _cargar(self):
        if not os.path.exists(self.archivo):
            lista = [dict(g, luces=list(g["luces"])) for g in self.iniciales]
            try:
                self._escribir(lista)
            except OSError:
                self.aviso = "No se pudo crear grupos.json: los grupos no se van a guardar"
            return lista
        try:
            with open(self.archivo, encoding="utf-8") as f:
                datos = json.load(f)
            lista = [
                {"nombre": str(g["nombre"]), "luces": [str(n) for n in g["luces"]]}
                for g in datos["grupos"]
            ]
        except (OSError, ValueError, KeyError, TypeError):
            # No lo pisamos ahora: se respalda en .bak al guardar el primer cambio
            self._roto = True
            self.aviso = "grupos.json no se pudo leer: arranco con el grupo Pieza"
            return [dict(g, luces=list(g["luces"])) for g in self.iniciales]
        return lista

    def _escribir(self, lista):
        # Primero a un archivo temporal y después se reemplaza: si algo falla
        # a mitad de camino, grupos.json no queda cortado
        temporal = self.archivo + ".tmp"
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump({"grupos": lista}, f, indent=2, ensure_ascii=False)
        os.replace(temporal, self.archivo)

    def guardar(self):
        if self._roto:
            shutil.copyfile(self.archivo, self.archivo + ".bak")
            self._roto = False
        self._escribir(self.lista)

    # ---------- cambios ----------

    def buscar(self, nombre):
        return next((g for g in self.lista if g["nombre"] == nombre), None)

    def _validar(self, nombre, luces, actual=None):
        nombre = nombre.strip()
        if not nombre:
            raise ValueError("El grupo necesita un nombre")
        for g in self.lista:
            if g is not actual and g["nombre"].lower() == nombre.lower():
                raise ValueError(f'Ya hay un grupo "{g["nombre"]}"')
        if not luces:
            raise ValueError("Elegí al menos una luz")
        # Mismo orden que la lista de luces de la app
        return nombre, [n for n in self.luces_conocidas if n in luces]

    def crear(self, nombre, luces):
        nombre, luces = self._validar(nombre, luces)
        self.lista.append({"nombre": nombre, "luces": luces})
        self.guardar()

    def editar(self, nombre_actual, nombre, luces):
        grupo = self.buscar(nombre_actual)
        nombre, luces = self._validar(nombre, luces, actual=grupo)
        grupo["nombre"], grupo["luces"] = nombre, luces
        self.guardar()

    def borrar(self, nombre):
        self.lista.remove(self.buscar(nombre))
        self.guardar()


# ---------- órdenes a todas las luces de un grupo ----------

def accion_grupo(luces, orden, necesita_color=False):
    """Corre orden(luz) en todas las luces a la vez. Si una falla, las demás siguen.
    Devuelve (fallas, salteadas): listas de textos como "Techo (no responde)"."""

    def una(luz):
        if necesita_color and not luz.tiene_color:
            return "salteada", "no tiene color"
        try:
            orden(luz)
            return None
        except SinColor:
            # Solo pasa con el brillo de la Cama en un efecto: contesta pero no da su color
            return "falla", "no se pudo ajustar el brillo"
        except NoResponde as e:
            return "falla", getattr(e, "motivo", "no responde")
        except Exception as e:
            return "falla", f"error: {e}"

    fallas, salteadas = [], []
    if not luces:
        return fallas, salteadas
    with ThreadPoolExecutor(max_workers=len(luces)) as pool:
        for luz, r in zip(luces, pool.map(una, luces)):
            if r:
                tipo, motivo = r
                (fallas if tipo == "falla" else salteadas).append(f"{luz.nombre} ({motivo})")
    return fallas, salteadas
