"""Horarios de la Magic Home: de los bytes del controlador al formato de la pantalla.

Solo interpreta: no se conecta a nada ni escribe horarios. Lo usan luces_lib.py
(luz real) y luces_demo.py (horarios simulados con el mismo formato de bytes).

Formato de cada horario (el mismo que documenta flux_led en timer.py): 14 bytes,
o 15 en los controladores de "9 bytes" (que suman blanco frío).
    0: F0 activo / 0F vacío
    1-3: año (desde 2000), mes y día, solo si es de una sola vez (si no, 0)
    4-5: hora y minuto
    7: días de la semana (Lu=0x02, Ma=0x04, Mi=0x08, Ju=0x10, Vi=0x20, Sa=0x40, Do=0x80)
    8: acción (0x61 color o blanco, 0xA1 amanecer, 0xA2 atardecer, o un efecto)
    9-11: rojo, verde, azul (o velocidad del efecto, o minutos y brillo inicial y final)
    12: blanco cálido; 13: blanco frío (solo en 15 bytes)
    último: F0 prender / 0F apagar
Si algo no encaja con eso, el horario sale como "no se pudo interpretar".
"""
import datetime

from flux_led.pattern import PresetPattern
from flux_led.utils import utils

CANTIDAD = 6
ACTIVO, VACIO = 0xF0, 0x0F
PRENDER, APAGAR = 0xF0, 0x0F
COLOR, AMANECER, ATARDECER = 0x61, 0xA1, 0xA2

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


class HorariosIlegibles(Exception):
    # La luz contestó, pero no se entiende la respuesta (o no informa horarios).
    # El mensaje es para la pantalla y no lleva datos de la luz.
    pass


def porcentaje(byte):
    return utils.byteToPercent(byte)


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
    if crudo[0] == VACIO:
        return {"lugar": lugar, "estado": "vacio", "motivo": None, "hora": None, "dias": None,
                "texto_dias": None, "fecha": None, "accion": None, "color": None}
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
    elif codigo == 0x00:
        # flux_led lo llama "default": prende, pero el horario no dice con qué color
        resultado["accion"] = "Prender (sin color guardado)"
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
