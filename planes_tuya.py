"""Planes de sueño y despertar de las luces Tuya (sleep_mode y wakeup_mode, Raw). No se conecta a nada.

Lo usan los scripts (leer_sueno_tuya.py, escribir_sueno_tuya.py) y la app (sección Horarios).
Formato confirmado con lecturas reales comparadas con SmartLife:
  cabecera: versión (00) + cantidad de planes
  sueño: planes de 11 bytes; despertar: planes de 12 (el último es la duración)
  plan: activado · días (bit 0 = domingo) · transición (×5 min) · hora · minuto ·
        tono (centenas, resto) · saturación · valor · brillo · temperatura · [duración ×5 min]
  despertar: la hora es el pico; inicio = hora − transición; fin = hora + duración (0 = OFF)
  sueño: la hora es el inicio; fin = hora + transición (apagado gradual)
  activado: 01 activo, 00 desactivado (confirmado)
Sin confirmar: tono por encima de 0°, brillo B y temperatura (¿modo blanco?),
«una sola vez» (días 00) y Customize apagado.

Para escribir (la app): con_activado() y con_cambios() devuelven el valor completo con
solo los bytes de un plan cambiados, y comprueban que todo el resto quede idéntico.
"""
import base64
import binascii
import datetime
import hashlib
import re

DATOS = {"30": "rhythm_mode", "31": "sleep_mode", "32": "wakeup_mode"}
PLANES = {"31": "sueño", "32": "despertar"}
CODIGO = {"sueno": "sleep_mode", "despertar": "wakeup_mode"}  # claves de la app → código de la nube

# Días: bit 0 = domingo ... bit 6 = sábado
DIAS = ["dom", "lun", "mar", "mie", "jue", "vie", "sab"]
# Orden de la pantalla (lunes primero), como los horarios de la Magic Home
ORDEN_PANTALLA = [1, 2, 3, 4, 5, 6, 0]
NOMBRES = {"dom": "domingo", "lun": "lunes", "mar": "martes", "mie": "miércoles", "jue": "jueves",
           "vie": "viernes", "sab": "sábado"}

FORMA = {"31": (2, 11), "32": (2, 12)}
DP = {"sueno": "31", "despertar": "32"}  # claves de la app → número de dato

# El tono se puede elegir: probado en el Velador el 23/12/2026 con un despertar en azul
# (escribir_color_tuya.py). Con False, la pantalla y el servidor lo deshabilitan.
TONO_EDITABLE = True

TRANSICIONES = range(5, 121, 5)        # minutos: de 5 a 120, de 5 en 5
DURACIONES = range(0, 121, 5)          # despertar: 0 = no se apaga sola, después de 5 a 120


def a_bytes(valor):
    """Valor de un dato Raw → (bytes, cómo venía). La red local y la nube lo mandan en Base64."""
    if isinstance(valor, (bytes, bytearray)):
        return bytes(valor), "bytes"
    if not isinstance(valor, str):
        return None, f"tipo {type(valor).__name__}"
    texto = valor.strip()
    if texto == "":
        return b"", "vacío"
    try:
        return base64.b64decode(texto, validate=True), "Base64"
    except (binascii.Error, ValueError):
        pass
    if re.fullmatch(r"(?:[0-9a-fA-F]{2})+", texto):
        return bytes.fromhex(texto), "hex"
    return None, "texto que no es Base64 ni hex"


def texto_dias(mascara):
    if mascara == 0:
        return "una sola vez"
    if mascara & 0x7F == 0x7F:
        return "todos los días"
    return ", ".join(d for i, d in enumerate(DIAS) if mascara & (1 << i))


def hhmm(minutos):
    minutos %= 24 * 60
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def texto_minutos(m):
    h, m = divmod(m, 60)
    return f"{h} h {m:02d}" if h and m else f"{h} h" if h else f"{m} min"


def planes(b, cabecera, tam):
    """Los planes según una forma, o None si el largo o la cantidad no encajan."""
    if b is None or len(b) < cabecera or (len(b) - cabecera) % tam:
        return None
    cantidad = b[cabecera - 1]
    if cantidad * tam != len(b) - cabecera:
        return None
    lista = []
    for k in range(cantidad):
        n = b[cabecera + k * tam: cabecera + (k + 1) * tam]
        lista.append({"activado": n[0], "dias": n[1], "paso": n[2], "hora": n[3], "minuto": n[4],
                      "tono": n[5] * 100 + n[6], "saturacion": n[7], "valor": n[8], "brillo": n[9],
                      "temperatura": n[10], "duracion": n[11] if tam == 12 else None, "n": k})
    return lista


def tiempos(p, tipo):
    """(inicio, fin) en minutos, como los muestra SmartLife."""
    hora = p["hora"] * 60 + p["minuto"]
    trans = p["paso"] * 5
    if tipo == "despertar":  # la hora guardada es el pico
        return hora - trans, hora + (p["duracion"] or 0) * 5
    return hora, hora + trans  # sueño: la hora guardada es el inicio


def huella(b):
    """Identifica un valor sin mostrarlo (para detectar cambios entre leer y guardar)."""
    return hashlib.sha256(b).hexdigest()[:16]


# ---------- Para la pantalla ----------

def motivo_solo_smartlife(p):
    """Por qué un plan tiene algo que la app todavía no entiende (o None)."""
    if p["dias"] & 0x7F == 0:
        return "una sola vez"
    if p["activado"] not in (0, 1):
        return "estado desconocido"
    if p["valor"] == 0 and (p["brillo"] or p["temperatura"]):
        return "modo blanco"
    if p["hora"] > 23 or p["minuto"] > 59 or p["tono"] > 360 or p["saturacion"] > 100 or p["valor"] > 100:
        return "valores fuera de rango"
    return None


def fila(p, tipo):
    """Un plan → datos para la pantalla, al estilo de SmartLife. Sin bytes ni IDs."""
    inicio, fin = tiempos(p, tipo)
    mascara = p["dias"] & 0x7F
    dias = [bool(mascara & (1 << i)) for i in ORDEN_PANTALLA]
    texto = texto_dias(mascara)
    if mascara and mascara != 0x7F:
        nombres = [NOMBRES[DIAS[i]] for i in ORDEN_PANTALLA if mascara & (1 << i)]
        texto = ", ".join(nombres)
    texto = texto[:1].upper() + texto[1:]
    motivo = motivo_solo_smartlife(p)
    datos = {
        "inicio": hhmm(inicio), "fin": hhmm(fin),
        "dias": dias if mascara else None, "texto_dias": texto,
        "n": p["n"],  # número de plan dentro del valor (para escribir, junto con la huella)
        "transicion": p["paso"] * 5,
        "duracion": p["duracion"] * 5 if p["duracion"] is not None else None,
        # Byte de activado (confirmado): 01 activo, 00 desactivado
        "activo": {1: True, 0: False}.get(p["activado"]),
        "solo_smartlife": motivo,
        "color": None,
    }
    if not motivo:
        datos["color"] = {"tono": p["tono"], "saturacion": p["saturacion"], "valor": p["valor"]}
    return datos


def vista(codigo_a_valor):
    """Valores del estado de la nube ({código: valor}) → {"despertar": {...}, "sueno": {...}}.
    Solo los datos que estén. Cada uno: planes (filas), huella, o error si no se entiende."""
    salida = {}
    for clave, dp in (("despertar", "32"), ("sueno", "31")):
        codigo = DATOS[dp]
        if codigo not in codigo_a_valor:
            continue
        b, _ = a_bytes(codigo_a_valor[codigo])
        lista = planes(b, *FORMA[dp]) if b is not None else None
        if lista is None:
            salida[clave] = {"planes": [], "error": "No se pudo interpretar: editalos en SmartLife."}
            continue
        tipo = PLANES[dp]
        filas = [fila(p, tipo) for p in lista]
        filas.sort(key=lambda f: f["inicio"])
        salida[clave] = {"planes": filas, "huella": huella(b), "error": None}
    return salida


# ---------- Para escribir (la app) ----------

class ErrorPlan(ValueError):
    """Un cambio que no se puede hacer (valor fuera de rango, plan que no existe...). Texto para la pantalla."""


def _plan(b, dato, n):
    """(bytes, lista de planes, plan n, posición donde empieza, tamaño, tipo). Errores: ErrorPlan."""
    if dato not in DP:
        raise ErrorPlan("Ese dato no existe.")
    dp = DP[dato]
    cab, tam = FORMA[dp]
    lista = planes(b, cab, tam)
    if lista is None:
        raise ErrorPlan("El valor actual no encaja con el formato conocido: editalo en SmartLife.")
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(lista):
        raise ErrorPlan("Ese plan ya no existe.")
    return lista, lista[n], cab + n * tam, tam, PLANES[dp]


def contenido(b, dato, n):
    """Los bytes de un plan sin el de activado (hex): para reconocerlo después sin su número."""
    _, _, ini, tam, _ = _plan(b, dato, n)
    return b[ini + 1: ini + tam].hex().upper()


def buscar_por_contenido(b, dato, texto):
    """Los números de plan cuyo contenido (sin el byte de activado) es `texto`."""
    lista = planes(b, *FORMA[DP[dato]]) if dato in DP and b is not None else None
    return [p["n"] for p in lista or [] if contenido(b, dato, p["n"]) == texto]


def _controlar(antes, despues, ini, tam):
    """Fuera de los bytes del plan, todo idéntico (y el mismo largo)."""
    if len(antes) != len(despues) or any(antes[i] != despues[i] for i in range(len(antes))
                                         if not ini <= i < ini + tam):
        raise ErrorPlan("Error interno: el valor armado cambia más que ese plan. No se escribió nada.")


def con_activado(b, dato, n, activo):
    """El valor con solo el byte de activado del plan n cambiado (01 activo, 00 desactivado)."""
    _, p, ini, tam, _ = _plan(b, dato, n)
    if p["activado"] not in (0, 1):
        raise ErrorPlan("Ese plan tiene un estado que la app no conoce: cambialo en SmartLife.")
    nuevo = bytearray(b)
    nuevo[ini] = 1 if activo else 0
    nuevo = bytes(nuevo)
    _controlar(b, nuevo, ini, 1)
    return nuevo


def _minutos(texto):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(texto or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ErrorPlan("La hora de inicio no es válida (de 00:00 a 23:59).")
    return int(m.group(1)) * 60 + int(m.group(2))


def _entero(valor, nombre, permitidos):
    if isinstance(valor, bool) or not isinstance(valor, int) or valor not in permitidos:
        raise ErrorPlan(f"{nombre}: valor no válido.")
    return valor


CAMPOS = ("inicio", "dias", "transicion", "duracion", "tono", "saturacion", "valor")


def con_cambios(b, dato, n, cambios, con_tono=False):
    """El valor con los campos pedidos del plan n cambiados (varios a la vez); el resto idéntico.

    cambios: inicio ("HH:MM", la hora en que empieza, como la muestra la pantalla),
    dias (7 booleanos, lunes primero), transicion y duracion (minutos), saturacion,
    valor (brillo) y tono (solo si TONO_EDITABLE o con_tono). Valida rangos, al menos un día y que el
    plan termine dentro del día. Errores: ErrorPlan.
    """
    _, p, ini, tam, tipo = _plan(b, dato, n)
    if not isinstance(cambios, dict) or not cambios:
        raise ErrorPlan("No hay cambios.")
    desconocidos = set(cambios) - set(CAMPOS)
    if desconocidos:
        raise ErrorPlan("Ese campo no se puede cambiar.")
    motivo = motivo_solo_smartlife(p)
    if motivo and motivo != "modo blanco":
        raise ErrorPlan(f"Este plan se edita en SmartLife ({motivo}).")
    color = {"tono", "saturacion", "valor"} & set(cambios)
    if color and motivo == "modo blanco":
        raise ErrorPlan("El color de este plan se edita en SmartLife (modo blanco).")
    if "tono" in cambios and not (TONO_EDITABLE or con_tono):
        raise ErrorPlan("El tono todavía no se puede cambiar desde la app: cambialo en SmartLife.")
    if "duracion" in cambios and tipo != "despertar":
        raise ErrorPlan("Los planes de sueño no tienen duración.")

    inicio_actual, _ = tiempos(p, tipo)
    inicio = _minutos(cambios["inicio"]) if "inicio" in cambios else inicio_actual
    trans = _entero(cambios["transicion"], "Transición", TRANSICIONES) if "transicion" in cambios else p["paso"] * 5
    dur = None
    if tipo == "despertar":
        dur = _entero(cambios["duracion"], "Duración", DURACIONES) if "duracion" in cambios else p["duracion"] * 5
    if "dias" in cambios:
        dias = cambios["dias"]
        if not isinstance(dias, list) or len(dias) != 7 or not all(isinstance(d, bool) for d in dias):
            raise ErrorPlan("Días: valor no válido.")
        if not any(dias):
            raise ErrorPlan("Elegí al menos un día.")
        mascara = sum(1 << ORDEN_PANTALLA[k] for k, on in enumerate(dias) if on)
    else:
        mascara = p["dias"]

    # La hora guardada: el pico en los despertares (inicio + transición), el inicio en los de sueño
    hora = inicio + trans if tipo == "despertar" else inicio
    fin = hora + dur if tipo == "despertar" else inicio + trans
    if inicio < 0:
        raise ErrorPlan("El plan tiene que empezar el mismo día: con esa transición empezaría el día anterior.")
    if fin >= 24 * 60:
        raise ErrorPlan(f"El plan tiene que terminar dentro del día: así terminaría a las {hhmm(fin)} "
                        "del día siguiente.")

    nuevo = bytearray(b)
    nuevo[ini + 1] = mascara
    nuevo[ini + 2] = trans // 5
    nuevo[ini + 3], nuevo[ini + 4] = divmod(hora, 60)
    if "tono" in cambios:
        tono = _entero(cambios["tono"], "Tono", range(0, 361))
        nuevo[ini + 5], nuevo[ini + 6] = divmod(tono, 100)
    if "saturacion" in cambios:
        nuevo[ini + 7] = _entero(cambios["saturacion"], "Saturación", range(0, 101))
    if "valor" in cambios:
        nuevo[ini + 8] = _entero(cambios["valor"], "Brillo", range(1, 101))
    if tipo == "despertar":
        nuevo[ini + 11] = dur // 5
    nuevo = bytes(nuevo)
    _controlar(b, nuevo, ini, tam)
    # El byte de activado, el brillo B y la temperatura no se tocan nunca desde acá
    if nuevo[ini] != b[ini] or nuevo[ini + 9:ini + 11] != b[ini + 9:ini + 11]:
        raise ErrorPlan("Error interno: cambiaría bytes que no se editan. No se escribió nada.")
    return nuevo


# ---------- Agregar y sacar planes (programaciones con fade) ----------

MAXIMO = 4  # planes por dato


def firma(b, dato, n):
    """Cuándo actúa un plan (días, transición, hora y duración), en hex: para reconocer el de una
    programación aunque se le cambie el color o se lo apague."""
    _, _, ini, tam, _ = _plan(b, dato, n)
    return (b[ini + 1: ini + 5] + b[ini + 11: ini + tam]).hex().upper()


def con_plan_nuevo(b, dato, cambios, con_tono=False):
    """El valor con un plan más, activo y al final; los de antes quedan idénticos. El color se
    copia de otro plan del mismo tipo, salvo lo que venga en los cambios."""
    cab, tam = FORMA[DP[dato]]
    lista = planes(b, cab, tam)
    if lista is None:
        raise ErrorPlan("El valor actual no encaja con el formato conocido.")
    tipo = PLANES[DP[dato]]
    if len(lista) >= MAXIMO:
        raise ErrorPlan(f"Ya tiene {len(lista)} planes de {tipo}, que es el máximo: borrá uno primero.")
    modelo = next((p for p in sorted(lista, key=lambda p: p["activado"] != 1)
                   if not motivo_solo_smartlife(p) and p["valor"]), None)
    if modelo is None:
        raise ErrorPlan(f"Falta un plan de {tipo} con color para copiarle el color: creá uno en SmartLife.")
    ini = cab + modelo["n"] * tam
    mas = b[:cab - 1] + bytes([len(lista) + 1]) + b[cab:] + b"\x01" + b[ini + 1: ini + tam]
    nuevo = con_cambios(mas, dato, len(lista), cambios, con_tono)
    if nuevo[:cab - 1] != b[:cab - 1] or nuevo[cab:len(b)] != b[cab:] or len(nuevo) != len(b) + tam:
        raise ErrorPlan("Error interno: cambiaría otros planes. No se escribió nada.")
    return nuevo


def sin_plan(b, dato, n):
    """El valor sin el plan n; los demás quedan idénticos y en el mismo orden."""
    lista, _, ini, tam, _ = _plan(b, dato, n)
    cab = FORMA[DP[dato]][0]
    return b[:cab - 1] + bytes([len(lista) - 1]) + b[cab:ini] + b[ini + tam:]


def proxima_vuelta(b, dato, n, ahora):
    """Cuándo reactivar un plan apagado «solo esta vez»: el final del próximo disparo + 1 minuto.

    El próximo disparo es el primero (en un día marcado) cuyo final todavía no pasó: si está
    andando ahora, se saltea ese. None si el plan no tiene días (una sola vez)."""
    _, p, _, _, tipo = _plan(b, dato, n)
    mascara = p["dias"] & 0x7F
    if not mascara:
        return None
    _, fin = tiempos(p, tipo)
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    for k in range(-1, 8):  # desde ayer: un plan de ayer puede terminar hoy pasada la medianoche
        dia = hoy + datetime.timedelta(days=k)
        if not mascara & (1 << ((dia.weekday() + 1) % 7)):  # weekday: lunes 0; bit 0: domingo
            continue
        final = dia + datetime.timedelta(minutes=fin)
        if final > ahora:
            return final + datetime.timedelta(minutes=1)
    return None
