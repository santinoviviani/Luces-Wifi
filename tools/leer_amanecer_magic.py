"""Lee (solo lee) los 6 horarios de la Magic Home y muestra en detalle los de amanecer y atardecer.

Resultado en la Cama real (pruebas A y B de escribir_fade_magic.py): este controlador RGB no ejecuta
amanecer ni atardecer (no prendió estando apagada ni cambió estando prendida en rojo). La Cama queda
sin fade; este código queda guardado, sin conectar a la app ni a la pantalla.

Uso:
  python tools/leer_amanecer_magic.py            se conecta a la Cama y lee (no escribe nada)
  python tools/leer_amanecer_magic.py --simular  sin red: qué bytes armaría flux_led para un amanecer
                                           y un atardecer de ejemplo, y los que propone la app

Qué hace al conectarse: lo mismo que la app al abrir el bloque de la Cama (luces_lib.leer_horarios):
abre la conexión (flux_led lee el estado), pide la hora del reloj y pide los 6 horarios. No escribe
horarios, no pone en hora y no cambia el color ni el encendido. Nunca muestra la IP.

Formato de un horario (bytes), según flux_led 1.2.0 (flux_led/timer.py):
  0: activo (F0) o vacío (0F) · 1 a 3: año, mes, día (una sola vez) · 4 y 5: hora y minuto
  7: días (máscara; 0 = una sola vez) · 8: acción (A1 amanecer, A2 atardecer)
  9: minutos que dura · 10 y 11: brillo inicial y final (0 a 255) · 12: blanco cálido
  13 (o 14 en los de 15 bytes): F0 = prender
Rareza de flux_led: setModeSunrise y setModeSunset copian el brillo final también en el byte 12
(blanco cálido), y al releer, flux_led llama "ww" (blanco) a todo horario con el byte 12 distinto
de 0. Por eso este script muestra el byte 12 aparte.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import argparse
import datetime
import sys

import horarios

NOMBRES_BYTES = {0: "activo", 1: "año", 2: "mes", 3: "día", 4: "hora", 5: "minuto", 6: "(sin uso)",
                 7: "días", 8: "acción", 9: "minutos que dura", 10: "brillo inicial", 11: "brillo final",
                 12: "blanco cálido"}
ACCIONES = {0xA1: "amanecer", 0xA2: "atardecer"}


def hexa(b):
    return " ".join(f"{x:02X}" for x in b)


def nombre_byte(i, largo):
    if i == largo - 1:
        return "prender (F0) / apagar (0F)"
    if largo == 15 and i == 13:
        return "blanco frío"
    return NOMBRES_BYTES.get(i, "?")


def porcentaje(byte):
    return round(byte * 100 / 255)


def como_lo_ve_flux_led(crudo):
    """Lo que entiende flux_led al leerlo, y si lo volvería a armar idéntico (sendTimers usa toBytes)."""
    from flux_led.timer import LedTimer
    t = LedTimer(bytes(crudo))
    rearmado = bytes(t.toBytes())
    return {"modo": getattr(t, "mode", "?"), "duracion": getattr(t, "duration", None),
            "brillo_inicial": getattr(t, "brightness_start", None),
            "brillo_final": getattr(t, "brightness_end", None), "blanco": getattr(t, "warmth_level", None),
            "vencido": t.isExpired(), "identico": rearmado == bytes(crudo), "rearmado": rearmado}


def detalle(crudo):
    """Las líneas que describen un amanecer o atardecer, campo por campo."""
    largo = len(crudo)
    lineas = []
    for i, b in enumerate(crudo):
        extra = ""
        if i in (10, 11):
            extra = f"  = {porcentaje(b)} %"
        elif i == 9:
            extra = f"  = {b} min"
        elif i == 8:
            extra = f"  = {ACCIONES.get(b, '?')}"
        elif i == 7:
            extra = f"  = {horarios.texto_dias(b) if b else 'una sola vez'}"
        lineas.append(f"      byte {i:2}  {b:02X}  {nombre_byte(i, largo)}{extra}")
    f = como_lo_ve_flux_led(crudo)
    lineas.append(f"      flux_led lo lee como: modo «{f['modo']}», {f['duracion']} min, "
                  f"brillo {f['brillo_inicial']} → {f['brillo_final']}, blanco cálido {f['blanco']}")
    if f["modo"] == "ww":
        lineas.append("      (flux_led lo llama «ww» porque el byte 12 no es 0)")
    lineas.append("      Al reescribirlo, flux_led lo arma " +
                  ("idéntico" if f["identico"] else f"DISTINTO: {hexa(f['rearmado'])}"))
    if f["vencido"]:
        lineas.append("      Es de una sola vez y ya pasó: flux_led lo borraría al escribir.")
    return lineas


def mostrar(crudos, reloj=None, largo=None, admite_blanco=None):
    print()
    if reloj:
        ahora = datetime.datetime.now()
        diferencia = round((reloj - ahora).total_seconds() / 60)
        print(f"Reloj de la Cama: {reloj:%H:%M} ({reloj:%d/%m/%Y}) · compu: {ahora:%H:%M} · "
              f"diferencia: {diferencia:+d} min")
    else:
        print("Reloj de la Cama: no lo informó.")
    if largo:
        print(f"Largo de cada horario: {largo} bytes · canal blanco informado: {'sí' if admite_blanco else 'no'}")
    hay = 0
    for k, crudo in enumerate(crudos, 1):
        h = horarios.interpretar(crudo, k)
        texto = ("vacío" if h["estado"] == "vacio" else
                 f"{h.get('hora') or '—'} · {h.get('texto_dias') or h.get('fecha') or '—'} · "
                 f"{h.get('accion') or h.get('motivo') or h['estado']}")
        print(f"\nLugar {k}: {texto}")
        print(f"    {hexa(crudo)}")
        if len(crudo) > 8 and crudo[8] in ACCIONES and crudo[0] == horarios.ACTIVO:
            hay += 1
            print(*detalle(crudo), sep="\n")
    print()
    if hay:
        print(f"{hay} {'horario' if hay == 1 else 'horarios'} de amanecer o atardecer: copiá esta salida y pasámela.")
    else:
        print("No hay ningún amanecer ni atardecer en la Cama. Pasame igual esta salida (sin la IP, "
              "que no aparece): sirve para saber el largo de los horarios.")


def simular():
    """Sin red: qué arma flux_led y qué propone la app, para un ejemplo."""
    from flux_led.timer import LedTimer
    print("\nSin red: amanecer de 15 min (1 % → 100 %) a las 06:45, y atardecer de 15 min (100 % → 0 %) "
          "a las 23:00, de lunes a viernes. No se conecta a nada.")
    for largo in (14, 15):
        print(f"\n== Horarios de {largo} bytes")
        for nombre, armar in (("amanecer", "setModeSunrise"), ("atardecer", "setModeSunset")):
            t = LedTimer(length=largo)
            t.setActive(True)
            t.setRepeatMask(0x3E)  # lunes a viernes
            if nombre == "amanecer":
                t.setTime(6, 45)
                getattr(t, armar)(1, 100, 15)
            else:
                t.setTime(23, 0)
                getattr(t, armar)(100, 0, 15)
            de_flux = bytes(t.toBytes())
            propuesta = bytearray(de_flux)
            propuesta[12] = 0  # la propuesta de la app: sin blanco cálido
            print(f"  {nombre}, como lo arma flux_led ({armar}):")
            print(f"    {hexa(de_flux)}")
            print(*detalle(de_flux), sep="\n")
            if bytes(propuesta) != de_flux:
                print(f"  {nombre}, propuesta de la app (byte 12 en 0):")
                print(f"    {hexa(propuesta)}")
                print(*detalle(bytes(propuesta)), sep="\n")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--simular", action="store_true", help="sin red: muestra un ejemplo armado con flux_led")
    a = p.parse_args()
    if a.simular:
        simular()
        return
    import luces_lib
    cama = next((l for l in luces_lib.LUCES if isinstance(l, luces_lib.LuzMagic)), None)
    if cama is None:
        sys.exit("No hay ninguna Magic Home en la lista de luces.")
    print(f"Leyendo los horarios de {cama.nombre} (solo lectura: no se escribe nada)…")
    try:
        leido = cama.leer_horarios()
    except luces_lib.FaltaConfig as e:
        sys.exit(str(e))
    except Exception as e:
        # Sin el texto de la excepción: podría traer la IP
        sys.exit(f"No se pudo leer la Cama ({type(e).__name__}). No se cambió nada.")
    mostrar(leido["crudos"], leido.get("reloj"), leido["protocolo"].timer_len, leido.get("admite_blanco"))


if __name__ == "__main__":
    main()
