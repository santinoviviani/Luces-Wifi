"""El comedero de Tuya: cómo está y darle de comer. Va siempre por la nube (funciona a batería).

- Lo encuentra solo en la cuenta, por su categoría: no hace falta escribir su ID en ningún archivo.
- Lo único que manda es manual_feed (porciones). Una sola vez, sin reintentar: si la nube no
  contesta no se sabe si sirvió, y repetir podría servir doble.
- Las comidas programadas son horarios de la nube (Device Timer), como los de las luces Tuya, con
  manual_feed. Acá se interpretan y se arman; los escribe el servidor con los mismos resguardos.
- No entra en los grupos, los moods, «apagar todas» ni el Deshacer. El dato «switch» no se toca.
"""
import threading
import time

import horarios_tuya
from horarios_tuya import ErrorNube

CATEGORIA = "cwwsq"
PORCIONES = range(1, 13)
BATERIA_BAJA = 20
DESCANSO = 20  # segundos entre una orden y la siguiente

# Los bits de «fault», en orden
FALLAS = ("La comida se trabó.", "Queda poca comida.", "Se terminó la comida.",
          "Hay que cambiar el desecante.", "Queda poca batería.")


class NoSeMando(Exception):
    """No salió ninguna orden."""


class NoSeSabe(Exception):
    """La orden pudo haber llegado."""


def _entero(v):
    return v if type(v) is int else None


def vista(nombre, conectado, datos, horas):
    """Lo que muestra la pantalla. datos: {código: valor}; horas: {código: cuándo lo informó, en ms}."""
    bateria, fallas = _entero(datos.get("battery_percentage")), _entero(datos.get("fault")) or 0
    avisos = [t for k, t in enumerate(FALLAS) if fallas >> k & 1]
    if bateria is not None and bateria <= BATERIA_BAJA and FALLAS[4] not in avisos:
        avisos.append(FALLAS[4])
    porciones, cuando = _entero(datos.get("feed_report")), _entero(horas.get("feed_report"))
    return {"nombre": nombre, "conectado": bool(conectado), "bateria": bateria, "avisos": avisos,
            "sirviendo": datos.get("feed_state") == "feeding",
            "ultima": {"cuando": cuando, "porciones": porciones} if cuando and porciones else None}


# ---------- Comidas programadas ----------

def _porciones_de(h):
    f = h.get("functions")
    if isinstance(f, list) and len(f) == 1 and isinstance(f[0], dict) and f[0].get("code") == "manual_feed":
        n = f[0].get("value")
        return n if type(n) is int and n in PORCIONES else None
    return None


def comidas(lista, ahora):
    """Las filas de la pantalla, por hora. "n": su lugar en la lista de la nube."""
    filas = []
    for n, h in enumerate(lista):
        f, porciones = horarios_tuya.fila(h, ahora), _porciones_de(h)
        motivo = ("Hace algo más que dar de comer" if porciones is None else "No tiene hora" if f["hora"] is None
                  else "No se entienden sus días" if f["sin_dias"] else "")
        filas.append({"n": n, "porciones": porciones, "motivo": motivo, "editable": not motivo,
                      **{k: f[k] for k in ("hora", "dias", "texto_dias", "fecha", "activo", "vencido")}})
    return sorted(filas, key=lambda f: (f["hora"] or "99:99", f["n"]))


def _choca(lista, hora, dias, ahora, salvo=None):
    """¿Otra comida activa a esa misma hora, algún día en común? Serviría doble."""
    return any(c["n"] != salvo and c["activo"] and c["hora"] == hora and c["dias"]
               and any(a and b for a, b in zip(c["dias"], dias)) for c in comidas(lista, ahora))


def cuerpo_comida(lista, datos, ahora, n=None):
    """El cuerpo para crear (n = None) o editar una comida. datos: hora, dias y porciones.
    Errores: horarios_tuya.ErrorHorario."""
    Error = horarios_tuya.ErrorHorario
    porciones = datos.get("porciones")
    if type(porciones) is not int or porciones not in PORCIONES:
        raise Error(f"Las porciones van de {PORCIONES[0]} a {PORCIONES[-1]}.")
    pedido = {"hora": datos.get("hora"), "dias": datos.get("dias"), "prender": True}
    zona = horarios_tuya.zona(lista)
    if n is None:
        cuerpo = horarios_tuya.cuerpo_nuevo(pedido, zona, ahora)
        activa = True
    else:
        h = horarios_tuya.buscar(lista, n)
        if _porciones_de(h) is None:
            raise Error("Esa comida se edita en SmartLife. No se cambió nada.")
        # Se arma como el de una luz; abajo se le pone lo que hace
        cuerpo = horarios_tuya.cuerpo_editado({**h, "functions": [{"code": "switch_led", "value": True}]}, pedido, zona, ahora)
        activa = h.get("enable") is not False
    if not any(pedido["dias"]):
        raise Error("Elegí al menos un día.")
    if activa and _choca(lista, pedido["hora"], pedido["dias"], ahora, n):
        raise Error("Ya hay una comida a esa hora esos días: serviría doble. Cambiale las porciones a esa.")
    # SmartLife les pone la categoría "timer" a las suyas (leer_comedero.py, 26/12/2026)
    return {"category": "timer", **cuerpo, "functions": [{"code": "manual_feed", "value": porciones}]}


def controlar_prender(lista, n, ahora):
    c = next((c for c in comidas(lista, ahora) if c["n"] == n), None)
    if c and c["dias"] and _choca(lista, c["hora"], c["dias"], ahora, n):
        raise horarios_tuya.ErrorHorario("Ya hay otra comida activa a esa hora esos días: serviría doble.")


class Comedero:
    """El real. `nube` es nube_tuya (o uno inventado, en las pruebas)."""

    def __init__(self, nube):
        self.nube = nube
        self._encontrado = None  # (id, nombre): se busca una vez

    def _buscar(self):
        if self._encontrado is None:
            for d in self.nube.listar_dispositivos():
                if d["categoria"] == CATEGORIA:
                    self._encontrado = d["id"], d["nombre"] or "Comedero"
                    break
        return self._encontrado

    def leer(self):
        """La vista, o None si en la cuenta no hay ninguno. Errores: ErrorNube."""
        hallado = self._buscar()
        if hallado is None:
            return None
        id_, nombre = hallado
        conectado = self.nube.esta_conectado(id_)
        datos, horas = self.nube.leer_propiedades(id_)
        return vista(nombre, conectado, datos, horas)

    def servir(self, porciones):
        self.nube.dar_de_comer(self._buscar()[0], porciones)

    # Los mismos nombres que en las luces Tuya: el servidor los escribe igual
    @property
    def nombre(self):
        return self._buscar()[1] if self._buscar() else ""

    def leer_horarios_nube(self):
        return self.nube.leer_horarios(self._buscar()[0]) if self._buscar() else []

    def crear_horario_nube(self, cuerpo):
        return self.nube.crear_horario(self._buscar()[0], cuerpo)

    def editar_horario_nube(self, cuerpo):
        self.nube.editar_horario(self._buscar()[0], cuerpo)

    def estado_horario_nube(self, timer_id, activo):
        self.nube.estado_horario(self._buscar()[0], timer_id, activo)

    def borrar_horario_nube(self, timer_id):
        self.nube.borrar_horario(self._buscar()[0], timer_id)


class ComederoDemo:
    """Simulado: tarda unos segundos en servir. No habla con nadie."""

    def __init__(self, tarda=4, bateria=10):
        self.tarda, self.bateria, self.conectado = tarda, bateria, True
        self.ordenes, self.nombre, self._ids = [], "Comedero", 4
        self.lista = [{"timer_id": f"comida-{k}", "alias_name": "", "timezone_id": "America/Argentina/Buenos_Aires",
                       "time": t, "loops": "1111111", "date": "", "enable": True,
                       "functions": [{"code": "manual_feed", "value": 1}]}
                      for k, t in enumerate(("08:00", "12:00", "16:00", "21:00"), 1)]
        self._desde, self._ultima = None, (int(time.time() * 1000) - 2 * 3600 * 1000, 1)

    def leer(self):
        sirviendo = False
        if self._desde is not None:
            sirviendo = time.monotonic() - self._desde < self.tarda
            if not sirviendo:
                self._desde, self._ultima = None, (int(time.time() * 1000), self.ordenes[-1])
        return vista("Comedero", self.conectado,
                     {"battery_percentage": self.bateria, "fault": 0, "feed_report": self._ultima[1],
                      "feed_state": "feeding" if sirviendo else "standby"}, {"feed_report": self._ultima[0]})

    def servir(self, porciones):
        self.ordenes.append(porciones)
        self._desde = time.monotonic()

    # Como la nube real: crear lo deja activo y editar lo reactiva
    def leer_horarios_nube(self):
        return [dict(h) for h in self.lista]

    def _uno(self, timer_id):
        h = next((h for h in self.lista if h["timer_id"] == timer_id), None)
        if h is None:
            raise ErrorNube("Ese horario no existe. [demo]")
        return h

    def crear_horario_nube(self, cuerpo):
        self._ids += 1
        self.lista.append({**cuerpo, "timer_id": f"comida-{self._ids}", "enable": True})

    def editar_horario_nube(self, cuerpo):
        self._uno(cuerpo["timer_id"]).update(cuerpo, enable=True)

    def estado_horario_nube(self, timer_id, activo):
        self._uno(timer_id)["enable"] = activo

    def borrar_horario_nube(self, timer_id):
        self.lista.remove(self._uno(timer_id))


class Servidor:
    """Los resguardos: una orden por vez, nunca encima de otra, y mirando antes cómo está."""

    def __init__(self, comedero, reloj=time.monotonic):
        self.comedero, self.reloj = comedero, reloj
        self._candado = threading.Lock()
        self._ultima_orden = None

    def leer(self):
        return self.comedero.leer()

    def dar(self, porciones):
        """Manda la orden y devuelve cómo estaba antes. Errores: ValueError, NoSeMando, NoSeSabe."""
        if type(porciones) is not int or porciones not in PORCIONES:
            raise ValueError(f"Las porciones van de {PORCIONES[0]} a {PORCIONES[-1]}.")
        if not self._candado.acquire(blocking=False):
            raise NoSeMando("Ya se está mandando otra orden.")
        try:
            if self._ultima_orden is not None and self.reloj() - self._ultima_orden < DESCANSO:
                raise NoSeMando("Recién se le dio de comer: esperá unos segundos.")
            try:
                antes = self.comedero.leer()
            except ErrorNube as e:
                raise NoSeMando(f"No se pudo ver cómo está el comedero: {e}")
            if antes is None:
                raise NoSeMando("No hay un comedero en la cuenta.")
            if not antes["conectado"]:
                raise NoSeMando("El comedero está sin conexión.")
            if antes["sirviendo"]:
                raise NoSeMando("Ya está sirviendo.")
            self._ultima_orden = self.reloj()  # desde acá pudo haber salido
            try:
                self.comedero.servir(porciones)
            except ErrorNube as e:
                if e.tipo == "conexion":
                    raise NoSeSabe("La nube no contestó y no se sabe si sirvió. Mirá el plato antes de darle de nuevo.")
                self._ultima_orden = None  # la nube la rechazó
                raise NoSeMando(str(e))
            return antes
        finally:
            self._candado.release()
