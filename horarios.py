"""Horarios de la Magic Home: de los bytes del controlador al formato de la pantalla.

Solo interpreta: no se conecta a nada ni escribe horarios. Lo usan luces_lib.py
(luz real) y luces_demo.py (horarios simulados con el mismo formato de bytes).

Formato de cada horario (el mismo que documenta flux_led en timer.py): 14 bytes,
o 15 en los controladores de "9 bytes" (que suman blanco frío).
    0: F0 activo / 0F vacío
    1-3: año (desde 2000), mes y día, solo si es de una sola vez (si no, 0)
    4-5: hora y minuto
    7: días de la semana (Lu=0x02, Ma=0x04, Mi=0x08, Ju=0x10, Vi=0x20, Sa=0x40, Do=0x80)
    8: acción (0x61 color o blanco, 0x00 prender como estaba, 0xA1 amanecer, 0xA2 atardecer, o un efecto)
    9-11: rojo, verde, azul (o velocidad del efecto, o minutos y brillo inicial y final)
    12: blanco cálido; 13: blanco frío (solo en 15 bytes)
    último: F0 prender / 0F apagar
Si algo no encaja con eso, el horario sale como "no se pudo interpretar".
"""
import datetime, hashlib

from flux_led.pattern import PresetPattern
from flux_led.timer import LedTimer
from flux_led.utils import utils

CANTIDAD = 6
ACTIVO, VACIO = 0xF0, 0x0F
PRENDER, APAGAR = 0xF0, 0x0F
COLOR, AMANECER, ATARDECER, DEFAULT = 0x61, 0xA1, 0xA2, 0x00

# Días en el orden de la pantalla (lunes primero). flux_led los muestra empezando por domingo.
DIAS = [
    (0x02, "L", "lunes"),
    (0x04, "M", "martes"),
    (0x08, "M", "miércoles"),
    (0x10, "J", "jueves"),
    (0x20, "V", "viernes"),
    (0x40, "S", "sábado"),
    (0x80, "D", "domingo"),
]
TODOS = 0xFE


def es_vacio_limpio(crudo):
    """Inactivo y sin datos: así lo arma flux_led (0F y todo lo demás en cero)."""
    return crudo[0] == VACIO and not any(crudo[1:])


class HorariosIlegibles(Exception):
    # La luz contestó, pero no se entiende la respuesta (o no informa horarios).
    # El mensaje es para la pantalla y no lleva datos de la luz.
    pass


def porcentaje(byte):
    # Redondeado (flux_led trunca: el 1 % se guarda como 2 y volvería como 0 %)
    return round(max(0, min(255, byte)) * 100 / 255)


def texto_dias(mascara):
    if mascara == TODOS:
        return "Todos los días"
    indices = [i for i, (bit, _, _) in enumerate(DIAS) if mascara & bit]
    nombres = [DIAS[i][2] for i in indices]
    # Tres o más días seguidos (con la semana empezando el lunes): "Lunes a jueves"
    if len(indices) >= 3 and indices == list(range(indices[0], indices[-1] + 1)):
        return f"{nombres[0]} a {nombres[-1]}".capitalize()
    if len(nombres) == 1:
        return nombres[0].capitalize()
    return (", ".join(nombres[:-1]) + " y " + nombres[-1]).capitalize()


def sin_interpretar(lugar, motivo, hora=None):
    return {"lugar": lugar, "estado": "no-interpretado", "motivo": motivo, "hora": hora,
            "dias": None, "texto_dias": None, "fecha": None, "accion": None, "color": None}


def interpretar(crudo, lugar):
    """Un horario (bytes del controlador) al formato de la pantalla."""
    crudo = bytes(crudo)
    if len(crudo) not in (14, 15):
        return sin_interpretar(lugar, "Formato desconocido")
    if es_vacio_limpio(crudo):
        return {"lugar": lugar, "estado": "vacio", "motivo": None, "hora": None, "dias": None,
                "texto_dias": None, "fecha": None, "accion": None, "color": None}
    if crudo[0] == VACIO:
        # Marcado como inactivo, pero con datos guardados (quizás pausado desde la app
        # original). flux_led lo trata como vacío y, al escribir, borraría esos datos.
        # Se muestra qué dirían esos datos si estuviera activo, como detalle.
        detalle = interpretar(bytes([ACTIVO]) + crudo[1:], lugar)
        return {"lugar": lugar, "estado": "desactivado", "motivo": "Desactivado (con datos)",
                "hora": None, "dias": None, "texto_dias": None, "fecha": None, "accion": None,
                "color": None, "detalle": detalle}
    if crudo[0] != ACTIVO:
        return sin_interpretar(lugar, "No dice si está activo")

    hora, minuto = crudo[4], crudo[5]
    if hora > 23 or minuto > 59:
        return sin_interpretar(lugar, "Hora imposible")
    texto_hora = f"{hora:02d}:{minuto:02d}"  # 24 horas

    mascara = crudo[7]
    dias = fecha = descripcion_dias = None
    if mascara == 0:
        try:
            dia = datetime.date(crudo[1] + 2000, crudo[2], crudo[3])
        except ValueError:
            return sin_interpretar(lugar, "Fecha imposible", texto_hora)
        fecha = dia.strftime("%d/%m/%Y")
        descripcion_dias = "Una vez: " + fecha
    elif mascara & 0x01:
        return sin_interpretar(lugar, "Días desconocidos", texto_hora)
    else:
        dias = [bool(mascara & bit) for bit, _, _ in DIAS]
        descripcion_dias = texto_dias(mascara)

    resultado = {"lugar": lugar, "estado": "activo", "motivo": None, "hora": texto_hora,
                 "dias": dias, "texto_dias": descripcion_dias, "fecha": fecha,
                 "accion": None, "color": None}

    encendido = crudo[-1]
    if encendido == APAGAR:
        resultado["accion"] = "Apagar"
        return resultado
    if encendido != PRENDER:
        return sin_interpretar(lugar, "No dice si prende o apaga", texto_hora)

    codigo = crudo[8]
    rojo, verde, azul = crudo[9], crudo[10], crudo[11]
    calido = crudo[12]
    frio = crudo[13] if len(crudo) == 15 else 0

    if codigo == COLOR:
        hay_color = rojo or verde or azul
        if hay_color and not calido and not frio:
            resultado["accion"] = "Prender en color"
            resultado["color"] = [rojo, verde, azul]
        elif calido and not hay_color and not frio:
            resultado["accion"] = f"Blanco cálido {porcentaje(calido)} %"
        elif frio and not hay_color and not calido:
            resultado["accion"] = f"Blanco frío {porcentaje(frio)} %"
        else:
            return sin_interpretar(lugar, "Mezcla de color y blanco", texto_hora)
    elif codigo in (AMANECER, ATARDECER):
        nombre = "Amanecer" if codigo == AMANECER else "Atardecer"
        # Byte 9: minutos que dura; 10 y 11: brillo inicial y final
        resultado["accion"] = (f"{nombre} {rojo} min, "
                               f"{porcentaje(verde)} → {porcentaje(azul)} %")
    elif PresetPattern.valid(codigo):
        resultado["accion"] = (f"Efecto {PresetPattern.valtostr(codigo)}, "
                               f"velocidad {utils.delayToSpeed(rojo)} %")
    elif codigo == DEFAULT:
        # flux_led lo llama "default" (setModeDefault): prende sin mandar color ni blanco.
        # Solo se reconoce limpio, como lo arma la librería: sin datos en los bytes 9 a 12.
        if rojo or verde or azul or calido or frio:
            return sin_interpretar(lugar, "Prender sin color, pero con datos de más", texto_hora)
        resultado["accion"] = "Prender (como estaba)"
    else:
        return sin_interpretar(lugar, "Acción desconocida", texto_hora)
    return resultado


def lugares(crudos):
    """Siempre 6 lugares fijos. Los que faltan salen como no interpretados."""
    lista = [interpretar(c, i + 1) for i, c in enumerate(crudos[:CANTIDAD])]
    for i in range(len(lista), CANTIDAD):
        lista.append(sin_interpretar(i + 1, "El controlador no informó este lugar"))
    return lista


def reloj(del_controlador, ahora):
    """La hora del controlador junto a la de la compu (las dos en 24 horas)."""
    compu = ahora.strftime("%H:%M")
    if del_controlador is None:
        return {"controlador": None, "fecha": None, "compu": compu, "diferencia_min": None}
    diferencia = round((del_controlador - ahora).total_seconds() / 60)
    return {"controlador": del_controlador.strftime("%H:%M"),
            "fecha": del_controlador.strftime("%d/%m/%Y"),
            "compu": compu, "diferencia_min": diferencia}


# ---------- edición: armar un horario nuevo y simular el envío (sin mandar nada) ----------
#
# flux_led escribe siempre los 6 lugares juntos (sendTimers). Antes de mandar, su
# construct_set_timers borra los vacíos y los de "una vez" ya vencidos, corre los demás
# hacia arriba y reescribe cada horario desde lo que entendió de él. Acá se simula eso
# con la misma función de la librería, sobre copias, para mostrar "Antes → Después" y
# bloquear si un horario que no se toca no quedaría idéntico byte a byte.

MODOS_CON_BLANCO = {"RGBW", "RGBWW", "CCT"}
NOMBRES_BYTES = {0: "activo", 1: "año", 2: "mes", 3: "día", 4: "hora", 5: "minuto", 6: "sin uso",
                 7: "días", 8: "acción", 9: "rojo / velocidad / minutos", 10: "verde / brillo inicial",
                 11: "azul / brillo final", 12: "blanco cálido"}


def huella(crudos):
    """Identifica una lectura: cambia si cambia cualquier byte de cualquier lugar."""
    return hashlib.sha256(b"".join(bytes(c) for c in crudos)).hexdigest()[:16]


def nombre_byte(i, largo):
    if i == largo - 1:
        return "prender / apagar"
    if largo == 15 and i == 13:
        return "blanco frío"
    return NOMBRES_BYTES.get(i, "?")


# Amanecer y atardecer (con_fade). Resultado en la Cama real (pruebas A y B de escribir_fade_magic.py): este controlador RGB no ejecuta
# amanecer ni atardecer (no prendió estando apagada ni cambió estando prendida en rojo). La Cama queda
# sin fade; este código queda guardado, sin conectar a la app ni a la pantalla.
FADE_MINUTOS = range(1, 61)  # amanecer y atardecer: de 1 a 60 minutos (el byte llega a 255)


def validar_nuevo(datos, admite_blanco, con_fade=False):
    """Lo que manda la pantalla, revisado. Devuelve un dict limpio o tira ValueError.

    `con_fade`: acepta también "amanecer" y "atardecer" (todavía solo para simular y para
    los scripts de prueba; las rutas de la app no lo pasan, así que los rechazan)."""
    if not isinstance(datos, dict):
        raise ValueError("Horario inválido")
    try:
        hora, minuto = int(datos.get("hora")), int(datos.get("minuto"))
    except (TypeError, ValueError):
        raise ValueError("Hora inválida")
    if not (0 <= hora <= 23 and 0 <= minuto <= 59):
        raise ValueError("La hora va de 00:00 a 23:59")
    dias = datos.get("dias")
    if not (isinstance(dias, list) and len(dias) == 7 and all(isinstance(d, bool) for d in dias)):
        raise ValueError("Días inválidos")
    if not any(dias):
        raise ValueError("Elegí al menos un día")
    nuevo = {"hora": hora, "minuto": minuto, "dias": dias, "accion": datos.get("accion")}
    if nuevo["accion"] == "color":
        color = datos.get("color")
        if not (isinstance(color, list) and len(color) == 3
                and all(isinstance(c, int) and 0 <= c <= 255 for c in color) and max(color) > 0):
            raise ValueError("Color inválido")
        brillo = datos.get("brillo")
        if not (isinstance(brillo, int) and 1 <= brillo <= 100):
            raise ValueError("El brillo va de 1 a 100")
        nuevo.update(color=color, brillo=brillo)
    elif nuevo["accion"] == "blanco":
        if not admite_blanco:
            raise ValueError("Este controlador no informa canal blanco")
        nivel = datos.get("nivel")
        if not (isinstance(nivel, int) and 1 <= nivel <= 100):
            raise ValueError("El blanco va de 1 a 100")
        nuevo["nivel"] = nivel
    elif con_fade and nuevo["accion"] in ("amanecer", "atardecer"):
        minutos, inicio, fin = datos.get("minutos"), datos.get("brillo_inicial"), datos.get("brillo_final")
        if not (isinstance(minutos, int) and minutos in FADE_MINUTOS):
            raise ValueError(f"Los minutos van de {FADE_MINUTOS.start} a {FADE_MINUTOS.stop - 1}")
        if not all(isinstance(x, int) and 0 <= x <= 100 for x in (inicio, fin)):
            raise ValueError("El brillo va de 0 a 100")
        if nuevo["accion"] == "amanecer" and not inicio < fin:
            raise ValueError("En un amanecer el brillo final tiene que ser mayor que el inicial")
        if nuevo["accion"] == "atardecer" and not inicio > fin:
            raise ValueError("En un atardecer el brillo final tiene que ser menor que el inicial")
        nuevo.update(minutos=minutos, brillo_inicial=inicio, brillo_final=fin)
    elif nuevo["accion"] not in ("apagar", "como_estaba"):
        raise ValueError("Acción inválida")
    return nuevo


def armar_timer(nuevo, largo):
    """Un LedTimer de flux_led con el horario nuevo (siempre por días de la semana)."""
    t = LedTimer(length=largo)
    t.setActive(True)
    t.setTime(nuevo["hora"], nuevo["minuto"])
    t.setRepeatMask(sum(bit for (bit, _, _), on in zip(DIAS, nuevo["dias"]) if on))
    if nuevo["accion"] == "color":
        # El color con el brillo ya aplicado (el horario no guarda el brillo aparte)
        mayor = max(nuevo["color"])
        factor = nuevo["brillo"] * 255 / 100 / mayor
        t.setModeColor(*[min(255, round(c * factor)) for c in nuevo["color"]])
    elif nuevo["accion"] == "blanco":
        t.setModeWarmWhite(nuevo["nivel"])
    elif nuevo["accion"] == "como_estaba":
        t.setModeDefault()  # prende sin color: el controlador decide cómo
    elif nuevo["accion"] in ("amanecer", "atardecer"):
        # Las funciones de flux_led (bytes 8 a 11: código, minutos, brillo inicial y final),
        # pero sin el brillo final copiado en el byte del blanco cálido (byte 12): flux_led
        # lo copia y, al releer, lo toma por blanco. Queda en 0, como en los demás modos.
        armar = t.setModeSunrise if nuevo["accion"] == "amanecer" else t.setModeSunset
        armar(nuevo["brillo_inicial"], nuevo["brillo_final"], nuevo["minutos"])
        t.warmth_level = 0
    else:
        t.setModeTurnOff()
    return t


def diferencias(antes, despues):
    largo = len(antes)
    return [{"byte": i, "nombre": nombre_byte(i, largo), "antes": f"{a:02X}", "despues": f"{b:02X}"}
            for i, (a, b) in enumerate(zip(antes, despues)) if a != b]


def lista_para_enviar(crudos, lugar, nuevo, largo):
    """Los 6 horarios como objetos de flux_led, con `lugar` reemplazado por `nuevo`.

    Objetos nuevos cada vez, armados desde los bytes leídos: la lectura no se toca, y
    lo que se simula y lo que se manda salen de la misma receta.
    """
    copia = [LedTimer(bytes(c)) for c in crudos]
    copia[lugar - 1] = armar_timer(nuevo, largo)
    return copia


def _simular_envio(objetivo, copia, protocolo, sin_comparar=()):
    """Parte común de editar y restaurar: qué haría sendTimers con `copia` (6 LedTimer).

    `objetivo` son los bytes que debería tener cada objeto de `copia` (mismo orden). Cada
    uno que quede tiene que salir idéntico byte a byte; los de `sin_comparar` (lugares
    1 a 6, el horario nuevo al editar) no se comparan ni cuentan como borrados.
    Devuelve None si flux_led armó un mensaje que no se pudo revisar.
    """
    largo, cantidad = protocolo.timer_len, protocolo.timer_count
    origen = {id(t): i + 1 for i, t in enumerate(copia)}
    lista = list(copia)  # construct_set_timers cambia la lista que recibe: le damos otra
    mensaje = protocolo.construct_set_timers(lista)
    # Mensaje: 0x21, los 6 horarios, 0x00 0xF0 y la suma de control
    if mensaje[0] != 0x21 or len(mensaje) < 1 + largo * cantidad:
        return None
    esperados = [bytes(mensaje[1 + i * largo:1 + (i + 1) * largo]) for i in range(cantidad)]
    fuentes = [origen.get(id(t)) for t in lista[:cantidad]]  # de qué lugar viene cada uno

    bloqueos_filas = []
    for k, src in enumerate(fuentes):
        if src is None or src in sin_comparar or esperados[k] == objetivo[src - 1]:
            continue
        # Solo un vacío limpio puede quedar distinto (igual sigue vacío). Uno
        # desactivado con datos perdería esos datos: bloquea.
        if not (es_vacio_limpio(objetivo[src - 1]) and es_vacio_limpio(esperados[k])):
            bloqueos_filas.append({"lugar": src, "horario": interpretar(objetivo[src - 1], src),
                                   "motivo": "flux_led lo reescribiría distinto",
                                   "bytes": diferencias(objetivo[src - 1], esperados[k])})

    bloqueos_borrados, borrados = [], []
    quedan = set(fuentes)
    for j in range(1, cantidad + 1):
        if j in quedan or j in sin_comparar:
            continue
        crudo = objetivo[j - 1]
        if es_vacio_limpio(crudo):
            continue  # un lugar vacío que se quita: no se pierde nada
        h = interpretar(crudo, j)
        if crudo[0] == VACIO:
            bloqueos_borrados.append({"lugar": j, "horario": h,
                                      "motivo": "Está desactivado pero tiene datos guardados, y flux_led los borraría"})
        elif crudo[0] == ACTIVO and copia[j - 1].isExpired():
            borrados.append({"lugar": j, "horario": h, "motivo": "Era de una sola vez y ya pasó"})
        else:
            bloqueos_borrados.append({"lugar": j, "horario": h,
                                      "motivo": "flux_led lo borraría sin que esté vencido"})
    return {"lista": lista, "esperados": esperados, "fuentes": fuentes,
            "bloqueos_filas": bloqueos_filas, "bloqueos_borrados": bloqueos_borrados,
            "borrados": borrados}


def _incompleto(crudos, protocolo):
    return (len(crudos) != protocolo.timer_count
            or any(len(c) != protocolo.timer_len for c in crudos))


def simular(crudos, lugar, nuevo, protocolo):
    """Qué quedaría en la luz si se reemplaza `lugar` (1 a 6) por `nuevo`. No manda nada.

    Usa protocolo.construct_set_timers, la misma función que usa sendTimers, sobre copias.
    Devuelve el "Antes → Después", lo que se borra, los bloqueos y los bytes esperados.
    """
    largo, cantidad = protocolo.timer_len, protocolo.timer_count
    crudos = [bytes(c) for c in crudos]
    if _incompleto(crudos, protocolo):
        return {"bloqueos": [{"lugar": None, "motivo": "El controlador no informó sus lugares completos"}],
                "filas": [], "borrados": [], "esperados": None, "reemplazado": None, "nuevo": None}
    if not 1 <= lugar <= cantidad:
        raise ValueError("Lugar inválido")

    copia = lista_para_enviar(crudos, lugar, nuevo, largo)
    timer_nuevo = copia[lugar - 1]
    envio = _simular_envio(crudos, copia, protocolo, sin_comparar=(lugar,))
    if envio is None:
        return {"bloqueos": [{"lugar": None, "motivo": "flux_led armó un mensaje que no se pudo revisar"}],
                "filas": [], "borrados": [], "esperados": None, "reemplazado": None, "nuevo": None}
    esperados = envio["esperados"]

    filas = []
    for k, src in enumerate(envio["fuentes"]):
        if src == lugar:
            nota = "Nuevo" if k + 1 == lugar else f"Nuevo (pedido en el lugar {lugar})"
        elif src is None or (es_vacio_limpio(crudos[src - 1]) and es_vacio_limpio(esperados[k])):
            # Un relleno nuevo, o un vacío que flux_led no llegó a quitar (al quitar
            # vacíos seguidos saltea uno): para la luz es lo mismo, un lugar vacío
            nota = "Queda vacío"
        elif src == k + 1:
            nota = "Sin cambios"
        else:
            nota = f"Viene del lugar {src}"
        filas.append({"lugar": k + 1, "antes": interpretar(crudos[k], k + 1),
                      "despues": interpretar(esperados[k], k + 1), "nota": nota})
    bloqueos = list(envio["bloqueos_filas"])
    if timer_nuevo not in envio["lista"][:cantidad]:
        bloqueos.append({"lugar": lugar, "motivo": "flux_led descartaría el horario nuevo"})
    bloqueos += envio["bloqueos_borrados"]
    return {"bloqueos": bloqueos, "filas": filas, "borrados": envio["borrados"], "esperados": esperados,
            "huella_plan": huella(esperados),  # lo que se confirma es lo que se escribe
            "reemplazado": interpretar(crudos[lugar - 1], lugar),
            "nuevo": interpretar(timer_nuevo.toBytes(), lugar)}


def lista_de_respaldo(objetivo):
    """Los 6 horarios de un respaldo como objetos nuevos de flux_led (la misma receta al
    simular y al mandar)."""
    return [LedTimer(bytes(o)) for o in objetivo]


def simular_restaurar(crudos, objetivo, protocolo):
    """Qué quedaría en la luz si se mandan los 6 lugares de un respaldo. No manda nada.

    Cada horario del respaldo tiene que quedar idéntico byte a byte (puede correrse de
    lugar); si no, bloquea. Los de "una vez" ya vencidos van a "borrados".
    """
    crudos = [bytes(c) for c in crudos]
    objetivo = [bytes(o) for o in objetivo]
    if _incompleto(crudos, protocolo) or _incompleto(objetivo, protocolo):
        return {"bloqueos": [{"lugar": None, "motivo": "La luz o el respaldo no tienen los lugares completos"}],
                "filas": [], "borrados": [], "esperados": None}
    envio = _simular_envio(objetivo, lista_de_respaldo(objetivo), protocolo)
    if envio is None:
        return {"bloqueos": [{"lugar": None, "motivo": "flux_led armó un mensaje que no se pudo revisar"}],
                "filas": [], "borrados": [], "esperados": None}
    esperados = envio["esperados"]
    filas = []
    for k, src in enumerate(envio["fuentes"]):
        if esperados[k] == crudos[k] or (es_vacio_limpio(crudos[k]) and es_vacio_limpio(esperados[k])):
            nota = "Sin cambios"
        elif es_vacio_limpio(esperados[k]):
            nota = "Queda vacío"
        elif src == k + 1:
            nota = "Vuelve como estaba"
        else:
            nota = f"Viene del lugar {src} del respaldo"
        filas.append({"lugar": k + 1, "antes": interpretar(crudos[k], k + 1),
                      "despues": interpretar(esperados[k], k + 1), "nota": nota})
    return {"bloqueos": envio["bloqueos_filas"] + envio["bloqueos_borrados"], "filas": filas,
            "borrados": envio["borrados"], "esperados": esperados, "huella_plan": huella(esperados)}


# ---------- pausa (Magic Home): el horario se guarda en la app y se quita de la luz ----------

def motivo_no_pausable(crudo):
    """None si el horario se puede pausar; si no, por qué. Un lugar vacío tampoco se pausa."""
    crudo = bytes(crudo)
    h = interpretar(crudo, 0)
    if h["estado"] == "vacio":
        return "Está vacío"
    if h["estado"] == "desactivado":
        return "Lo desactivó la app original"
    if h["estado"] != "activo":
        return "No se pudo interpretar"
    timer = LedTimer(crudo)
    if timer.isExpired():
        return "Era de una sola vez y ya pasó"
    # Al reactivar se vuelve a escribir con flux_led: tiene que salir idéntico
    if bytes(timer.toBytes()) != crudo:
        return "flux_led no lo podría volver a escribir idéntico"
    return None


def _vacio(largo):
    return bytes([VACIO]) + bytes(largo - 1)


def _filas_objetivo(crudos, esperados, fuentes, especial=None):
    """Filas del "Antes → Después" (notas como al editar). `especial`: (lugar, nota)."""
    filas = []
    for k, src in enumerate(fuentes):
        if especial and src == especial[0]:
            nota = especial[1]
        elif esperados[k] == crudos[k] or (es_vacio_limpio(crudos[k]) and es_vacio_limpio(esperados[k])):
            nota = "Sin cambios"
        elif es_vacio_limpio(esperados[k]):
            nota = "Queda vacío"
        else:
            nota = f"Viene del lugar {src}"
        filas.append({"lugar": k + 1, "antes": interpretar(crudos[k], k + 1),
                      "despues": interpretar(esperados[k], k + 1), "nota": nota})
    return filas


def _falla(motivo):
    return {"bloqueos": [{"lugar": None, "motivo": motivo}], "filas": [], "borrados": [], "esperados": None}


def simular_pausar(crudos, lugar, protocolo):
    """Qué quedaría en la luz sin el horario de `lugar`. Los demás, idénticos byte a byte."""
    crudos = [bytes(c) for c in crudos]
    if _incompleto(crudos, protocolo):
        return _falla("El controlador no informó sus lugares completos")
    if not 1 <= lugar <= protocolo.timer_count:
        raise ValueError("Lugar inválido")
    motivo = motivo_no_pausable(crudos[lugar - 1])
    if motivo:
        raise ValueError(f"Este horario no se puede pausar: {motivo.lower()}")
    objetivo = list(crudos)
    objetivo[lugar - 1] = _vacio(protocolo.timer_len)
    envio = _simular_envio(objetivo, lista_de_respaldo(objetivo), protocolo)
    if envio is None:
        return _falla("flux_led armó un mensaje que no se pudo revisar")
    esperados = envio["esperados"]
    return {"bloqueos": envio["bloqueos_filas"] + envio["bloqueos_borrados"],
            "filas": _filas_objetivo(crudos, esperados, envio["fuentes"]),
            "borrados": envio["borrados"], "esperados": esperados, "huella_plan": huella(esperados),
            "pausado": interpretar(crudos[lugar - 1], lugar), "crudo_pausado": crudos[lugar - 1],
            "objetivo": objetivo}  # lo que se manda (misma receta que se simuló)


def simular_borrar(crudos, lugar, protocolo):
    """Qué quedaría en la luz con `lugar` vacío (borrar ese horario). Como pausar, pero vale
    para cualquier lugar con algo (también vencidos, desactivados o sin interpretar) y no se
    guarda nada en la app. Los demás tienen que quedar idénticos byte a byte (si no, bloquea);
    lo que flux_led corra de lugar o borre (vencidos) va en las filas y en "borrados"."""
    crudos = [bytes(c) for c in crudos]
    if _incompleto(crudos, protocolo):
        return _falla("El controlador no informó sus lugares completos")
    if not 1 <= lugar <= protocolo.timer_count:
        raise ValueError("Lugar inválido")
    if es_vacio_limpio(crudos[lugar - 1]):
        raise ValueError("Ese lugar ya está vacío: no hay nada para borrar")
    objetivo = list(crudos)
    objetivo[lugar - 1] = _vacio(protocolo.timer_len)
    envio = _simular_envio(objetivo, lista_de_respaldo(objetivo), protocolo)
    if envio is None:
        return _falla("flux_led armó un mensaje que no se pudo revisar")
    esperados = envio["esperados"]
    return {"bloqueos": envio["bloqueos_filas"] + envio["bloqueos_borrados"],
            "filas": _filas_objetivo(crudos, esperados, envio["fuentes"]),
            "borrados": envio["borrados"], "esperados": esperados, "huella_plan": huella(esperados),
            "borrado": interpretar(crudos[lugar - 1], lugar), "crudo_borrado": crudos[lugar - 1],
            "objetivo": objetivo}  # lo que se manda (misma receta que se simuló)


def simular_reactivar(crudos, crudo, protocolo, lugar_preferido=None):
    """Qué quedaría en la luz con el horario pausado `crudo`: en `lugar_preferido` (donde
    estaba) si sigue libre, y si no en el primer lugar libre.

    Si no hay lugar libre (los 6 ocupados), devuelve sin_lugar=True y nada más.
    """
    crudos = [bytes(c) for c in crudos]
    crudo = bytes(crudo)
    if _incompleto(crudos, protocolo):
        return _falla("El controlador no informó sus lugares completos")
    if len(crudo) != protocolo.timer_len:
        return _falla("El horario pausado es de un controlador con otro formato")
    libres = [k + 1 for k, c in enumerate(crudos) if es_vacio_limpio(c)]
    if not libres:
        return {"sin_lugar": True}
    destino = lugar_preferido if lugar_preferido in libres else libres[0]
    objetivo = list(crudos)
    objetivo[destino - 1] = crudo
    envio = _simular_envio(objetivo, lista_de_respaldo(objetivo), protocolo)
    if envio is None:
        return _falla("flux_led armó un mensaje que no se pudo revisar")
    esperados = envio["esperados"]
    bloqueos = envio["bloqueos_filas"] + envio["bloqueos_borrados"]
    # Uno de "una vez" ya vencido flux_led lo descartaría: sería reactivar y perderlo
    if destino not in envio["fuentes"]:
        bloqueos.append({"lugar": None, "horario": interpretar(crudo, destino),
                         "motivo": "flux_led descartaría el horario reactivado"})
    return {"bloqueos": bloqueos,
            "filas": _filas_objetivo(crudos, esperados, envio["fuentes"], (destino, "Reactivado")),
            "borrados": [b for b in envio["borrados"] if b["lugar"] != destino],
            "esperados": esperados, "huella_plan": huella(esperados),
            "reactivado": interpretar(crudo, destino), "objetivo": objetivo}


# ---------- "Solo esta vez": saltear el próximo disparo y volver solo ----------
# Forma B (se repite varios días): se quita de la máscara de días (byte 7) solo el día del
# próximo disparo; el horario sigue en la luz. Forma A (un solo día): se quita entero,
# como la pausa normal. Los de "una vez" (sin días) no admiten "Solo esta vez".

def proximo_disparo(crudo, reloj):
    """(fecha y hora del próximo disparo, bit del día) según el reloj de la luz, o None.

    Ojo: el día de la semana sale de la fecha del reloj; el que cree el controlador no se
    puede leer, así que si no coincide el disparo real puede ser otro día.
    """
    crudo = bytes(crudo)
    mascara = crudo[7] & TODOS
    if not mascara or reloj is None:
        return None
    hora = datetime.time(crudo[4], crudo[5])
    for k in range(8):
        dia = reloj.date() + datetime.timedelta(days=k)
        bit = DIAS[dia.weekday()][0]
        cuando = datetime.datetime.combine(dia, hora)
        if mascara & bit and cuando > reloj:
            return cuando, bit
    return None


def texto_disparo(cuando):
    """'jueves 10/12, 19:35'."""
    return f"{DIAS[cuando.weekday()][2]} {cuando:%d/%m}, {cuando:%H:%M}"


class FormaBImposible(ValueError):
    """flux_led no puede quitar solo ese día sin cambiar otros bytes."""
    def __init__(self, bytes_distintos):
        super().__init__("flux_led no puede quitar solo ese día: cambiaría otros bytes del horario")
        self.bytes = bytes_distintos


def armar_forma_b(crudo, bit):
    """El horario con el día `bit` quitado. LedTimer(crudo) + setRepeatMask(nueva): el
    resultado tiene que ser el original con solo el byte 7 cambiado; si no, se detiene
    (nunca se adivina ni se cae a la forma A)."""
    crudo = bytes(crudo)
    nueva = crudo[7] & ~bit & 0xFF
    timer = LedTimer(crudo)
    timer.setRepeatMask(nueva)
    obtenido = bytes(timer.toBytes())
    esperado = crudo[:7] + bytes([nueva]) + crudo[8:]
    if obtenido != esperado:
        raise FormaBImposible(diferencias(esperado, obtenido))
    return obtenido


def simular_solo_esta_vez(crudos, lugar, protocolo, reloj):
    """Simula "Solo esta vez" para el horario de `lugar`. ValueError si no se puede."""
    crudos = [bytes(c) for c in crudos]
    if _incompleto(crudos, protocolo):
        return _falla("El controlador no informó sus lugares completos")
    if not 1 <= lugar <= protocolo.timer_count:
        raise ValueError("Lugar inválido")
    crudo = crudos[lugar - 1]
    motivo = motivo_no_pausable(crudo)
    if motivo:
        raise ValueError(f"Este horario no se puede pausar: {motivo.lower()}")
    if not crudo[7] & TODOS:
        raise ValueError("Un horario de una sola vez solo se puede pausar «Hasta que lo reactive»")
    if reloj is None:
        raise ValueError("No se pudo leer el reloj de la luz: no se sabe cuándo es el próximo disparo")
    cuando, bit = proximo_disparo(crudo, reloj)
    nombre_dia = DIAS[cuando.weekday()][2]
    una_vez = {"proximo": cuando.isoformat(timespec="minutes"), "texto": texto_disparo(cuando),
               "dia": nombre_dia, "bit": bit}
    if bin(crudo[7] & TODOS).count("1") == 1:
        plan = simular_pausar(crudos, lugar, protocolo)
        plan["una_vez"] = {**una_vez, "forma": "A"}
        return plan

    try:
        nuevo = armar_forma_b(crudo, bit)
    except FormaBImposible as e:
        return {**_falla(str(e)), "bloqueos": [{"lugar": lugar, "horario": interpretar(crudo, lugar),
                                               "motivo": str(e), "bytes": e.bytes}],
                "una_vez": {**una_vez, "forma": "B"}}
    objetivo = list(crudos)
    objetivo[lugar - 1] = nuevo
    envio = _simular_envio(objetivo, lista_de_respaldo(objetivo), protocolo)
    if envio is None:
        return _falla("flux_led armó un mensaje que no se pudo revisar")
    esperados = envio["esperados"]
    return {"bloqueos": envio["bloqueos_filas"] + envio["bloqueos_borrados"],
            "filas": _filas_objetivo(crudos, esperados, envio["fuentes"],
                                     (lugar, f"Saltea el {una_vez['texto']}")),
            "borrados": envio["borrados"], "esperados": esperados, "huella_plan": huella(esperados),
            "pausado": interpretar(crudo, lugar), "crudo_pausado": crudo, "crudo_en_luz": nuevo,
            "objetivo": objetivo,
            "una_vez": {**una_vez, "forma": "B", "queda": texto_dias(nuevo[7])}}


def simular_devolver_dia(crudos, original, en_luz, protocolo, lugar_preferido=None):
    """Forma B al reactivar: el horario que quedó sin el día vuelve a ser `original`.

    Si ya no está en la luz tal como quedó al pausarlo, devuelve no_esta=True.
    """
    crudos = [bytes(c) for c in crudos]
    original, en_luz = bytes(original), bytes(en_luz)
    if _incompleto(crudos, protocolo):
        return _falla("El controlador no informó sus lugares completos")
    lugares_iguales = [k + 1 for k, c in enumerate(crudos) if c == en_luz]
    if not lugares_iguales:
        return {"no_esta": True}
    # Si hay dos iguales (raro), el del lugar donde se pausó
    lugar = lugar_preferido if lugar_preferido in lugares_iguales else lugares_iguales[0]
    objetivo = list(crudos)
    objetivo[lugar - 1] = original
    envio = _simular_envio(objetivo, lista_de_respaldo(objetivo), protocolo)
    if envio is None:
        return _falla("flux_led armó un mensaje que no se pudo revisar")
    esperados = envio["esperados"]
    quitado = [n for b, _, n in DIAS if original[7] & b and not en_luz[7] & b]
    nota = f"Vuelve a tener el {quitado[0]}" if quitado else "Vuelve como estaba"
    return {"bloqueos": envio["bloqueos_filas"] + envio["bloqueos_borrados"],
            "filas": _filas_objetivo(crudos, esperados, envio["fuentes"], (lugar, nota)),
            "borrados": envio["borrados"], "esperados": esperados, "huella_plan": huella(esperados),
            "reactivado": interpretar(original, lugar), "objetivo": objetivo}
