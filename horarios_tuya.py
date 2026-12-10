"""Interpreta los horarios de las luces Tuya que devuelve la nube (solo lectura).

No se conecta a nada: recibe el "result" de GET /v2.0/cloud/timer/device/{id} y arma
las filas para la pantalla. Nunca incluye IDs (ni del dispositivo ni de los horarios).

Campos de la nube (documentación de Tuya, "Query Scheduled Task"):
  time "HH:MM", loops "1111111" (7 dígitos, empieza el domingo; 1 = ese día),
  date "YYYYMMDD" (para los de una sola vez), functions [{code, value}], enable (bool).
"""
import datetime

import horarios

OTRO = "Otro (editar en SmartLife)"


class ErrorNube(Exception):
    """Error al leer la nube. El texto es para la pantalla: no lleva claves, IDs ni URLs.
    tipo: "config" (faltan claves o están mal), "permisos", "conexion", "formato" u "otro"."""

    def __init__(self, texto, tipo="otro"):
        super().__init__(texto)
        self.tipo = tipo


def lista_de_horarios(resultado):
    """La documentación dice que "result" es una lista. Si viniera agrupado en un objeto,
    se juntan las listas de adentro. Si no se entiende, ErrorNube."""
    if resultado is None:
        return []
    if isinstance(resultado, list):
        return [h for h in resultado if isinstance(h, dict)]
    if isinstance(resultado, dict):
        juntos, hay_listas = [], False
        for valor in resultado.values():
            if isinstance(valor, list):
                hay_listas = True
                for x in valor:
                    if isinstance(x, dict) and isinstance(x.get("timers"), list):
                        juntos.extend(t for t in x["timers"] if isinstance(t, dict))
                    elif isinstance(x, dict):
                        juntos.append(x)
        if hay_listas:
            return juntos
    raise ErrorNube("La nube respondió con un formato de horarios que la app no conoce.", "formato")


def _mascara(loops):
    """loops de Tuya (domingo primero) → máscara de días como la de la Magic Home."""
    loops = str(loops or "")
    if len(loops) != 7 or not set(loops) <= {"0", "1"}:
        return None
    bits = [0x80, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40]  # domingo, lunes, ..., sábado
    return sum(b for b, c in zip(bits, loops) if c == "1")


def _fecha(date):
    date = str(date or "")
    if len(date) == 8 and date.isdigit() and date != "00000000":
        try:
            return datetime.date(int(date[:4]), int(date[4:6]), int(date[6:]))
        except ValueError:
            return None
    return None


def _hora(time):
    try:
        h, m = str(time).split(":")
        return datetime.time(int(h), int(m))
    except (ValueError, TypeError):
        return None


def _accion(funciones):
    """Prender o Apagar si la única función es switch_led; cualquier otra cosa, OTRO."""
    funciones = [f for f in (funciones or []) if isinstance(f, dict)] if isinstance(funciones, list) else []
    if len(funciones) == 1 and funciones[0].get("code") == "switch_led" and isinstance(funciones[0].get("value"), bool):
        return ("Prender" if funciones[0]["value"] else "Apagar"), False
    return OTRO, True


def fila(h, ahora):
    """Un horario de la nube → fila de la pantalla (misma forma de días que la Magic Home)."""
    hora = _hora(h.get("time"))
    mascara = _mascara(h.get("loops"))
    fecha = _fecha(h.get("date"))
    accion, otro = _accion(h.get("functions"))
    activo = h.get("enable") if isinstance(h.get("enable"), bool) else None
    dias = texto = texto_fecha = None
    vencido = False
    if mascara:
        dias = [bool(mascara & bit) for bit, _, _ in horarios.DIAS]
        texto = horarios.texto_dias(mascara)
    elif fecha:
        texto_fecha = fecha.strftime("%d/%m/%Y")
        # La hora de la compu (sin base de zonas horarias en Windows): se asume la misma zona
        vencido = hora is not None and datetime.datetime.combine(fecha, hora) <= ahora
    return {"hora": hora.strftime("%H:%M") if hora else None, "dias": dias, "texto_dias": texto,
            "fecha": texto_fecha, "accion": accion, "otro": otro, "activo": activo, "vencido": vencido,
            "sin_dias": not mascara and not fecha}


def filas(resultado, ahora=None):
    """Todas las filas, ordenadas por hora (las que no tienen hora, al final)."""
    ahora = ahora or datetime.datetime.now()
    lista = [fila(h, ahora) for h in lista_de_horarios(resultado)]
    lista.sort(key=lambda f: f["hora"] or "99:99")
    return lista
