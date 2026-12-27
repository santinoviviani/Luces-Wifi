"""Prueba en la Cama (Magic Home) de un ATARDECER y un AMANECER: ESCRIBE horarios de prueba.

Resultado en la Cama real (pruebas A y B de escribir_fade_magic.py): este controlador RGB no ejecuta
amanecer ni atardecer (no prendió estando apagada ni cambió estando prendida en rojo). La Cama queda
sin fade; este código queda guardado, sin conectar a la app ni a la pantalla.

Uso:
  python tools/escribir_fade_magic.py              las 4 pruebas (A, B, C y D), una por vez
  python tools/escribir_fade_magic.py --prueba B   solo esa (también --prueba BD o --pruebas AC)
  python tools/escribir_fade_magic.py --limpiar    borra el horario de prueba si quedó (por ejemplo, si se cortó)

Para qué: saber qué hace el controlador con un atardecer y un amanecer antes de usarlos en la
programación por grupos. Sobre todo: ¿un atardecer prende la luz si estaba apagada?

Pruebas (cada una, un horario de una sola vez, dentro de unos 3 minutos, que dura 2 minutos):
  A  atardecer 100 → 0 %, con la Cama APAGADA
  B  atardecer 100 → 0 %, con la Cama PRENDIDA en rojo al 50 %
  C  amanecer 1 → 100 %, con la Cama APAGADA
  D  amanecer 1 → 100 %, con la Cama PRENDIDA en rojo al 50 %
Cómo dejar la Cama antes de cada prueba lo hacés vos, desde la app.

Resguardos:
  - Antes de escribir nada lee los 6 lugares: tiene que haber exactamente un lugar libre y tiene que
    ser el último (flux_led quita los vacíos y corre los demás: con el libre en el medio, al limpiar
    se correrían). Si no, se niega y explica cómo liberar uno. Nunca pisa un horario.
  - El reloj de la Cama tiene que estar a menos de 1 minuto de la compu.
  - Captura «antes» en capturas_fade_magic/ (en el .gitignore): los 6 lugares, y después lo que se
    escribió, lo que se leyó y tus respuestas.
  - Simula cada envío con la función de flux_led (construct_set_timers): los otros 5 tienen que
    quedar idénticos byte a byte y en su lugar.
  - Escribe solo si escribís ENVIAR. Después de cada escritura y de cada limpieza relee y compara
    byte a byte los otros 5 con la captura «antes»: si alguno difiere, corta y muestra cuál.
  - Entre una prueba y la siguiente limpia el horario de prueba (con ENVIAR) y confirma que el
    lugar quedó libre y los otros 5 idénticos.
  - Lee el estado de la Cama (prendida, color, brillo, modo) en cuatro momentos: solo lectura.
  - Nunca muestra la IP. Si se corta (Ctrl+C o un error), dice cómo limpiar; y al arrancar de nuevo,
    si quedó un horario de prueba, ofrece limpiarlo antes de seguir.
Escribe en la luz: lo corrés vos.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import argparse
import datetime
import glob
import json
import os
import sys
import time

import horarios

CARPETA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "capturas_fade_magic")
ESPERA_MIN = 3     # el horario se programa para dentro de unos 3 minutos (en el reloj de la luz)
DURA = 2           # minutos que dura cada fade
SIN_DATO = "sin dato"

PRUEBAS = {
    "A": {"accion": "atardecer", "inicio": 100, "fin": 0, "luz": "apagada",
          "preparar": "Apagá la Cama desde la app.",
          "mirar": "¿Se prende? ¿Con qué brillo y color? ¿Baja de a poco? ¿Cómo termina?",
          "preguntas": [("prendio", "¿Se prendió al empezar? (s/n)"),
                        ("brillo_inicio", "¿Con qué brillo arrancó? (por ejemplo: fuerte, medio, tenue)"),
                        ("color", "¿De qué color se vio?"),
                        ("gradual", "¿Bajó de a poco durante los 2 minutos? (s/n)"),
                        ("final", "¿Cómo terminó? (apagada del todo, con un resto de luz, otra cosa)")]},
    "B": {"accion": "atardecer", "inicio": 100, "fin": 0, "luz": "prendida en rojo al 50 %",
          "preparar": "Prendé la Cama en rojo al 50 % desde la app.",
          "mirar": "¿Salta de golpe al empezar? ¿Sigue roja? ¿Baja de a poco? ¿Cómo termina?",
          "preguntas": [("salto", "¿Saltó de golpe al empezar? (s/n; si sí, ¿a qué brillo?)"),
                        ("color", "¿Mantuvo el rojo? (s/n; si no, ¿qué color?)"),
                        ("gradual", "¿Bajó de a poco durante los 2 minutos? (s/n)"),
                        ("final", "¿Cómo terminó? (apagada del todo, con un resto de luz, otra cosa)")]},
    "C": {"accion": "amanecer", "inicio": 1, "fin": 100, "luz": "apagada",
          "preparar": "Apagá la Cama desde la app.",
          "mirar": "¿Se prende tenue? ¿De qué color? ¿Sube de a poco? ¿Cómo termina?",
          "preguntas": [("prendio", "¿Se prendió al empezar? (s/n)"),
                        ("brillo_inicio", "¿Arrancó tenue? (s/n; si no, ¿cómo?)"),
                        ("color", "¿De qué color se vio?"),
                        ("gradual", "¿Subió de a poco durante los 2 minutos? (s/n)"),
                        ("final", "¿Cómo terminó? (prendida al máximo, otra cosa)")]},
    "D": {"accion": "amanecer", "inicio": 1, "fin": 100, "luz": "prendida en rojo al 50 %",
          "preparar": "Prendé la Cama en rojo al 50 % desde la app.",
          "mirar": "¿Se apaga o baja de golpe al empezar? ¿Sigue roja? ¿Sube de a poco? ¿Cómo termina?",
          "preguntas": [("salto", "¿Saltó de golpe al empezar (se apagó o bajó)? (s/n)"),
                        ("color", "¿Mantuvo el rojo? (s/n; si no, ¿qué color?)"),
                        ("gradual", "¿Subió de a poco durante los 2 minutos? (s/n)"),
                        ("final", "¿Cómo terminó? (prendida al máximo, otra cosa)")]},
}


class Corte(Exception):
    """Algo no está como se esperaba: el script se detiene sin seguir escribiendo."""


# ---------- lo que habla con la luz (se reemplaza en las pruebas sin red) ----------

def buscar_cama():
    import luces_lib
    cama = next((l for l in luces_lib.LUCES if isinstance(l, luces_lib.LuzMagic)), None)
    if cama is None:
        raise Corte("No hay ninguna Magic Home en la lista de luces.")
    return cama


def leer(cama):
    """Los 6 lugares (bytes), el reloj y el protocolo. Solo lee."""
    try:
        leido = cama.leer_horarios()
    except Exception as e:
        raise Corte(f"No se pudo leer la Cama ({type(e).__name__}).")
    return [bytes(c) for c in leido["crudos"]], leido.get("reloj"), leido["protocolo"]


def leer_estado(cama):
    """Prendida, color, brillo y modo. Solo lee (flux_led lee el estado al conectarse)."""
    luz = None
    try:
        from flux_led import WifiLedBulb
        luz = WifiLedBulb(cama.ip, timeout=5)
        rgb = luz.getRgb()
        return {"prendida": bool(luz.is_on), "modo": str(luz.mode), "rgb": list(rgb) if rgb else None,
                "brillo": round(luz.brightness * 100 / 255) if luz.brightness is not None else None}
    except Exception as e:
        return {"error": type(e).__name__}
    finally:
        if luz is not None:
            try:
                luz.close()
            except Exception:
                pass


def mandar(cama, objetivo):
    from flux_led.timer import LedTimer
    cama.mandar_horarios([LedTimer(bytes(o)) for o in objetivo])  # objetos nuevos: misma receta que se simuló


def ahora():
    return datetime.datetime.now()


def dormir(segundos):
    time.sleep(max(0, segundos))


def preguntar(texto):
    return input(texto)


# ---------- ayudas ----------

def hexa(b):
    return " ".join(f"{x:02X}" for x in b)


def resumen(crudo, lugar):
    h = horarios.interpretar(crudo, lugar)
    if h["estado"] == "vacio":
        return "vacío"
    return (f"{h.get('hora') or '—'} · {h.get('texto_dias') or h.get('fecha') or '—'} · "
            f"{h.get('accion') or h.get('motivo') or h['estado']}")


def lugar_libre(crudos):
    """El lugar libre (1 a 6). Corta si no hay exactamente uno o si no es el último."""
    libres = [k + 1 for k, c in enumerate(crudos) if horarios.es_vacio_limpio(c)]
    if not libres:
        raise Corte("No hay ningún lugar libre: la prueba necesita exactamente uno y nunca pisa un horario. "
                    "Para liberar uno: en la app, en la Cama, apagá con el interruptor un horario que puedas "
                    "perder un rato (por ejemplo, el de las 11:00) y elegí «No» (hasta que lo reactive). Queda "
                    "guardado en la app y en un respaldo; al terminar la prueba lo reactivás con el mismo interruptor.")
    if len(libres) > 1:
        raise Corte(f"Hay {len(libres)} lugares libres ({', '.join(map(str, libres))}): la prueba necesita "
                    "exactamente uno, para no tocar más que ese.")
    if libres[0] != len(crudos):
        raise Corte(f"El lugar libre es el {libres[0]}, no el último: al limpiar, flux_led correría los de "
                    "abajo un lugar. Para que quede último: reactivá desde la app el que apagaste y volvé a "
                    "apagarlo con «No» (la app lo deja libre al final).")
    return libres[0]


def controlar_reloj(reloj, leido_en):
    if reloj is None:
        raise Corte("La Cama no informó su hora: no se puede programar la prueba.")
    diferencia = (reloj - leido_en).total_seconds()
    if abs(diferencia) >= 60:
        raise Corte(f"El reloj de la Cama está {abs(round(diferencia))} s "
                    f"{'adelantado' if diferencia > 0 else 'atrasado'}: tiene que estar a menos de 1 minuto. "
                    "Ponelo en hora desde la app («Poner en hora») y volvé a correr el script.")
    return diferencia


def armar_prueba(p, cuando, largo):
    """El horario de prueba: una sola vez, en la fecha y hora `cuando` (del reloj de la luz)."""
    from flux_led.timer import LedTimer
    t = LedTimer(length=largo)
    t.setActive(True)
    t.setTime(cuando.hour, cuando.minute)
    # setDate deja la máscara de días en 0 (una sola vez). Ojo: setRepeatMask borra la fecha
    t.setDate(cuando.year, cuando.month, cuando.day)
    armar = t.setModeSunrise if p["accion"] == "amanecer" else t.setModeSunset
    armar(p["inicio"], p["fin"], DURA)
    t.warmth_level = 0  # sin el brillo copiado en el blanco cálido (ver horarios.armar_timer)
    b = bytes(t.toBytes())
    h = horarios.interpretar(b, 0)
    if h.get("fecha") != cuando.strftime("%d/%m/%Y") or h.get("hora") != cuando.strftime("%H:%M"):
        raise Corte(f"El horario de prueba no salió con la fecha y hora pedidas ({hexa(b)}). No se escribió nada.")
    return b


def sin_prueba(antes, libre, largo):
    objetivo = list(antes)
    objetivo[libre - 1] = horarios._vacio(largo)
    return objetivo


def simular(objetivo, protocolo):
    """Lo que mandaría sendTimers: tiene que quedar exactamente `objetivo`, sin bloqueos ni borrados."""
    envio = horarios._simular_envio(objetivo, horarios.lista_de_respaldo(objetivo), protocolo)
    if envio is None:
        raise Corte("flux_led armó un mensaje que no se pudo revisar. No se escribió nada.")
    problemas = envio["bloqueos_filas"] + envio["bloqueos_borrados"]
    if problemas or envio["borrados"]:
        raise Corte("La simulación encontró un problema. No se escribió nada:\n" + "\n".join(
            f"  Lugar {b['lugar']}: {b['motivo']}" for b in problemas + envio["borrados"]))
    if [bytes(e) for e in envio["esperados"]] != [bytes(o) for o in objetivo]:
        raise Corte("En la simulación, flux_led cambiaría o correría algún lugar. No se escribió nada.")


def comparar_otros(crudos, antes, libre, quien):
    """Los otros 5, idénticos byte a byte y en su lugar, comparados con la captura «antes»."""
    distintos = [k + 1 for k in range(len(antes)) if k + 1 != libre and crudos[k] != antes[k]]
    if distintos:
        detalle = "\n".join(f"  Lugar {k}: antes {hexa(antes[k - 1])}\n           ahora {hexa(crudos[k - 1])}"
                            for k in distintos)
        raise Corte(f"{quien}: {'el lugar' if len(distintos) == 1 else 'los lugares'} "
                    f"{', '.join(map(str, distintos))} no {'quedó' if len(distintos) == 1 else 'quedaron'} "
                    f"como en la captura «antes»:\n{detalle}")


def confirmar_enviar(texto):
    print(texto)
    r = preguntar("Escribí ENVIAR para mandarlo (cualquier otra cosa lo cancela): ").strip()
    if r != "ENVIAR":
        raise Corte("Cancelado: no se escribió nada en este paso.")


# ---------- captura ----------

def nueva_captura(crudos, reloj, libre, largo):
    os.makedirs(CARPETA, exist_ok=True)
    nombre = os.path.join(CARPETA, f"{ahora():%Y-%m-%d_%H-%M-%S}_fade.json")
    datos = {"version": 1, "fecha_pc": ahora().isoformat(timespec="seconds"),
             "reloj_luz": reloj.isoformat(timespec="seconds") if reloj else None, "largo": largo,
             "lugar_libre": libre, "antes": [hexa(c) for c in crudos], "escritos": [], "pruebas": []}
    guardar(nombre, datos)
    return nombre, datos


def guardar(nombre, datos):
    temporal = nombre + ".tmp"
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    os.replace(temporal, nombre)


def escritos_de_capturas():
    """Los bytes de todos los horarios de prueba que escribió este script (de sus capturas)."""
    escritos = set()
    for ruta in glob.glob(os.path.join(CARPETA, "*_fade.json")):
        try:
            with open(ruta, encoding="utf-8") as f:
                for e in json.load(f).get("escritos", []):
                    escritos.add(bytes.fromhex(e.replace(" ", "")))
        except (OSError, ValueError):
            continue
    return escritos


# ---------- pasos ----------

def escribir_y_verificar(cama, objetivo, antes, libre, protocolo, quien):
    """Simula, pide ENVIAR, manda, relee y compara. Devuelve lo que quedó en la luz."""
    simular(objetivo, protocolo)
    print("  Simulado con flux_led: los otros 5 quedan idénticos y en su lugar.")
    try:
        mandar(cama, objetivo)
    except Exception as e:
        print(f"  Al mandar hubo un error ({type(e).__name__}); igual se relee para ver si llegó.")
    def quedo(c):
        # Un lugar vacío vale con cualquier vacío limpio (el controlador puede devolverlo con otros ceros)
        if horarios.es_vacio_limpio(objetivo[libre - 1]):
            return horarios.es_vacio_limpio(c[libre - 1])
        return c[libre - 1] == bytes(objetivo[libre - 1])
    for intento in range(3):
        if intento:
            dormir(2)
        crudos, _, _ = leer(cama)
        if quedo(crudos) and all(crudos[k] == antes[k] for k in range(len(antes)) if k != libre - 1):
            break
    comparar_otros(crudos, antes, libre, quien)
    if not quedo(crudos):
        raise Corte(f"{quien}: el lugar {libre} quedó {hexa(crudos[libre - 1])} "
                    f"y se esperaba {hexa(objetivo[libre - 1])}.")
    print(f"  Releído: el lugar {libre} quedó como se esperaba y los otros 5, idénticos a la captura «antes».")
    return crudos


def limpiar_lugar(cama, antes, libre, protocolo, largo, quien="Limpieza"):
    crudos, _, _ = leer(cama)
    comparar_otros(crudos, antes, libre, quien)
    if horarios.es_vacio_limpio(crudos[libre - 1]):
        print(f"  El lugar {libre} ya está libre: no hace falta limpiar.")
        return
    print(f"  El lugar {libre} tiene ahora: {resumen(crudos[libre - 1], libre)}")
    print(f"    {hexa(crudos[libre - 1])}")
    objetivo = sin_prueba(antes, libre, largo)
    confirmar_enviar(f"\nVoy a ESCRIBIR los 6 lugares con el lugar {libre} vacío (borra el horario de prueba); "
                     "los otros 5, idénticos a la captura «antes».")
    crudos = escribir_y_verificar(cama, objetivo, antes, libre, protocolo, quien)
    if not horarios.es_vacio_limpio(crudos[libre - 1]):
        raise Corte(f"{quien}: el lugar {libre} no quedó libre.")
    print(f"  Lugar {libre} libre otra vez.")


def esperar_hasta(cuando_pc, texto):
    while True:
        falta = (cuando_pc - ahora()).total_seconds()
        if falta <= 0:
            return
        print(f"\r  {texto}: faltan {int(falta) // 60}:{int(falta) % 60:02d}   ", end="", flush=True)
        dormir(min(5, falta))


def texto_estado(e):
    if "error" in e:
        return f"no se pudo leer ({e['error']})"
    rgb = f"rgb {e['rgb'][0]},{e['rgb'][1]},{e['rgb'][2]}" if e.get("rgb") else "sin color"
    return (f"{'prendida' if e['prendida'] else 'apagada'} · modo {e['modo']} · {rgb} · "
            f"brillo {e['brillo'] if e.get('brillo') is not None else '?'} %")


def hacer_prueba(cama, letra, antes, libre, protocolo, largo, nombre, datos):
    p = PRUEBAS[letra]
    print(f"\n========== Prueba {letra}: {p['accion']} {p['inicio']} → {p['fin']} % "
          f"en {DURA} min, con la Cama {p['luz']} ==========")
    print(f"1. {p['preparar']}")
    r = preguntar("   Cuando esté lista, Enter para seguir (o «saltear» para pasar a la siguiente): ").strip().lower()
    if r.startswith("salt"):
        datos["pruebas"].append({"prueba": letra, "salteada": True})
        guardar(nombre, datos)
        print("   Prueba salteada.")
        return
    # Releer: el lugar sigue libre, los otros 5 iguales y el reloj en hora
    crudos, reloj, _ = leer(cama)
    leido_en = ahora()
    comparar_otros(crudos, antes, libre, "Antes de escribir")
    if not horarios.es_vacio_limpio(crudos[libre - 1]):
        raise Corte(f"El lugar {libre} ya no está libre. No se escribió nada: corré --limpiar.")
    diferencia = controlar_reloj(reloj, leido_en)
    # Hora del disparo en el reloj de la luz: dentro de unos 3 minutos, en minuto justo
    cuando = (reloj + datetime.timedelta(minutes=ESPERA_MIN)).replace(second=0, microsecond=0)
    if (cuando - reloj).total_seconds() < 150:
        cuando += datetime.timedelta(minutes=1)
    cuando_pc = cuando - datetime.timedelta(seconds=diferencia)  # la misma hora, en el reloj de la compu
    prueba = armar_prueba(p, cuando, largo)
    objetivo = list(antes)
    objetivo[libre - 1] = prueba
    texto = (f"\n2. Voy a ESCRIBIR en el lugar {libre}: {resumen(prueba, libre)}\n"
             f"     {hexa(prueba)}\n"
             f"   Una sola vez, hoy a las {cuando:%H:%M} (reloj de la luz). Los otros 5 no cambian.")
    registro = {"prueba": letra, "accion": p["accion"], "inicio": p["inicio"], "fin": p["fin"],
                "minutos": DURA, "luz_antes": p["luz"], "hora_luz": cuando.isoformat(timespec="minutes"),
                "escrito": hexa(prueba), "estados": {}, "respuestas": {}}
    confirmar_enviar(texto)
    datos["pruebas"].append(registro)
    datos["escritos"].append(hexa(prueba))  # antes de mandar: si se corta, --limpiar lo reconoce
    guardar(nombre, datos)
    escribir_y_verificar(cama, objetivo, antes, libre, protocolo, "Después de escribir")

    print(f"\n3. Mirá la luz. {p['mirar']}")
    momentos = [("antes", -30), ("al_empezar", 15), ("a_la_mitad", 60), ("al_terminar", DURA * 60 + 60)]
    for clave, segundos in momentos:
        esperar_hasta(cuando_pc + datetime.timedelta(seconds=segundos),
                      "Empieza" if segundos < 0 else "Próxima lectura")
        e = leer_estado(cama)
        registro["estados"][clave] = e
        guardar(nombre, datos)
        print(f"\r  Estado {clave.replace('_', ' ')}: {texto_estado(e)}            ")
    # Cómo quedó el horario de prueba después de dispararse (¿sigue activo, se desactivó?)
    crudos, _, _ = leer(cama)
    registro["lugar_despues"] = hexa(crudos[libre - 1])
    print(f"  El horario de prueba, después de dispararse: {resumen(crudos[libre - 1], libre)}")

    print("\n4. Preguntas (Enter para saltear: queda «sin dato»):")
    for clave, texto_p in p["preguntas"]:
        r = preguntar(f"   {texto_p} ").strip()
        registro["respuestas"][clave] = r or SIN_DATO
        guardar(nombre, datos)

    print("\n5. Limpieza del horario de prueba:")
    limpiar_lugar(cama, antes, libre, protocolo, largo, "Después de limpiar")
    registro["limpio"] = True
    guardar(nombre, datos)


MOMENTOS = [("antes", "antes (30 s antes de empezar)"), ("al_empezar", "al empezar (a los 15 s)"),
            ("a_la_mitad", "a la mitad (al minuto)"), ("al_terminar", "después de terminar (1 min después)")]


def clave_estado(e):
    """Lo que se compara entre lecturas para ver si la luz cambió."""
    return (e.get("prendida"), e.get("modo"), tuple(e.get("rgb") or ()), e.get("brillo"))


def lineas_lecturas(r):
    """Las lecturas de una prueba: cuántas llegaron, qué mostró cada una y cuándo cambió."""
    estados = r.get("estados", {})
    validas = [(k, estados[k]) for k, _ in MOMENTOS if k in estados and "error" not in estados[k]]
    lineas = [f"  Lecturas: llegaron {len(validas)} de {len(MOMENTOS)}"
              + (" (la prueba se cortó antes del final)" if len(estados) < len(MOMENTOS) else "")]
    anterior = None
    for k, texto in MOMENTOS:
        if k not in estados:
            lineas.append(f"    {texto:38} no llegó")
            continue
        e = estados[k]
        marca = ""
        if "error" not in e:
            if anterior is not None and clave_estado(e) != anterior:
                marca = "   ← cambió"
            anterior = clave_estado(e)
        lineas.append(f"    {texto:38} {texto_estado(e)}{marca}")
    if len(validas) >= 2 and len({clave_estado(e) for _, e in validas}) == 1:
        if PRUEBAS[r["prueba"]]["luz"] == "apagada":
            otra = "B" if r["accion"] == "atardecer" else "D"
            lineas.append("  La luz no cambió en ninguna lectura: no se puede saber si el controlador ejecutó el "
                          f"horario. Eso lo distingue la prueba {otra}, con la luz prendida.")
        else:
            lineas.append("  La luz no cambió en ninguna lectura: parece que el controlador no ejecutó el horario.")
    elif len(validas) < 2:
        lineas.append("  Llegaron menos de 2 lecturas: no alcanza para ver si la luz cambió.")
    return lineas


def resumen_final(datos):
    print("\n========== Resumen ==========")
    for r in datos["pruebas"]:
        if r.get("salteada"):
            print(f"Prueba {r['prueba']}: salteada.")
            continue
        print(f"Prueba {r['prueba']} ({r['accion']} {r['inicio']} → {r['fin']} % en {r['minutos']} min, "
              f"con la Cama {r['luz_antes']}, a las {r['hora_luz'][11:16]} del reloj de la luz):")
        print(*lineas_lecturas(r), sep="\n")
        respuestas = r.get("respuestas", {})
        if respuestas:
            print("  Tus respuestas:")
            for clave, valor in respuestas.items():
                print(f"    {clave.replace('_', ' '):14} {valor}")
        if "lugar_despues" in r:
            b = bytes.fromhex(r["lugar_despues"].replace(" ", ""))
            print(f"  Después de dispararse, el horario "
                  f"{'siguió activo' if b and b[0] == horarios.ACTIVO else 'quedó desactivado o vacío'}.")
        if not r.get("limpio"):
            print("  (no se llegó a limpiar)")
    print("\nCopiá este resumen y pasámelo. La captura completa quedó en capturas_fade_magic/.")


def limpiar(cama):
    """--limpiar: borra solo los horarios que escribió este script (según sus capturas)."""
    crudos, _, protocolo = leer(cama)
    largo = protocolo.timer_len
    escritos = escritos_de_capturas()
    de_prueba = [k + 1 for k, c in enumerate(crudos) if c in escritos]
    for k, c in enumerate(crudos, 1):
        print(f"  Lugar {k}: {resumen(c, k)}{'   ← de prueba' if k in de_prueba else ''}")
    if not de_prueba:
        print("\nNo hay ningún horario de prueba en la Cama: no hace falta limpiar.")
        return
    objetivo = list(crudos)
    for k in de_prueba:
        objetivo[k - 1] = horarios._vacio(largo)
    # Si el de prueba no está al final, flux_led correría los de abajo: se dice antes
    corre = any(not horarios.es_vacio_limpio(objetivo[j]) for k in de_prueba for j in range(k, len(objetivo)))
    envio = horarios._simular_envio(objetivo, horarios.lista_de_respaldo(objetivo), protocolo)
    if envio is None or envio["bloqueos_filas"] or envio["bloqueos_borrados"] or envio["borrados"]:
        raise Corte("La simulación de la limpieza encontró un problema. No se escribió nada.")
    if corre:
        print("\nOjo: el horario de prueba no está en el último lugar, así que flux_led va a correr un lugar "
              "hacia arriba los que están debajo (quedan idénticos, en otro lugar).")
    confirmar_enviar(f"\nVoy a ESCRIBIR los 6 lugares sin {'el horario' if len(de_prueba) == 1 else 'los horarios'} "
                     f"de prueba (lugar {', '.join(map(str, de_prueba))}); los demás no cambian.")
    try:
        mandar(cama, objetivo)
    except Exception as e:
        print(f"  Al mandar hubo un error ({type(e).__name__}); igual se relee.")
    for intento in range(3):
        if intento:
            dormir(2)
        despues, _, _ = leer(cama)
        if despues == [bytes(e) for e in envio["esperados"]]:
            break
    quedan = [c for c in despues if not horarios.es_vacio_limpio(c)]
    esperados = [c for c in crudos if c not in escritos and not horarios.es_vacio_limpio(c)]
    if quedan != esperados:
        raise Corte("Después de limpiar, los horarios no quedaron como se esperaba:\n" +
                    "\n".join(f"  Lugar {k}: {hexa(c)}" for k, c in enumerate(despues, 1)))
    print("Listo: se borró el horario de prueba y los demás quedaron idénticos byte a byte.")


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--limpiar", action="store_true", help="borra el horario de prueba si quedó")
    a.add_argument("--prueba", "--pruebas", dest="pruebas", default="ABCD",
                   help="cuáles hacer: una (B) o varias (AC); por defecto ABCD")
    args = a.parse_args(argv)
    letras = list(dict.fromkeys(args.pruebas.upper()))
    if not letras or any(x not in PRUEBAS for x in letras):
        print(f"--prueba acepta las letras {''.join(PRUEBAS)} (por ejemplo: --prueba B).")
        return 1
    datos = None
    try:
        cama = buscar_cama()
        if args.limpiar:
            limpiar(cama)
            return 0
        print("Leyendo los horarios de la Cama (solo lectura)…")
        crudos, reloj, protocolo = leer(cama)
        leido_en = ahora()
        # Si una vez anterior se cortó, puede haber quedado el horario de prueba: se ofrece limpiarlo
        escritos = escritos_de_capturas()
        quedaron = [k for k, c in enumerate(crudos, 1) if c in escritos]
        if quedaron:
            print(f"\nQuedó un horario de prueba de una vez anterior en el lugar {', '.join(map(str, quedaron))}: "
                  f"{resumen(crudos[quedaron[0] - 1], quedaron[0])}")
            if preguntar("¿Lo limpio ahora, antes de seguir? (s/n): ").strip().lower() != "s":
                print("No se escribió nada. Para limpiarlo después: python tools/escribir_fade_magic.py --limpiar")
                return 1
            limpiar(cama)
            crudos, reloj, protocolo = leer(cama)
            leido_en = ahora()
        largo = protocolo.timer_len
        for k, c in enumerate(crudos, 1):
            print(f"  Lugar {k}: {resumen(c, k)}")
        libre = lugar_libre(crudos)
        diferencia = controlar_reloj(reloj, leido_en)
        print(f"  Lugar libre: el {libre}. Reloj de la Cama a {abs(round(diferencia))} s de la compu.")
        # Antes de empezar: la escritura y la limpieza no mueven ni pierden nada
        ejemplo = armar_prueba(PRUEBAS["A"], reloj + datetime.timedelta(minutes=ESPERA_MIN), largo)
        simular(crudos[:libre - 1] + [ejemplo] + crudos[libre:], protocolo)
        simular(sin_prueba(crudos, libre, largo), protocolo)
        nombre, datos = nueva_captura(crudos, reloj, libre, largo)
        print(f"  Captura «antes» guardada en capturas_fade_magic/{os.path.basename(nombre)}")
        lista = ", ".join(f"{x} ({PRUEBAS[x]['accion']}, Cama {PRUEBAS[x]['luz']})" for x in letras)
        print(f"\nPruebas: {lista}.")
        print("Cada una escribe un horario de una sola vez en el lugar libre, lo mirás, contestás unas "
              "preguntas y se limpia. Cada escritura pide ENVIAR.")
        if preguntar("¿Arranco? (s/n): ").strip().lower() != "s":
            print("No se hizo nada.")
            return 0
        for letra in letras:
            hacer_prueba(cama, letra, crudos, libre, protocolo, largo, nombre, datos)
        resumen_final(datos)
        print("\nAl terminar, reactivá desde la app el horario que apagaste para liberar el lugar.")
        return 0
    except Corte as e:
        print(f"\n\n{e}")
    except KeyboardInterrupt:
        print("\n\nCortado.")
    if datos is not None and datos["pruebas"] and not datos["pruebas"][-1].get("limpio") \
            and not datos["pruebas"][-1].get("salteada"):
        print("Puede haber quedado el horario de prueba en la Cama. Para borrarlo:\n"
              "  python tools/escribir_fade_magic.py --limpiar\n"
              "(Si no se puede, en la app: abrí el horario de prueba en la Cama y tocá Borrar.)")
    if datos is not None and datos["pruebas"]:
        resumen_final(datos)
    return 1


if __name__ == "__main__":
    sys.exit(main())
