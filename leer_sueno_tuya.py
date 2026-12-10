"""Lee (solo lee) los planes de sueño y despertar de una luz Tuya y los muestra en hexadecimal.

Uso:
  python leer_sueno_tuya.py [Velador]                 lee y muestra
  python leer_sueno_tuya.py Velador --guardar "paso 1"  además guarda la captura en capturas_sueno/
  python leer_sueno_tuya.py --comparar "paso 1" "paso 2"  compara dos capturas (sin red)
  python leer_sueno_tuya.py Velador --pedir-reporte     (ver abajo: solo si lo aprobaste)

Datos (según la lista de funciones del Velador): 30 rhythm_mode, 31 sleep_mode, 32 wakeup_mode (Raw).

1. Red local: un status() (el pedido de lectura de siempre). No cambia nada en la luz.
2. Si falta alguno de esos datos, por la nube de Tuya (claves de tuya_nube.json): la
   especificación del dispositivo y su estado. Dos pedidos de lectura.
--pedir-reporte: le pide a la lámpara que vuelva a informar los datos 30, 31 y 32
   (updatedps). No los cambia, pero es un pedido extra a la lámpara: está apagado salvo
   que pases la opción Y confirmes escribiendo SI.

La lectura de cada plan es TENTATIVA (según la documentación de Tuya) y siempre dice
"sin confirmar". Si existe capturas_sueno/conocidos.json, compara con esos valores.
Nunca muestra claves, IDs ni IPs. capturas_sueno/ está en el .gitignore.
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
PLANES = {"31": "Sueño (sleep_mode)", "32": "Despertar (wakeup_mode)"}
SIN_CONFIRMAR = "(sin confirmar)"

SALIDA_OK, SALIDA_CONFIG, SALIDA_PERMISOS, SALIDA_OTRO = 0, 1, 2, 3

# Días: bit 0 = domingo ... bit 6 = sábado (documentación de Tuya, sin confirmar)
DIAS = ["dom", "lun", "mar", "mie", "jue", "vie", "sab"]

# Formas posibles según las páginas de Tuya (se contradicen): cabecera de 2 bytes
# (versión, cantidad) o de 3 (versión, modo, cantidad); planes de 12 u 11 bytes.
FORMAS = [
    ("Wi-Fi: cabecera de 2 bytes, planes de 12", 2, 12),
    ("estándar: cabecera de 2 bytes, planes de 11", 2, 11),
    ("con byte de modo: cabecera de 3, planes de 12", 3, 12),
    ("con byte de modo: cabecera de 3, planes de 11", 3, 11),
]
CAMPOS = ["activado", "días", "transición", "hora", "minuto", "tono (centenas)", "tono (resto)",
          "saturación", "valor", "brillo", "temperatura", "duración"]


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
        p = {"activado": n[0], "dias": n[1], "paso": n[2], "hora": n[3], "minuto": n[4],
             "tono": n[5] * 100 + n[6], "saturacion": n[7], "valor": n[8], "brillo": n[9],
             "temperatura": n[10], "duracion": n[11] if tam == 12 else None}
        lista.append(p)
    return lista


def describir(p):
    inicio = p["hora"] * 60 + p["minuto"]
    trans = p["paso"] * 5
    partes = [
        "activado" if p["activado"] == 1 else ("desactivado" if p["activado"] == 0 else f"activado={p['activado']}"),
        texto_dias(p["dias"]),
        f"hora {p['hora']:02d}:{p['minuto']:02d}",
        f"transición {trans} min (→ {hhmm(inicio + trans)})",
        f"tono {p['tono']} · saturación {p['saturacion']} % · valor {p['valor']} %",
        f"brillo {p['brillo']} % · temperatura {p['temperatura']} %",
    ]
    if p["duracion"] is not None:
        partes.append(f"duración {p['duracion'] * 5} min (→ {hhmm(inicio + trans + p['duracion'] * 5)})")
    return " · ".join(partes)


# ---------- Comparación con los valores conocidos ----------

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


TOLERANCIA_TONO = 15  # grados: los tonos conocidos son estimados por la posición del deslizante


def diferencia_tono(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)  # el tono da la vuelta: 355° y 5° están a 10°


def comparar_con_conocido(p, c):
    """Líneas campo por campo: «sí» o «no coincide» con el valor leído.
    Que coincida no confirma el formato: eso lo decidimos juntos."""
    lineas = []
    inicio = p["hora"] * 60 + p["minuto"]
    trans = p["paso"] * 5

    def comparar(nombre, leido, esperado, unidad=""):
        if leido == esperado:
            lineas.append(f"{nombre}: sí")
        else:
            lineas.append(f"{nombre}: no coincide (leído {leido}{unidad})")

    if "dias" in c:
        leidos = texto_dias(p["dias"])
        if (p["dias"] & 0x7F) == mascara_de(c["dias"]):
            lineas.append("días: sí")
        else:
            lineas.append(f"días: no coincide (leído {leidos})")
    if "inicio" in c:
        comparar("inicio", hhmm(inicio), c["inicio"])
    if "transicion" in c:
        comparar("transición", trans, c["transicion"], " min")
    if "duracion" in c:
        if p["duracion"] is None:
            lineas.append("duración: este formato no tiene byte de duración")
        elif isinstance(c["duracion"], (int, float)):
            comparar("duración", p["duracion"] * 5, c["duracion"], " min")
        else:
            # "off": la documentación se contradice sobre qué significa 0; solo se muestra
            lineas.append(f"duración (conocido «{c['duracion']}»): byte {p['duracion']:02X}, sin comparar")
    elif p["duracion"] is not None:
        lineas.append(f"duración (sin dato conocido): byte {p['duracion']:02X} = {p['duracion'] * 5} min")
    if "tono" in c:
        d = diferencia_tono(p["tono"], c["tono"])
        if d <= TOLERANCIA_TONO:
            lineas.append(f"tono: sí, dentro de ±{TOLERANCIA_TONO}° (leído {p['tono']}°)")
        else:
            lineas.append(f"tono: no coincide (leído {p['tono']}°)")
    if "saturacion" in c:
        comparar("saturación", p["saturacion"], c["saturacion"], " %")
    if "temperatura" in c:
        comparar("temperatura", p["temperatura"], c["temperatura"], " %")
    if "brillo" in c:
        # En color el brillo puede ser el valor (V) o el byte de brillo (B): se prueban los dos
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


def mostrar_conocidos(codigo, lista, conocidos):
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
            print(f"      {nombre} vs plan {lista.index(elegido) + 1}: " + " · ".join(comparar_con_conocido(elegido, c)))
        except (ValueError, KeyError, AttributeError):
            print(f"      {nombre}: en conocidos.json no tiene el formato esperado")


def mostrar_dato(dp, b, como, conocidos):
    nombre = DATOS[dp]
    if b is None:
        print(f"  {dp} {nombre}: no se entiende el valor ({como})")
        return
    print(f"  {dp} {nombre}: {len(b)} bytes ({como})")
    print(f"      {hexa(b) or '(vacío)'}")
    if dp not in PLANES:
        return
    alguna = False
    for nombre_forma, cab, tam in FORMAS:
        lista = planes(b, cab, tam)
        if lista is None:
            continue
        alguna = True
        print(f"    Lectura tentativa {SIN_CONFIRMAR} — {nombre_forma}:")
        cabecera = hexa(b[:cab])
        print(f"      cabecera {cabecera}: versión {b[0]}" + (f", modo {b[1]}" if cab == 3 else "") + f", {len(lista)} plan(es)")
        for k, p in enumerate(lista, 1):
            print(f"      plan {k}: {describir(p)}")
        mostrar_conocidos(nombre, lista, conocidos)
    if not alguna and b:
        print(f"    Lectura tentativa {SIN_CONFIRMAR}: el largo no encaja con ninguna forma de la documentación")


# ---------- Capturas ----------

def nombre_archivo(nombre):
    limpio = re.sub(r"[^\w\-]+", "_", nombre.strip(), flags=re.UNICODE).strip("_") or "captura"
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "_" + limpio + ".json"


def guardar(nombre, valores, fuente):
    os.makedirs(CARPETA, exist_ok=True)
    ruta = os.path.join(CARPETA, nombre_archivo(nombre))
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump({"nombre": nombre, "fecha": datetime.datetime.now().isoformat(timespec="seconds"),
                   "fuente": fuente, "datos": {dp: hexa(b) for dp, b in valores.items() if b is not None}},
                  f, ensure_ascii=False, indent=2)
    print(f"Captura guardada: capturas_sueno/{os.path.basename(ruta)}")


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
                    campo = f"  plan {(i - 2) // 12 + 1}, {CAMPOS[(i - 2) % 12]} {SIN_CONFIRMAR}"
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
        vistos = set()
        for grupo in ("status", "functions"):
            for f in espec["result"].get(grupo) or []:
                if isinstance(f, dict) and f.get("code") in DATOS.values() and f.get("code") not in vistos:
                    vistos.add(f["code"])
                    numero[f["code"]] = str(f.get("dp_id", ""))
                    print(f"  {f['code']}: dato {f.get('dp_id', '?')}, tipo {f.get('type', '?')}")
        for c in DATOS.values():
            if c not in vistos:
                print(f"  {c}: no figura en la especificación")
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
    ap.add_argument("--pedir-reporte", action="store_true",
                    help="pide a la lámpara que vuelva a informar 30, 31 y 32 (solo si lo aprobaste)")
    args = ap.parse_args(argv)

    if args.comparar:
        return comparar_capturas(*args.comparar)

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
    crudos = {}
    for dp in DATOS:
        if dp not in valores:
            print(f"  {dp} {DATOS[dp]}: no está")
            continue
        b, como = a_bytes(valores[dp])
        crudos[dp] = b
        mostrar_dato(dp, b, como, conocidos)

    if args.guardar:
        guardar(args.guardar, crudos, fuente)
    return salida


if __name__ == "__main__":
    sys.exit(main())
