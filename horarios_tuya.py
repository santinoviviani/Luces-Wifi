"""Interpreta y arma los horarios simples de las luces Tuya (los de la nube, Device Timer).

No se conecta a nada: recibe el "result" de GET /v2.0/cloud/timer/device/{id} y arma
las filas para la pantalla, y arma los cuerpos para crear y editar (los manda el servidor).
Las filas nunca incluyen IDs (ni del dispositivo ni de los horarios): cada una lleva "n",
su lugar en la lista de la nube, que vale junto con la huella de esa lista.

Campos de la nube (documentación de Tuya, "Query Scheduled Task"):
  time "HH:MM", loops "1111111" (7 dígitos, empieza el domingo; 1 = ese día),
  date "YYYYMMDD" (para los de una sola vez), functions [{code, value}], enable (bool).
"""
import colorsys
import datetime
import hashlib
import json
import re

import horarios

OTRO = "Otro (editar en SmartLife)"


# ---------- Prender con un color ----------
# APAGADO: hoy ninguna luz tiene color_horarios. Probado en el Velador el 23/12/2026: la nube
# rechaza colour_data_v2 en un horario, y colour_data lo guarda pero la luz no toma el color.

def funciones_de(datos, con_color=False):
    """Lo que hace el horario pedido: {prender, color [r,g,b] y brillo si se eligió} → functions."""
    lista = [{"code": "switch_led", "value": datos["prender"]}]
    if not datos["prender"] or datos.get("color") is None:
        return lista
    if not con_color:
        raise ErrorHorario("En esta luz todavía no se puede elegir el color.")
    color, brillo = datos["color"], datos.get("brillo")
    if not (isinstance(color, list) and len(color) == 3 and all(type(c) is int and 0 <= c <= 255 for c in color)
            and max(color) > 0 and type(brillo) is int and 1 <= brillo <= 100):
        raise ErrorHorario("El color o el brillo no son válidos.")
    h, s, _ = colorsys.rgb_to_hsv(*(c / 255 for c in color))
    return lista + [{"code": "work_mode", "value": "colour"},
                    {"code": "colour_data_v2", "value": {"h": round(h * 360) % 360, "s": round(s * 1000), "v": brillo * 10}}]


def _color(funciones):
    """(color a intensidad máxima, brillo) si el horario prende con un color, o None."""
    try:
        f = {x["code"]: x["value"] for x in funciones}
        c = f["colour_data_v2"]
        if len(funciones) != 3 or f["switch_led"] is not True or f["work_mode"] != "colour" or not isinstance(c, dict):
            return None
        if not (0 <= c["h"] <= 360 and 0 <= c["s"] <= 1000 and 10 <= c["v"] <= 1000):
            return None
        rgb = colorsys.hsv_to_rgb(c["h"] / 360, c["s"] / 1000, 1)
        return [round(x * 255) for x in rgb], round(c["v"] / 10)
    except (KeyError, TypeError):
        return None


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


def fila(h, ahora, con_color=False):
    """Un horario de la nube → fila de la pantalla (misma forma de días que la Magic Home).
    "editable": se puede editar en la app (hora, días y prender o apagar); si no,
    "motivo" dice por qué (y se edita en SmartLife)."""
    hora = _hora(h.get("time"))
    mascara = _mascara(h.get("loops"))
    fecha = _fecha(h.get("date"))
    accion, otro = _accion(h.get("functions"))
    color = _color(h.get("functions")) if con_color else None
    if color:
        accion, otro = "Prender", False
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
    motivo = ("Hace algo más que prender o apagar" if otro else "No tiene hora" if hora is None
              else "No se entienden sus días" if not mascara and not fecha else "")
    return {"hora": hora.strftime("%H:%M") if hora else None, "dias": dias, "texto_dias": texto,
            "fecha": texto_fecha, "accion": accion, "otro": otro, "activo": activo, "vencido": vencido,
            "sin_dias": not mascara and not fecha, "una_vez": not mascara and bool(fecha),
            "editable": not motivo, "motivo": motivo,
            "prender": None if otro else accion == "Prender",
            "color": color[0] if color else None, "brillo": color[1] if color else None}


def filas(resultado, ahora=None, con_color=False):
    """Todas las filas, ordenadas por hora (las que no tienen hora, al final). Cada una con
    "n": su lugar en la lista de la nube."""
    ahora = ahora or datetime.datetime.now()
    lista = []
    for n, h in enumerate(lista_de_horarios(resultado)):
        f = fila(h, ahora, con_color)
        f["n"] = n
        lista.append(f)
    lista.sort(key=lambda f: (f["hora"] or "99:99", f["n"]))
    return lista


# ---------- Para manejarlos (los usa el servidor, con sus resguardos) ----------

NOMBRE_NUEVO = "LucesApp"  # nombre de los que crea la app: solo letras (el formato que la nube aceptó)
DIAS_SEMANA = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


class ErrorHorario(ValueError):
    """Un pedido que no se puede armar. El texto es para la pantalla."""


def id_de(h):
    """El ID de un horario (la documentación dice timer_id en unos lados y time_id en otros)."""
    for clave in ("timer_id", "time_id", "id"):
        if isinstance(h, dict) and h.get(clave) not in (None, ""):
            return str(h[clave])
    return None


def huella(lista):
    """Identifica la lista de horarios sin mostrarla (para saber si cambió entre leer y escribir)."""
    texto = json.dumps(sorted(json.dumps(h, sort_keys=True, ensure_ascii=False) for h in lista))
    return hashlib.sha256(texto.encode()).hexdigest()[:16]


def contenido(h):
    """Reconoce un horario por lo que hace (hora, días, acción, nombre), sin su ID y sin
    importar si está activo. Para las pausas «solo esta vez» (pausas_tuya.json)."""
    una_vez = _mascara(h.get("loops")) in (None, 0)
    texto = json.dumps({"time": h.get("time"), "loops": h.get("loops"), "date": h.get("date") if una_vez else "",
                        "functions": h.get("functions"), "alias_name": h.get("alias_name") or ""},
                       sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texto.encode()).hexdigest()[:20].upper()


def buscar(lista, n):
    """El horario número n de la lista (o ErrorHorario)."""
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(lista):
        raise ErrorHorario("Ese horario ya no está. No se cambió nada.")
    h = lista[n]
    if not id_de(h):
        raise ErrorHorario("La nube no informó el ID de ese horario: se cambia en SmartLife. No se cambió nada.")
    return h


def zona(lista):
    """La zona horaria de los horarios de la luz (la misma en todos), o None."""
    zonas = {h.get("timezone_id") for h in lista if isinstance(h.get("timezone_id"), str) and h.get("timezone_id")}
    return zonas.pop() if len(zonas) == 1 else None


def proxima_vuelta(h, ahora):
    """Para «solo esta vez» en un horario semanal: el próximo disparo (a partir de ahora) + 1
    minuto. None si no es semanal o no tiene hora."""
    mascara, hora = _mascara(h.get("loops")), _hora(h.get("time"))
    if not mascara or hora is None:
        return None
    for k in range(0, 8):
        dia = ahora.date() + datetime.timedelta(days=k)
        cuando = datetime.datetime.combine(dia, hora)
        if cuando >= ahora.replace(second=0, microsecond=0) and mascara & horarios.DIAS[dia.weekday()][0]:
            return cuando + datetime.timedelta(minutes=1)
    return None


def _pedido(datos):
    """{hora "HH:MM", dias [7 bools, lunes primero], prender bool} → (hora, loops) o ErrorHorario."""
    if not isinstance(datos, dict):
        raise ErrorHorario("Pedido no válido.")
    texto = datos.get("hora")
    if not isinstance(texto, str) or not re.fullmatch(r"\d{2}:\d{2}", texto):
        raise ErrorHorario("La hora no es válida (de 00:00 a 23:59).")
    h, m = int(texto[:2]), int(texto[3:])
    if h > 23 or m > 59:
        raise ErrorHorario("La hora no es válida (de 00:00 a 23:59).")
    dias = datos.get("dias")
    if not isinstance(dias, list) or len(dias) != 7 or not all(isinstance(x, bool) for x in dias):
        raise ErrorHorario("Los días no son válidos.")
    if not isinstance(datos.get("prender"), bool):
        raise ErrorHorario("Elegí si prende o apaga.")
    loops = "".join("1" if x else "0" for x in [dias[6]] + dias[:6])  # la nube empieza el domingo
    return datetime.time(h, m), loops


def _cuando(hora, loops, ahora):
    """Campos de días: semanal (loops) o, sin días, una sola vez en el próximo momento a esa hora."""
    if "1" in loops:
        return {"loops": loops}
    dia = ahora.date()
    if datetime.datetime.combine(dia, hora) <= ahora + datetime.timedelta(minutes=1):
        dia += datetime.timedelta(days=1)  # ya pasó (o es ya mismo): mañana
    return {"loops": "0000000", "date": dia.strftime("%Y%m%d")}


def cuerpo_nuevo(datos, zona_luz, ahora, con_color=False):
    """El cuerpo para crear un horario (sin ID). Errores: ErrorHorario."""
    hora, loops = _pedido(datos)
    if not zona_luz:
        raise ErrorHorario("No se sabe la zona horaria de esta luz (ningún horario la dice, o dicen distintas): "
                           "creá el primero en SmartLife.")
    return {"alias_name": NOMBRE_NUEVO, "time": hora.strftime("%H:%M"), "timezone_id": zona_luz,
            **_cuando(hora, loops, ahora), "functions": funciones_de(datos, con_color)}


def cuerpo_editado(h, datos, zona_luz, ahora, con_color=False):
    """El horario completo con la hora, los días y la acción nuevos (la nube pide todo).
    El nombre va tal como está (vacío, si lo está). Errores: ErrorHorario."""
    f = fila(h, ahora, con_color)
    if not f["editable"]:
        raise ErrorHorario(f"Este horario se edita en SmartLife ({f['motivo'].lower()}). No se cambió nada.")
    hora, loops = _pedido(datos)
    zona_h = h.get("timezone_id") or zona_luz
    if not zona_h:
        raise ErrorHorario("No se sabe la zona horaria de este horario: se edita en SmartLife.")
    cuerpo = {"timer_id": id_de(h), "alias_name": h.get("alias_name") or "", "time": hora.strftime("%H:%M"),
              "timezone_id": zona_h, **_cuando(hora, loops, ahora),
              "functions": funciones_de(datos, con_color)}
    if h.get("category"):
        cuerpo["category"] = h["category"]
    return cuerpo


def cuerpo_de(h):
    """El horario tal como está, como cuerpo de editar (para «Volver a como estaba»)."""
    cuerpo = {"timer_id": id_de(h), "alias_name": h.get("alias_name") or ""}
    for k in ("time", "timezone_id", "loops", "date", "functions", "category"):
        if h.get(k) not in (None, ""):
            cuerpo[k] = h[k]
    return cuerpo


def coincide(h, cuerpo):
    """¿El horario quedó como el cuerpo mandado? (hora, días, fecha si es de una vez, acción)."""
    if h is None or h.get("time") != cuerpo.get("time") or h.get("functions") != cuerpo.get("functions"):
        return False
    if (_mascara(h.get("loops")) or 0) != (_mascara(cuerpo.get("loops")) or 0):
        return False
    return "1" in str(cuerpo.get("loops")) or str(h.get("date") or "") == str(cuerpo.get("date") or "")


def nombre_rechazado(texto):
    """¿El error de la nube es por el nombre del horario (40004001 «alias_name param is illegal»)?"""
    return "alias_name" in str(texto)
