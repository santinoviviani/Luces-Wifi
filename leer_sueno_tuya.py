"""Lee (solo lee) los planes de sueño y despertar de una luz Tuya y los muestra en hexadecimal.

Uso:
  python leer_sueno_tuya.py [Velador]                     lee y muestra
  python leer_sueno_tuya.py Velador --guardar "nombre"    además guarda la captura en capturas_sueno/
  python leer_sueno_tuya.py --comparar "A" "B"            compara dos capturas (sin red)
  python leer_sueno_tuya.py --prueba                      lista las pruebas (sin red)
  python leer_sueno_tuya.py Velador --prueba blanco       guarda la captura "antes: blanco" y dice qué hacer
  python leer_sueno_tuya.py Velador --pedir-reporte       (ver abajo: solo si lo aprobaste)

Datos (según la lista de funciones del Velador): 30 rhythm_mode, 31 sleep_mode, 32 wakeup_mode (Raw).

1. Red local: un status() (el pedido de lectura de siempre). No cambia nada en la luz.
2. Si falta alguno de esos datos, por la nube de Tuya (claves de tuya_nube.json): la
   especificación del dispositivo y su estado. Dos pedidos de lectura.
--pedir-reporte: le pide a la lámpara que vuelva a informar los datos 30, 31 y 32
   (updatedps). No los cambia, pero es un pedido extra a la lámpara: está apagado salvo
   que pases la opción Y confirmes escribiendo SI.

Formato confirmado con la primera lectura (comparada con lo que muestra SmartLife):
  cabecera 00 + cantidad de planes; sueño con planes de 11 bytes, despertar con planes de 12.
  Plan: activado · días (bit 0 = domingo) · transición (×5 min) · hora · minuto ·
        tono (centenas, resto) · saturación · valor · brillo · temperatura · [duración ×5 min]
  Despertar: la hora es el pico; inicio = hora − transición; fin = hora + duración; 0 = OFF.
  Sueño: la hora es el inicio; fin = hora + transición (apagado gradual).
Cada campo dice [confirmado] o [sin confirmar]. Si existe capturas_sueno/conocidos.json,
compara con esos valores. Nunca muestra claves, IDs ni IPs. capturas_sueno/ está en el .gitignore.
"""
import argparse
import base64
import binascii
import datetime
import json
import os
import re
import sys

CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "capturas_sueno")
DATOS = {"30": "rhythm_mode", "31": "sleep_mode", "32": "wakeup_mode"}
PLANES = {"31": "sueño", "32": "despertar"}
CONFIRMADO, SIN_CONFIRMAR = "[confirmado]", "[sin confirmar]"

SALIDA_OK, SALIDA_CONFIG, SALIDA_PERMISOS, SALIDA_OTRO = 0, 1, 2, 3

# Días: bit 0 = domingo ... bit 6 = sábado (confirmado con la primera lectura)
DIAS = ["dom", "lun", "mar", "mie", "jue", "vie", "sab"]

# Forma confirmada: cabecera de 2 bytes; sueño 11 bytes por plan, despertar 12
FORMA = {"31": (2, 11), "32": (2, 12)}
# Otras formas de la documentación: solo se prueban si la confirmada no encaja
OTRAS_FORMAS = [
    ("cabecera de 2 bytes, planes de 12", 2, 12),
    ("cabecera de 2 bytes, planes de 11", 2, 11),
    ("cabecera de 3 (con modo), planes de 12", 3, 12),
    ("cabecera de 3 (con modo), planes de 11", 3, 11),
]
CAMPOS = ["activado", "días", "transición", "hora", "minuto", "tono (centenas)", "tono (resto)",
          "saturación", "valor", "brillo", "temperatura", "duración"]
# Campos confirmados con tus valores (primera lectura). El tono no: solo se vio 0°, que no
# prueba la cuenta centenas × 100 + resto; B y temperatura: solo se vieron en 0 (todo en color).
CONFIRMADOS = {"cabecera", "días", "hora", "minuto", "transición", "duración", "saturación", "valor"}

# Pruebas para confirmar lo que falta. Cada una usa un plan de prueba que creás y borrás vos.
# desactivado, una_vez y customize reusan el plan de prueba que crea «blanco».
CREA_EL_PLAN = {"desactivado": "blanco", "una_vez": "blanco", "customize": "blanco"}
PRUEBAS = {
    "blanco": ("Modo blanco", [
        "Creá un plan de DESPERTAR nuevo (te queda un solo lugar libre de 4).",
        "Ponelo en BLANCO (no color), brillo 40 % y la temperatura en un extremo (todo cálido).",
        "Elegí una hora y días que no molesten. No toques tus planes reales."],
        "un plan más (4); en ese plan tono, saturación y valor en 0, brillo (B) 40 y temperatura 0 o 100."),
    "desactivado": ("Plan desactivado", [
        "Con el plan de prueba ya creado, apagá su interruptor (solo el del plan de prueba)."],
        "en ese plan, el byte «activado» pasa de 01 a 00 y nada más cambia."),
    "una_vez": ("Una sola vez", [
        "En el plan de prueba, sacá todos los días de repetición (que quede para una sola vez)."],
        "días = 00. Ver si el largo cambia: el formato no tiene campo de fecha."),
    "customize": ("Customize apagado", [
        "En el plan de prueba, apagá «Customize»."],
        "no se sabe: puede que use valores por defecto o que aparezca otro byte."),
    "segundo_sueno": ("Más de un plan de sueño", [
        "Creá un plan de SUEÑO nuevo de prueba, con hora y días que no molesten."],
        "en el sueño, cantidad 02 y largo 2 + 22 = 24 bytes."),
}


# ---------- Utilidades sin red ----------

def tapar(texto, secretos):
    texto = str(texto or "")
    for s in secretos:
        if s:
            texto = texto.replace(str(s), "…")
    return texto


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


def hexa(b):
    return " ".join(f"{x:02X}" for x in b)


def texto_dias(mascara):
    if mascara == 0:
        return "una sola vez"
    if mascara & 0x7F == 0x7F:
        return "todos los días"
    return ", ".join(d for i, d in enumerate(DIAS) if mascara & (1 << i))


def hhmm(minutos):
    minutos %= 24 * 60
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def marca(campo):
    return CONFIRMADO if campo in CONFIRMADOS else SIN_CONFIRMAR


def planes(b, cabecera, tam):
    """Los planes según una forma, o None si el largo o la cantidad no encajan."""
    if len(b) < cabecera or (len(b) - cabecera) % tam:
        return None
    cantidad = b[cabecera - 1]
    if cantidad * tam != len(b) - cabecera:
        return None
    lista = []
    for k in range(cantidad):
        n = b[cabecera + k * tam: cabecera + (k + 1) * tam]
        lista.append({"activado": n[0], "dias": n[1], "paso": n[2], "hora": n[3], "minuto": n[4],
                      "tono": n[5] * 100 + n[6], "saturacion": n[7], "valor": n[8], "brillo": n[9],
                      "temperatura": n[10], "duracion": n[11] if tam == 12 else None})
    return lista


def tiempos(p, tipo):
    """(inicio, fin) en minutos, como los muestra SmartLife."""
    hora = p["hora"] * 60 + p["minuto"]
    trans = p["paso"] * 5
    if tipo == "despertar":  # la hora guardada es el pico
        return hora - trans, hora + (p["duracion"] or 0) * 5
    return hora, hora + trans  # sueño: la hora guardada es el inicio


def texto_minutos(m):
    h, m = divmod(m, 60)
    return f"{h} h {m:02d}" if h and m else f"{h} h" if h else f"{m} min"


def describir(p, tipo):
    """Líneas de un plan, estilo SmartLife, con cada campo marcado."""
    inicio, fin = tiempos(p, tipo)
    trans = p["paso"] * 5
    lineas = [f"{hhmm(inicio)} ~ {hhmm(fin)} {marca('hora')} · {texto_dias(p['dias'])} {marca('días')}"]
    if tipo == "despertar":
        dur = p["duracion"] * 5
        queda = f"queda {texto_minutos(dur)}" if dur else "no se apaga sola (OFF)"
        lineas.append(f"sube en {texto_minutos(trans)} hasta las {p['hora']:02d}:{p['minuto']:02d} "
                      f"{marca('transición')} · {queda} {marca('duración')}")
    else:
        lineas.append(f"se apaga en {texto_minutos(trans)} {marca('transición')}")
    lineas.append(f"color: tono {p['tono']}° {marca('tono')} · saturación {p['saturacion']} % {marca('saturación')}"
                  f" · brillo (valor) {p['valor']} % {marca('valor')}")
    lineas.append(f"brillo B {p['brillo']} % · temperatura {p['temperatura']} % {SIN_CONFIRMAR} (¿modo blanco?)")
    activo = {1: "sí (byte 01)", 0: "no (byte 00)"}.get(p["activado"], f"byte {p['activado']:02X}")
    lineas.append(f"activado: {activo} {SIN_CONFIRMAR}")
    return lineas


def describir_crudo(p):
    """Para formas no confirmadas: los campos tal cual, sin interpretar la hora."""
    partes = [f"activado {p['activado']:02X}", texto_dias(p["dias"]), f"hora {p['hora']:02d}:{p['minuto']:02d}",
              f"transición {p['paso'] * 5} min", f"tono {p['tono']}", f"saturación {p['saturacion']}",
              f"valor {p['valor']}", f"brillo {p['brillo']}", f"temperatura {p['temperatura']}"]
    if p["duracion"] is not None:
        partes.append(f"duración {p['duracion'] * 5} min")
    return " · ".join(partes)


# ---------- Comparación con los valores conocidos ----------

TOLERANCIA_TONO = 15  # grados: los tonos conocidos son estimados por la posición del deslizante


def mascara_de(dias):
    if dias in ("todos", "todos los días"):
        return 0x7F
    m = 0
    for d in dias:
        m |= 1 << DIAS.index(d)
    return m


def minutos(t):
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def diferencia_tono(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)  # el tono da la vuelta: 355° y 5° están a 10°


def comparar_con_conocido(p, c, tipo):
    """Campo por campo: «sí» o «no coincide» con el valor leído."""
    lineas = []
    inicio, fin = tiempos(p, tipo)
    trans = p["paso"] * 5

    def comparar(nombre, leido, esperado, unidad=""):
        lineas.append(f"{nombre}: sí" if leido == esperado else f"{nombre}: no coincide (leído {leido}{unidad})")

    if "dias" in c:
        if (p["dias"] & 0x7F) == mascara_de(c["dias"]):
            lineas.append("días: sí")
        else:
            lineas.append(f"días: no coincide (leído {texto_dias(p['dias'])})")
    if "inicio" in c:
        comparar("inicio", hhmm(inicio), c["inicio"])
    if "fin" in c:
        comparar("fin", hhmm(fin), c["fin"])
    if "transicion" in c:
        comparar("transición", trans, c["transicion"], " min")
    if "duracion" in c:
        if p["duracion"] is None:
            lineas.append("duración: este plan no tiene byte de duración")
        elif isinstance(c["duracion"], (int, float)):
            comparar("duración", p["duracion"] * 5, c["duracion"], " min")
        else:
            lineas.append(f"duración (conocido «{c['duracion']}»): byte {p['duracion']:02X}, sin comparar")
    if "tono" in c:
        if diferencia_tono(p["tono"], c["tono"]) <= TOLERANCIA_TONO:
            lineas.append(f"tono: sí, dentro de ±{TOLERANCIA_TONO}° (leído {p['tono']}°)")
        else:
            lineas.append(f"tono: no coincide (leído {p['tono']}°)")
    if "saturacion" in c:
        comparar("saturación", p["saturacion"], c["saturacion"], " %")
    if "temperatura" in c:
        comparar("temperatura", p["temperatura"], c["temperatura"], " %")
    if "brillo" in c:
        # En color el brillo es el valor (V); B parece ser el del modo blanco (sin confirmar)
        comparar("brillo = valor (V)", p["valor"], c["brillo"], " %")
        comparar("brillo = brillo (B)", p["brillo"], c["brillo"], " %")
    return lineas


def control_conocido(c):
    """Los valores conocidos entre sí: inicio + transición + duración tiene que dar el fin."""
    try:
        if all(k in c for k in ("inicio", "fin", "transicion")):
            dur = c.get("duracion", 0)
            dur = dur if isinstance(dur, (int, float)) else 0
            if (minutos(c["inicio"]) + c["transicion"] + dur) % 1440 != minutos(c["fin"]):
                return "ojo: en conocidos.json, inicio + transición + duración no da el fin"
    except (ValueError, TypeError, AttributeError):
        return "ojo: en conocidos.json, alguna hora no tiene el formato HH:MM"
    return None


def leer_conocidos():
    ruta = os.path.join(CARPETA, "conocidos.json")
    if not os.path.isfile(ruta):
        return {}
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        print("(capturas_sueno/conocidos.json no se pudo leer: no comparo)")
        return {}


def mostrar_conocidos(codigo, lista, conocidos, tipo):
    for i, c in enumerate(conocidos.get(codigo) or [], 1):
        if not isinstance(c, dict):
            continue
        nombre = c.get("nombre") or f"conocido {i}"
        aviso = control_conocido(c)
        if aviso:
            print(f"      {nombre}: {aviso}")
        try:
            # El plan leído con los mismos días; si no hay, el mismo número de orden
            elegido = next((p for p in lista if "dias" in c and (p["dias"] & 0x7F) == mascara_de(c["dias"])), None)
            if elegido is None and i <= len(lista):
                elegido = lista[i - 1]
            if elegido is None:
                print(f"      {nombre}: no hay un plan leído para comparar")
                continue
            print(f"      {nombre} vs plan {lista.index(elegido) + 1}: "
                  + " · ".join(comparar_con_conocido(elegido, c, tipo)))
        except (ValueError, KeyError, AttributeError):
            print(f"      {nombre}: en conocidos.json no tiene el formato esperado")


def mostrar_dato(dp, b, como, conocidos):
    """Muestra el dato; devuelve True si se pudo leer con la forma confirmada."""
    nombre = DATOS[dp]
    if b is None:
        print(f"  {dp} {nombre}: no se entiende el valor ({como})")
        return False
    print(f"  {dp} {nombre}: {len(b)} bytes ({como})")
    print(f"      {hexa(b) or '(vacío)'}")
    if dp not in PLANES:
        return True
    tipo = PLANES[dp]
    cab, tam = FORMA[dp]
    lista = planes(b, cab, tam)
    if lista is not None:
        print(f"    {tipo.capitalize()}: versión {b[0]}, {len(lista)} plan(es) de {tam} bytes {marca('cabecera')}")
        for k, p in enumerate(lista, 1):
            texto = describir(p, tipo)
            print(f"      plan {k}: {texto[0]}")
            for linea in texto[1:]:
                print(f"              {linea}")
        mostrar_conocidos(nombre, lista, conocidos, tipo)
        return True
    print(f"    Ojo: no encaja con la forma confirmada (cabecera de {cab}, planes de {tam} bytes).")
    alguna = False
    for nombre_forma, cab, tam in OTRAS_FORMAS:
        otra = planes(b, cab, tam)
        if otra is None:
            continue
        alguna = True
        print(f"    Lectura tentativa {SIN_CONFIRMAR} — {nombre_forma}:")
        for k, p in enumerate(otra, 1):
            print(f"      plan {k}: {describir_crudo(p)}")
    if not alguna and b:
        print(f"    Tampoco encaja con ninguna otra forma de la documentación.")
    return False


def listar_pruebas():
    print("Pruebas (cada una con un plan de prueba que creás y borrás vos; tus planes reales no se tocan):")
    for clave, (titulo, _, espero) in PRUEBAS.items():
        print(f"  {clave:14s} {titulo}: espero {espero}")
    print("Uso: python leer_sueno_tuya.py Velador --prueba NOMBRE")
    print("     (primero guarda la captura «antes» y después te dice qué hacer en SmartLife)")


def proponer_prueba(clave, ruta_antes):
    titulo, pasos, espero = PRUEBAS[clave]
    print()
    print(f"== Prueba: {titulo}")
    print(f"Antes de tocar SmartLife: copiá la captura de tus planes reales FUERA del repo")
    print(f"  (por ejemplo a Documentos): capturas_sueno/{os.path.basename(ruta_antes)}")
    print("En SmartLife:")
    for n, paso in enumerate(pasos, 1):
        print(f"  {n}. {paso}")
    print(f"Qué espero ver: {espero}")
    print("Después:")
    print(f'  python leer_sueno_tuya.py Velador --guardar "después: {clave}"')
    print(f'  python leer_sueno_tuya.py --comparar "antes: {clave}" "después: {clave}"')
    base = CREA_EL_PLAN.get(clave, clave)
    if base != clave:
        print(f"(Esta prueba usa el plan de prueba que creaste en «{base}».)")
    print("Cuando ya no uses el plan de prueba, borralo y comprobá que todo volvió a como estaba:")
    print(f'  python leer_sueno_tuya.py Velador --guardar "limpio: {base}"')
    print(f'  python leer_sueno_tuya.py --comparar "antes: {base}" "limpio: {base}"   (tiene que dar todo igual)')


# ---------- Capturas ----------

def nombre_archivo(nombre):
    limpio = re.sub(r"[^\w\-]+", "_", nombre.strip(), flags=re.UNICODE).strip("_") or "captura"
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "_" + limpio + ".json"


def guardar(nombre, valores, fuente):
    os.makedirs(CARPETA, exist_ok=True)
    ruta = os.path.join(CARPETA, nombre_archivo(nombre))
    base, n = ruta[:-5], 2
    while os.path.exists(ruta):  # nunca pisar una captura (dos en el mismo segundo)
        ruta, n = f"{base}-{n}.json", n + 1
    with open(ruta, "x", encoding="utf-8") as f:
        json.dump({"nombre": nombre, "fecha": datetime.datetime.now().isoformat(timespec="seconds"),
                   "fuente": fuente, "datos": {dp: hexa(b) for dp, b in valores.items() if b is not None}},
                  f, ensure_ascii=False, indent=2)
    print(f"Captura guardada: capturas_sueno/{os.path.basename(ruta)}")
    return ruta


def buscar_captura(nombre):
    if os.path.isfile(nombre):
        return nombre
    candidatas = []
    if os.path.isdir(CARPETA):
        for archivo in sorted(os.listdir(CARPETA)):
            if not archivo.endswith(".json") or archivo == "conocidos.json":
                continue
            ruta = os.path.join(CARPETA, archivo)
            try:
                with open(ruta, encoding="utf-8") as f:
                    if json.load(f).get("nombre") == nombre or archivo == nombre:
                        candidatas.append(ruta)
            except (OSError, ValueError, AttributeError):
                pass
    return candidatas[-1] if candidatas else None  # la más nueva con ese nombre


def comparar_capturas(a, b):
    rutas = [buscar_captura(a), buscar_captura(b)]
    for nombre, ruta in zip((a, b), rutas):
        if ruta is None:
            print(f"No encontré la captura «{nombre}» en capturas_sueno/.")
            return SALIDA_CONFIG
    datos = []
    for ruta in rutas:
        with open(ruta, encoding="utf-8") as f:
            datos.append(json.load(f).get("datos", {}))
    print(f"Comparo «{a}» → «{b}»")
    for dp, nombre in DATOS.items():
        x = bytes.fromhex(datos[0].get(dp, "").replace(" ", "")) if dp in datos[0] else None
        y = bytes.fromhex(datos[1].get(dp, "").replace(" ", "")) if dp in datos[1] else None
        if x is None or y is None:
            print(f"  {dp} {nombre}: falta en {'la primera' if x is None else 'la segunda'} captura")
            continue
        if x == y:
            print(f"  {dp} {nombre}: igual ({len(x)} bytes)")
            continue
        print(f"  {dp} {nombre}: cambió ({len(x)} → {len(y)} bytes)")
        for i in range(max(len(x), len(y))):
            va = f"{x[i]:02X}" if i < len(x) else "--"
            vb = f"{y[i]:02X}" if i < len(y) else "--"
            if va != vb:
                campo = ""
                if dp in PLANES and i >= 2:
                    tam = FORMA[dp][1]
                    nombre_campo = CAMPOS[(i - 2) % tam]
                    clave = "hora" if nombre_campo in ("hora", "minuto") else nombre_campo.split(" ")[0]
                    campo = f"  plan {(i - 2) // tam + 1}, {nombre_campo} {marca(clave)}"
                elif i < 2:
                    campo = "  cabecera"
                print(f"      byte {i:3d}: {va} → {vb}{campo}")
    return SALIDA_OK


# ---------- Lectura ----------

def buscar_luz(nombre):
    import luces_lib
    tuyas = [l for l in luces_lib.LUCES if type(l).__name__ == "LuzTuya"]
    luz = next((l for l in tuyas if l.nombre.lower() == nombre.lower()), None)
    if luz is None:
        print(f"No hay una luz Tuya llamada «{nombre}». Las Tuya son: {', '.join(l.nombre for l in tuyas)}.")
    return luz


def leer_local(luz, secretos):
    """dps de status() (o None si no contestó). Un pedido de lectura, hasta 2 intentos."""
    for _ in range(2):
        try:
            r = luz._nuevo().status()
        except Exception as e:
            print(f"Red local: falló ({type(e).__name__}).")
            continue
        if isinstance(r, dict) and isinstance(r.get("dps"), dict):
            return r["dps"]
        if isinstance(r, dict) and "Error" in r:
            print(f"Red local: la luz no contestó bien ({tapar(r.get('Error'), secretos)}).")
    return None


def pedir_reporte(luz, secretos):
    print("--pedir-reporte le pide a la lámpara que vuelva a informar los datos 30, 31 y 32.")
    print("No cambia nada, pero es un pedido extra a la lámpara.")
    if input("Escribí SI para seguir: ").strip() != "SI":
        print("No mandé nada.")
        return None
    try:
        r = luz._nuevo().updatedps([int(dp) for dp in DATOS])
    except Exception as e:
        print(f"Pedido de reporte: falló ({type(e).__name__}).")
        return None
    if isinstance(r, dict) and isinstance(r.get("dps"), dict):
        return r["dps"]
    if isinstance(r, dict) and "Error" in r:
        print(f"Pedido de reporte: la luz no contestó bien ({tapar(r.get('Error'), secretos)}).")
    else:
        print("Pedido de reporte: la luz no devolvió datos en la respuesta.")
    return None


def leer_nube(id_luz):
    """(valores por número de dato, código de salida). Especificación + estado, solo lectura."""
    import nube_tuya
    from horarios_tuya import ErrorNube
    try:
        claves = nube_tuya.leer_claves()
    except ErrorNube as e:
        print(f"Nube: {e}")
        return {}, SALIDA_CONFIG
    secretos = (claves[1], claves[2], id_luz)
    try:
        cliente = nube_tuya._cliente(claves)
        espec = cliente.cloudrequest(f"/v1.1/devices/{id_luz}/specifications")
        estado = cliente.cloudrequest(f"/v1.0/devices/{id_luz}/status")
    except ErrorNube as e:
        print(f"Nube: {tapar(e, secretos)}")
        return {}, SALIDA_PERMISOS if e.tipo == "permisos" else SALIDA_CONFIG if e.tipo == "config" else SALIDA_OTRO
    except Exception as e:
        print(f"Nube: sin conexión ({type(e).__name__}).")
        return {}, SALIDA_OTRO
    salida = SALIDA_OK
    numero = {}  # código → número de dato, según la especificación
    for nombre, r in (("especificación", espec), ("estado", estado)):
        if not isinstance(r, dict) or r.get("success") is not True:
            r = r if isinstance(r, dict) else {}
            if "success" not in r and "Error" in r:
                print(f"Nube ({nombre}): sin conexión con la nube.")
                salida = salida or SALIDA_OTRO
                continue
            e = nube_tuya._error_de_tuya(r.get("code"), r.get("msg"), secretos)
            print(f"Nube ({nombre}): {e}")
            salida = salida or (SALIDA_PERMISOS if e.tipo == "permisos" else SALIDA_CONFIG if e.tipo == "config" else SALIDA_OTRO)
    if isinstance(espec, dict) and espec.get("success") is True and isinstance(espec.get("result"), dict):
        print("Nube (especificación):")
        # functions = instrucciones (se podrían mandar); status = solo se informan
        grupos = {}
        for grupo in ("functions", "status"):
            for f in espec["result"].get(grupo) or []:
                if isinstance(f, dict) and f.get("code") in DATOS.values():
                    grupos.setdefault(f["code"], {})[grupo] = f
        for c in DATOS.values():
            if c not in grupos:
                print(f"  {c}: no figura en la especificación")
                continue
            f = grupos[c].get("status") or grupos[c].get("functions")
            numero[c] = str(f.get("dp_id", ""))
            donde = ("en functions y status (se podría mandar)" if len(grupos[c]) == 2 else
                     "solo en functions (se podría mandar)" if "functions" in grupos[c] else
                     "solo en status (no figura como instrucción)")
            print(f"  {c}: dato {f.get('dp_id', '?')}, tipo {f.get('type', '?')}, {donde}")
    valores = {}
    if isinstance(estado, dict) and estado.get("success") is True and isinstance(estado.get("result"), list):
        por_codigo = {s.get("code"): s.get("value") for s in estado["result"] if isinstance(s, dict)}
        for dp, codigo in DATOS.items():
            if codigo in por_codigo:
                if numero.get(codigo) and numero[codigo] != dp:
                    print(f"  Ojo: en la nube {codigo} es el dato {numero[codigo]}, no el {dp}.")
                valores[dp] = por_codigo[codigo]
    return valores, salida


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lee (solo lee) los planes de sueño y despertar de una luz Tuya.")
    ap.add_argument("luz", nargs="?", default="Velador")
    ap.add_argument("--guardar", metavar="NOMBRE", help="guarda la lectura en capturas_sueno/")
    ap.add_argument("--comparar", nargs=2, metavar=("A", "B"), help="compara dos capturas (sin red)")
    ap.add_argument("--prueba", nargs="?", const="", metavar="NOMBRE",
                    help="guarda la captura «antes» y dice qué hacer en SmartLife; sin nombre, lista las pruebas")
    ap.add_argument("--pedir-reporte", action="store_true",
                    help="pide a la lámpara que vuelva a informar 30, 31 y 32 (solo si lo aprobaste)")
    args = ap.parse_args(argv)

    if args.comparar:
        return comparar_capturas(*args.comparar)
    if args.prueba is not None and args.prueba not in PRUEBAS:
        if args.prueba:
            print(f"No conozco la prueba «{args.prueba}».")
        listar_pruebas()
        return SALIDA_OK if not args.prueba else SALIDA_CONFIG
    if args.prueba and args.guardar:
        print("--prueba ya guarda su propia captura «antes»: usá una sola de las dos opciones.")
        return SALIDA_CONFIG

    luz = buscar_luz(args.luz)
    if luz is None:
        return SALIDA_CONFIG
    id_luz = luz.datos[0]
    secretos = tuple(luz.datos)
    print(f"Luz: {luz.nombre}")

    dps = leer_local(luz, secretos) or {}
    valores, fuente = {}, "local"
    for dp in DATOS:
        if dp in dps:
            valores[dp] = dps[dp]
    faltan = [dp for dp in DATOS if dp not in valores]
    print("Red local: " + ("están los datos 30, 31 y 32." if not faltan else
                          f"faltan los datos {', '.join(faltan)}."))

    if faltan and args.pedir_reporte:
        reporte = pedir_reporte(luz, secretos) or {}
        for dp in faltan:
            if dp in reporte:
                valores[dp] = reporte[dp]
        faltan = [dp for dp in DATOS if dp not in valores]
    elif faltan:
        print("  (Se puede probar --pedir-reporte, solo si lo aprobaste.)")

    salida = SALIDA_OK
    if faltan:
        print("Pruebo por la nube de Tuya.")
        de_nube, salida = leer_nube(id_luz)
        for dp in faltan:
            if dp in de_nube:
                valores[dp] = de_nube[dp]
                fuente = "local y nube" if any(d not in faltan for d in valores) else "nube"

    if not valores:
        print("No conseguí ninguno de los datos 30, 31 y 32.")
        return salida or SALIDA_OTRO

    conocidos = leer_conocidos()
    print("Valores:")
    crudos, legibles = {}, True
    for dp in DATOS:
        if dp not in valores:
            print(f"  {dp} {DATOS[dp]}: no está")
            legibles = legibles and dp not in PLANES
            continue
        b, como = a_bytes(valores[dp])
        crudos[dp] = b
        legibles = mostrar_dato(dp, b, como, conocidos) and legibles

    if args.guardar:
        guardar(args.guardar, crudos, fuente)
    if args.prueba:
        # Primero la captura «antes»; si no se pudo leer bien, no se propone nada
        if not legibles:
            print("No propongo la prueba: los planes no se leyeron completos o no encajan con el formato.")
            return salida or SALIDA_OTRO
        ruta = guardar(f"antes: {args.prueba}", crudos, fuente)
        proponer_prueba(args.prueba, ruta)
    return salida


if __name__ == "__main__":
    sys.exit(main())
