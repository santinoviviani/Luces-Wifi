"""Escribe los planes de sueño o despertar de una luz Tuya por la nube. MANDA A LA LÁMPARA:
lo corre el usuario, no el agente.

Uso (un dato por vez):
  python escribir_sueno_tuya.py Velador --dato sueno --reenviar-igual
  python escribir_sueno_tuya.py Velador --dato despertar --reenviar-igual
  python escribir_sueno_tuya.py Velador --dato sueno --restaurar "ARCHIVO o NOMBRE de una captura"

  python escribir_sueno_tuya.py Velador --dato sueno --plan 2 --hora 04:00

  --reenviar-igual  manda de vuelta exactamente el valor que tiene hoy el dato, sin cambios.
  --restaurar       manda el valor guardado en una captura de capturas_sueno/.
  --plan N con UN campo: --hora HH:MM, --dias lun,mar (o todos), --transicion MIN, --tono 0-360,
                    --saturacion 0-100 o --brillo 0-100. Cambia solo los bytes de ese campo en ese
                    plan; todo lo demás queda idéntico. El plan 1 de sueño, cualquier plan de
                    despertar y los que coinciden con conocidos.json son planes reales: se niega
                    sin --es-un-plan-real.

Pasos, en orden:
  1. Lee por la nube la especificación (el dato tiene que figurar en «functions», si no, se
     frena) y el estado actual.
  2. Guarda automáticamente la captura «antes de enviar: ...» en capturas_sueno/ (ignorada
     por git) y recuerda copiarla fuera del repo.
  3. Muestra qué va a mandar (dato, largo, hex y lectura de los planes) y pide escribir ENVIAR.
  4. Manda una sola vez: POST /v1.0/iot-03/devices/{id}/commands con el valor en Base64.
     Si la nube da error, lo muestra (sin claves ni IDs) y termina: no reintenta ni prueba
     otro camino.
  5. Relee por la nube (hasta RELECTURAS veces) y dice si coincide; si no, qué bytes difieren
     y cómo volver con --restaurar.
Solo sleep_mode y wakeup_mode: rhythm_mode nunca se manda. Nunca muestra claves, IDs ni IPs.
"""
import argparse
import base64
import json
import os
import sys
import time

import leer_sueno_tuya as lst

DATOS = {"sueno": ("31", "sleep_mode"), "despertar": ("32", "wakeup_mode")}
PALABRA = "ENVIAR"
RELECTURAS = 3
ESPERA = 4  # segundos entre el envío y cada relectura (la lámpara tarda en informar)

SALIDA_OK, SALIDA_FRENO, SALIDA_PERMISOS, SALIDA_OTRO = 0, 1, 2, 3


class Freno(Exception):
    """Algo impide seguir. El texto es para la pantalla (sin claves ni IDs)."""

    def __init__(self, texto, salida=SALIDA_FRENO):
        super().__init__(texto)
        self.salida = salida


# Campo → posiciones dentro del plan (bytes desde el inicio del plan)
CAMPOS_EDITABLES = {
    "hora": (3, 4),          # hora y minuto guardados (sueño: inicio; despertar: pico)
    "dias": (1,),
    "transicion": (2,),
    "tono": (5, 6),          # centenas y resto (codificación sin confirmar)
    "saturacion": (7,),
    "brillo": (8,),          # el «valor»: el brillo confirmado en color
}
NOMBRES_CAMPO = {"hora": "hora", "dias": "días", "transicion": "transición", "tono": "tono",
                 "saturacion": "saturación", "brillo": "brillo"}


def bytes_del_campo(campo, texto):
    """Valor pedido (texto de la línea de comandos) → bytes del campo. Errores: Freno."""
    texto = str(texto).strip()
    try:
        if campo == "hora":
            h, m = texto.split(":")
            h, m = int(h), int(m)
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError
            return [h, m]
        if campo == "dias":
            if texto.lower() in ("todos", "todos los días"):
                return [0x7F]
            dias = [d.strip().lower() for d in texto.split(",") if d.strip()]
            if not dias:
                raise Freno("--dias: elegí al menos un día («una sola vez» no está confirmado).")
            mascara = 0
            for d in dias:
                if d not in lst.DIAS:
                    raise Freno(f"--dias: «{d}» no es un día. Usá {', '.join(lst.DIAS)} o «todos».")
                mascara |= 1 << lst.DIAS.index(d)
            return [mascara]
        n = int(texto)
    except Freno:
        raise
    except ValueError:
        raise Freno(f"--{campo}: «{texto}» no es un valor válido.")
    if campo == "transicion":
        if n % 5 or not 5 <= n <= 120:
            raise Freno("--transicion: de 5 a 120 minutos, de 5 en 5.")
        return [n // 5]
    if campo == "tono":
        if not 0 <= n <= 360:
            raise Freno("--tono: de 0 a 360.")
        return [n // 100, n % 100]
    if not 0 <= n <= 100:
        raise Freno(f"--{campo}: de 0 a 100.")
    return [n]


def es_plan_conocido(p, tipo, conocidos_del_dato):
    """True si el plan coincide (días, inicio y transición) con uno de los reales de conocidos.json."""
    inicio, _ = lst.tiempos(p, tipo)
    for c in conocidos_del_dato or []:
        try:
            if ((p["dias"] & 0x7F) == lst.mascara_de(c["dias"]) and lst.hhmm(inicio) == c["inicio"]
                    and p["paso"] * 5 == c["transicion"]):
                return c.get("nombre") or "un plan conocido"
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return None


def cambiar_campo(actual, dp, numero, campo, texto, es_real):
    """El valor completo con un solo campo cambiado en un plan. Errores y protecciones: Freno."""
    cab, tam = lst.FORMA[dp]
    tipo = lst.PLANES[dp]
    lista = lst.planes(actual, cab, tam)
    if lista is None:
        raise Freno("El valor actual no encaja con el formato confirmado. No mando nada.")
    if not 1 <= numero <= len(lista):
        raise Freno(f"El plan {numero} no existe: {tipo} tiene {len(lista)} plan(es). No mando nada.")
    p = lista[numero - 1]
    if not es_real:
        if tipo == "despertar":
            raise Freno(f"Todos los planes de despertar son reales. Para cambiar el plan {numero} "
                        "agregá --es-un-plan-real. No mando nada.")
        if numero == 1:
            raise Freno("El plan 1 de sueño es tu plan real. Para cambiarlo agregá --es-un-plan-real. "
                        "No mando nada.")
        conocido = es_plan_conocido(p, tipo, lst.leer_conocidos().get(lst.DATOS[dp]))
        if conocido:
            raise Freno(f"El plan {numero} coincide con «{conocido}» de conocidos.json: parece un plan real. "
                        "Para cambiarlo agregá --es-un-plan-real. No mando nada.")
    if campo == "brillo" and p["valor"] == 0 and (p["brillo"] or p["temperatura"]):
        raise Freno(f"El plan {numero} parece estar en modo blanco: el byte de brillo de ese modo no está "
                    "confirmado. No mando nada.")
    nuevos = bytes_del_campo(campo, texto)
    inicio_plan = cab + (numero - 1) * tam
    posiciones = [inicio_plan + i for i in CAMPOS_EDITABLES[campo]]
    nuevo = bytearray(actual)
    for pos, valor in zip(posiciones, nuevos):
        nuevo[pos] = valor
    nuevo = bytes(nuevo)
    # Control: fuera de los bytes del campo, todo idéntico
    distintos = [i for i in range(len(actual)) if actual[i] != nuevo[i]]
    if len(nuevo) != len(actual) or any(i not in posiciones for i in distintos):
        raise Freno("Error interno: el valor armado cambia más que el campo pedido. No mando nada.")
    return nuevo, posiciones


def negrita_disponible():
    """Negrita con códigos de consola, solo si la salida es una consola (en Windows hay que activarla)."""
    try:
        if not sys.stdout.isatty():
            return False
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            modo = ctypes.c_uint32()
            if not k.GetConsoleMode(h, ctypes.byref(modo)):
                return False
            k.SetConsoleMode(h, modo.value | 0x0004)
        return True
    except Exception:
        return False


def resaltar(texto, negrita):
    return f"\x1b[1m{texto}\x1b[0m" if negrita else f"*{texto}*"


def hexa_resaltado(b, posiciones, negrita):
    return " ".join(resaltar(f"{x:02X}", negrita) if i in posiciones else f"{x:02X}" for i, x in enumerate(b))


def mostrar_cambio(dp, actual, nuevo, numero, posiciones):
    negrita = negrita_disponible()
    tipo = lst.PLANES[dp]
    cambian = sum(1 for i in posiciones if actual[i] != nuevo[i])
    print(f"Cambio en {lst.DATOS[dp]} (dato {dp}), plan {numero}: cambia(n) {cambian} byte(s) "
          f"(campo en los bytes {', '.join(map(str, posiciones))}); todos los demás quedan idénticos.")
    print(f"  antes:   {hexa_resaltado(actual, posiciones, negrita)}")
    print(f"  después: {hexa_resaltado(nuevo, posiciones, negrita)}")
    cab, tam = lst.FORMA[dp]
    a = lst.describir(lst.planes(actual, cab, tam)[numero - 1], tipo)
    d = lst.describir(lst.planes(nuevo, cab, tam)[numero - 1], tipo)
    for titulo, lineas, otras in (("antes", a, d), ("después", d, a)):
        print(f"  plan {numero} {titulo}:")
        for linea, otra in zip(lineas, otras):
            print("    " + (resaltar(linea, negrita) if linea != otra else linea))


def salida_de(error):
    return {"permisos": SALIDA_PERMISOS, "config": SALIDA_FRENO}.get(getattr(error, "tipo", ""), SALIDA_OTRO)


def pedir(cliente, url, secretos, nombre, **k):
    """Un pedido a la nube. Errores → Freno con el mensaje tapado."""
    import nube_tuya
    try:
        r = cliente.cloudrequest(url, **k)
    except Exception as e:
        raise Freno(f"Nube ({nombre}): sin conexión ({type(e).__name__}).", SALIDA_OTRO)
    if not isinstance(r, dict) or ("Error" in r and "success" not in r):
        raise Freno(f"Nube ({nombre}): sin conexión con la nube.", SALIDA_OTRO)
    if r.get("success") is not True:
        e = nube_tuya._error_de_tuya(r.get("code"), r.get("msg"), secretos)
        raise Freno(f"Nube ({nombre}): {lst.tapar(e, secretos)}", salida_de(e))
    return r.get("result")


def leer_estado(cliente, id_luz, secretos):
    """{número de dato: bytes} de 30, 31 y 32 según el estado de la nube."""
    resultado = pedir(cliente, f"/v1.0/devices/{id_luz}/status", secretos, "estado")
    por_codigo = {s.get("code"): s.get("value") for s in resultado or [] if isinstance(s, dict)}
    valores = {}
    for dp, codigo in lst.DATOS.items():
        if codigo in por_codigo:
            b, _ = lst.a_bytes(por_codigo[codigo])
            if b is not None:
                valores[dp] = b
    return valores


def se_puede_mandar(cliente, id_luz, codigo, secretos):
    resultado = pedir(cliente, f"/v1.1/devices/{id_luz}/specifications", secretos, "especificación")
    funciones = resultado.get("functions") if isinstance(resultado, dict) else None
    codigos = {f.get("code") for f in funciones or [] if isinstance(f, dict)}
    if codigo not in codigos:
        raise Freno(f"{codigo} no figura en «functions» de la especificación: la nube no lo acepta "
                    "como instrucción. No mando nada.")


def mostrar_valor(dp, b, titulo):
    tipo = lst.PLANES[dp]
    cab, tam = lst.FORMA[dp]
    lista = lst.planes(b, cab, tam)
    print(f"{titulo}: {lst.DATOS[dp]} (dato {dp}), {len(b)} bytes")
    print(f"    {lst.hexa(b) or '(vacío)'}")
    if lista is None:
        return False
    print(f"    {len(lista)} plan(es) de {tam} bytes:")
    for k, p in enumerate(lista, 1):
        texto = lst.describir(p, tipo)
        print(f"      plan {k}: {texto[0]}")
        for linea in texto[1:]:
            print(f"              {linea}")
    return True


def diferencias(dp, a, b):
    """Líneas con los bytes que cambian de a a b, con el campo probable."""
    tam = lst.FORMA[dp][1]
    lineas = []
    for i in range(max(len(a), len(b))):
        va = f"{a[i]:02X}" if i < len(a) else "--"
        vb = f"{b[i]:02X}" if i < len(b) else "--"
        if va != vb:
            campo = "cabecera" if i < 2 else f"plan {(i - 2) // tam + 1}, {lst.CAMPOS[(i - 2) % tam]}"
            lineas.append(f"    byte {i:3d}: {va} → {vb}  ({campo})")
    return lineas


def valor_de_captura(nombre, dp):
    ruta = lst.buscar_captura(nombre)
    if ruta is None:
        raise Freno(f"No encontré la captura «{nombre}» en capturas_sueno/.")
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f).get("datos", {})
        texto = datos[dp]
        return bytes.fromhex(texto.replace(" ", "")), os.path.basename(ruta)
    except KeyError:
        raise Freno(f"La captura «{nombre}» no tiene el dato {dp} ({lst.DATOS[dp]}).")
    except (OSError, ValueError, AttributeError, TypeError):
        raise Freno(f"La captura «{nombre}» no se pudo leer.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Escribe los planes de sueño o despertar por la nube (manda a la lámpara).")
    ap.add_argument("luz", nargs="?", default="Velador")
    ap.add_argument("--dato", required=True, choices=sorted(DATOS), help="sueno (sleep_mode) o despertar (wakeup_mode)")
    modo = ap.add_mutually_exclusive_group(required=True)
    modo.add_argument("--reenviar-igual", action="store_true", help="manda de vuelta el valor actual, sin cambios")
    modo.add_argument("--restaurar", metavar="CAPTURA", help="manda el valor guardado en esa captura")
    for campo, ayuda in (("hora", "HH:MM"), ("dias", "lun,mar,... o todos"), ("transicion", "minutos, de 5 en 5"),
                         ("tono", "0 a 360"), ("saturacion", "0 a 100"), ("brillo", "0 a 100 (el «valor»)")):
        modo.add_argument(f"--{campo}", metavar="VALOR", help=f"cambia solo ese campo del plan indicado ({ayuda})")
    ap.add_argument("--plan", type=int, help="número de plan a cambiar (con uno de los campos)")
    ap.add_argument("--es-un-plan-real", action="store_true",
                    help="permite cambiar el plan 1 de sueño, un despertar o un plan de conocidos.json")
    args = ap.parse_args(argv)
    args.campo = next((c for c in CAMPOS_EDITABLES if getattr(args, c) is not None), None)
    if args.campo and args.plan is None:
        ap.error(f"--{args.campo} necesita --plan N")
    if args.plan is not None and not args.campo:
        ap.error("--plan va con uno de los campos (--hora, --dias, --transicion, --tono, --saturacion, --brillo)")

    dp, codigo = DATOS[args.dato]
    luz = lst.buscar_luz(args.luz)
    if luz is None:
        return SALIDA_FRENO
    id_luz = luz.datos[0]
    try:
        return enviar(args, luz, id_luz, dp, codigo)
    except Freno as e:
        print(lst.tapar(e, tuple(luz.datos)))
        return e.salida


def enviar(args, luz, id_luz, dp, codigo):
    import nube_tuya
    from horarios_tuya import ErrorNube
    modo = ("reenviar igual" if args.reenviar_igual else "restaurar" if args.restaurar else
            f"cambiar {NOMBRES_CAMPO[args.campo]} del plan {args.plan}")
    print(f"Luz: {luz.nombre} · dato: {codigo} ({dp}) · modo: {modo}")

    # El valor pedido se revisa antes de conectarse
    if args.campo:
        bytes_del_campo(args.campo, getattr(args, args.campo))
        if args.campo == "tono":
            print("Ojo: la codificación del tono (centenas y resto) todavía no está confirmada.")

    # Si es restaurar, la captura se revisa antes de conectarse
    if args.restaurar:
        nuevo, archivo = valor_de_captura(args.restaurar, dp)
        if lst.planes(nuevo, *lst.FORMA[dp]) is None:
            raise Freno(f"El valor de la captura no encaja con el formato confirmado. No mando nada.")

    try:
        claves = nube_tuya.leer_claves()
        secretos = (claves[1], claves[2]) + tuple(luz.datos)
        cliente = nube_tuya._cliente(claves)
    except ErrorNube as e:
        raise Freno(f"Nube: {e}", salida_de(e))
    except Exception as e:
        raise Freno(f"Nube: sin conexión ({type(e).__name__}).", SALIDA_OTRO)

    # 1. Especificación (functions) y estado actual
    se_puede_mandar(cliente, id_luz, codigo, secretos)
    actuales = leer_estado(cliente, id_luz, secretos)
    if dp not in actuales:
        raise Freno(f"La nube no informó {codigo}: no tengo el valor actual. No mando nada.")
    actual = actuales[dp]
    if args.reenviar_igual:
        nuevo, archivo = actual, None
        if lst.planes(actual, *lst.FORMA[dp]) is None:
            raise Freno("El valor actual no encaja con el formato confirmado. No mando nada.")
    elif args.campo:
        nuevo, posiciones = cambiar_campo(actual, dp, args.plan, args.campo, getattr(args, args.campo),
                                          args.es_un_plan_real)
        archivo = None
        if nuevo == actual:
            print(f"Ya está así: el plan {args.plan} ya tiene ese valor. No mando nada.")
            return SALIDA_OK
    elif nuevo == actual:
        mostrar_valor(dp, actual, "Valor actual")
        print(f"Ya está así: el valor actual es igual al de la captura «{archivo}». No mando nada.")
        return SALIDA_OK

    # 2. Captura «antes» y recordatorio
    nombre_antes = f"antes de enviar: {args.dato}"
    ruta_antes = lst.guardar(nombre_antes, actuales, "nube")
    archivo_antes = os.path.basename(ruta_antes)
    print(f"Antes de seguir: copiá capturas_sueno/{archivo_antes} FUERA del repo (por ejemplo a Documentos).")

    # 3. Qué se va a mandar
    print()
    if args.restaurar:
        mostrar_valor(dp, actual, "Valor actual")
        print(f"Cambios para volver a la captura «{archivo}»:")
        for linea in diferencias(dp, actual, nuevo):
            print(linea)
    if args.campo:
        mostrar_cambio(dp, actual, nuevo, args.plan, posiciones)
    mostrar_valor(dp, nuevo, "Voy a mandar")
    if args.reenviar_igual:
        print("    (es exactamente el valor que tiene hoy, sin cambios)")
    print()
    if input(f"Escribí {PALABRA} para mandarlo: ").strip() != PALABRA:
        print("No mandé nada.")
        return SALIDA_OK

    # 4. Envío, una sola vez
    comando = {"commands": [{"code": codigo, "value": base64.b64encode(nuevo).decode()}]}
    volver = f'python escribir_sueno_tuya.py {luz.nombre} --dato {args.dato} --restaurar "{archivo_antes}"'
    incierto = False
    try:
        pedir(cliente, f"/v1.0/iot-03/devices/{id_luz}/commands", secretos, "envío", action="POST", post=comando)
        print("La nube aceptó el comando.")
    except Freno as e:
        if e.salida != SALIDA_OTRO or "sin conexión" not in str(e):
            print(lst.tapar(e, secretos))
            print("No reintento ni pruebo otro camino.")
            return e.salida
        print(lst.tapar(e, secretos))
        print("No sé si el comando llegó. No reintento; releo para ver qué quedó.")
        incierto = True

    # 5. Relectura y comparación
    leido = None
    for k in range(RELECTURAS):
        time.sleep(ESPERA)
        try:
            leido = leer_estado(cliente, id_luz, secretos).get(dp)
        except Freno as e:
            print(f"Relectura {k + 1}: {lst.tapar(e, secretos)}")
            continue
        if leido == nuevo:
            break
    print()
    if leido is None:
        print("No pude releer el valor: no sé cómo quedó.")
        print(f"Para volver a como estaba: {volver}")
        return SALIDA_OTRO
    distintos = sum(1 for i in range(max(len(nuevo), len(leido)))
                    if i >= len(nuevo) or i >= len(leido) or nuevo[i] != leido[i])
    print(f"Bytes que difieren de lo esperado: {distintos}")
    if leido == nuevo:
        print("Relectura: coincide con lo que mandé.")
        if args.reenviar_igual:
            print("Ojo: como mandé el mismo valor que había, la relectura no prueba que la lámpara lo haya aplicado.")
        print("Revisá en SmartLife que los planes se vean como esperabas.")
        print(f"Si algo no está bien, para volver a como estaba: {volver}")
        return SALIDA_OTRO if incierto else SALIDA_OK
    print("Relectura: NO coincide con lo que mandé. Bytes que difieren (mandado → leído):")
    for linea in diferencias(dp, nuevo, leido):
        print(linea)
    mostrar_valor(dp, leido, "Valor leído")
    print(f"Para volver a como estaba: {volver}")
    return SALIDA_OTRO


if __name__ == "__main__":
    sys.exit(main())
