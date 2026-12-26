"""Prueba si la Cama obedece por la nube de Magic Home. MANDA ÓRDENES A LA LUZ. Lo corre el usuario.

Uso:  python tools/escribir_cama_nube.py

La apaga, la prende y le cambia el color, y al final la deja como estaba. Pide escribir ENVIAR antes de
cada orden, manda cada una una sola vez y después lee el estado para ver si obedeció y cuánto tardó.
No toca los horarios y no guarda nada. No muestra claves, IDs, direcciones ni el mail.

Las órdenes son las mismas que la app manda por la wifi: las arma flux_led según el modelo de la luz.
"""
import sys
import time

from leer_cama_nube import Falla, como_esta, entrar, leer_aparatos, pedir, titulo

ESPERA, PAUSA = 15, 1  # segundos: cuánto se espera a que obedezca, y cada cuánto se mira


def crudo(texto):
    try:
        b = bytes.fromhex(texto)
    except (TypeError, ValueError):
        b = b""
    if len(b) != 14 or b[0] != 0x81 or b[2] not in (0x23, 0x24) or sum(b[:13]) & 0xFF != b[13]:
        raise Falla("La nube dio el estado de la luz en un formato que no conozco. No se sigue.")
    return b


class Luz:
    def __init__(self, permiso, aparato):
        self.permiso, self.mac = permiso, aparato["macAddress"]

    def leer(self):
        r = pedir("/sendRequestCommand/MagicHue", {"hexData": "818a8b96", "macAddress": self.mac, "responseCount": 14}, self.permiso)
        return crudo(r.get("data"))

    def mandar(self, mensajes):
        pedir("/sendCommandBatch/MagicHue",
              {"dataCommandItems": [{"hexData": bytes(m).hex(), "macAddress": self.mac} for m in mensajes]}, self.permiso)


def armador(estado):
    """(prender, color, si es solo de color): arman los mensajes para este modelo, sin conectarse a nada."""
    from flux_led.base_device import LEDENETDevice
    from flux_led.const import STATE_BLUE, STATE_COOL_WHITE, STATE_GREEN, STATE_RED, STATE_WARM_WHITE
    luz = LEDENETDevice("0.0.0.0")
    luz._set_protocol_from_msg(estado, "LEDENET")
    if not luz.process_state_response(estado):
        raise Falla("flux_led no entiende el estado de la luz. No se sigue.")

    def prender(si):
        return [luz._protocol.construct_state_change(si)]

    def color(r, g, b):
        return luz._generate_levels_change({STATE_RED: r, STATE_GREEN: g, STATE_BLUE: b,
                                            STATE_WARM_WHITE: None, STATE_COOL_WHITE: None})[0]
    return prender, color, luz.color_modes == {"RGB"}


def confirmar(que):
    print(f"\n{que}")
    return input("Escribí ENVIAR para mandarlo (otra cosa: no): ").strip() == "ENVIAR"


def esperar(luz, cumple):
    """(segundos que tardó o None, último estado). Solo lee."""
    desde, ultimo, falla = time.monotonic(), None, None
    while True:
        try:
            ultimo = luz.leer()
            if cumple(ultimo):
                return time.monotonic() - desde, ultimo
        except Falla as e:
            falla = e
        if time.monotonic() - desde >= ESPERA:
            if ultimo is None:
                print(f"  No se pudo leer cómo quedó. {falla}")
            return None, ultimo
        time.sleep(PAUSA)


def paso(luz, que, mensajes, cumple, resumen):
    if not confirmar(que):
        print("  No se mandó.")
        resumen.append((que, "no se mandó"))
        return False
    try:
        luz.mandar(mensajes)
    except Falla as e:
        print(f"  {e}")  # puede haber llegado igual: se mira, pero no se manda de nuevo
        aceptada = "la nube dio error"
    else:
        aceptada = "la nube la aceptó"
    tardo, estado = esperar(luz, cumple)
    texto = f"{aceptada}; " + (f"obedeció en {tardo:.1f} s" if tardo is not None else "NO se vio el cambio")
    print(f"  {texto}. Ahora: {como_esta(estado.hex()) if estado else 'sin dato'}.")
    vio = input("  ¿Se vio en la luz? (s/n): ").strip().lower()[:1]
    resumen.append((que, texto + "; en la luz: " + {"s": "sí", "n": "no"}.get(vio, "sin responder")))
    return True


def elegir(aparatos):
    if not aparatos:
        raise Falla("La cuenta no tiene ningún aparato.")
    if len(aparatos) == 1:
        return aparatos[0]
    for i, a in enumerate(aparatos, 1):
        print(f"  {i}. {titulo(a)}")
    n = input("¿Cuál es la Cama? (número): ").strip()
    if not n.isdigit() or not 1 <= int(n) <= len(aparatos):
        raise Falla("Ese número no está. No se mandó nada.")
    return aparatos[int(n) - 1]


def main():
    print("Prueba si la Cama obedece por la nube: la apaga, la prende, le cambia el color y la deja como estaba.\n")
    permiso = entrar()
    aparato = elegir(leer_aparatos(permiso))
    if aparato.get("isOnline") is False:
        raise Falla("La nube dice que la luz no está conectada. No se mandó nada.")
    luz = Luz(permiso, aparato)
    antes = luz.leer()
    print(f"\n{titulo(aparato)}, antes: {como_esta(antes.hex())}")
    prender, color, solo_color = armador(antes)
    # 0x61 y 0x62: color fijo. Con blanco propio, un blanco prendido tampoco se podría reponer
    if antes[3] not in (0x61, 0x62) or (antes[9] and not solo_color):
        raise Falla("La luz no está en un color fijo, y después no la podría dejar igual.\nPonele un color desde la app y corré esto "
                    f"de nuevo. No se mandó nada. (modo {antes[3]:#04x}, blanco {antes[9]}, modelo {antes[1]:#04x})")
    prendida, rgb = antes[2] == 0x23, tuple(antes[6:9])
    fuerza = max(rgb) or 255
    # Azul; si ya estaba azul, rojo. Con la misma intensidad que tenía
    otro, nombre = ((0, 0, fuerza), "azul") if rgb[2] < fuerza or rgb[0] or rgb[1] else ((fuerza, 0, 0), "rojo")
    es = lambda si: lambda e: (e[2] == 0x23) is si
    tiene = lambda c: lambda e: tuple(e[6:9]) == c
    pasos = [("Apagarla", prender(False), es(False)), ("Prenderla", prender(True), es(True))]
    if not prendida:
        pasos.reverse()
    pasos.insert(2 if prendida else 1, (f"Ponerla en {nombre}", color(*otro), tiene(otro)))
    resumen, mandado = [], False
    try:
        for que, mensajes, cumple in pasos:
            mandado = paso(luz, que, mensajes, cumple, resumen) or mandado
    finally:
        # También si algo se cortó a la mitad
        if mandado:
            volver = [*color(*rgb), *([] if prendida else prender(False))]
            if prendida:
                volver += prender(True)
            paso(luz, "Dejarla como estaba", volver, lambda e: e[2] == antes[2] and tuple(e[6:9]) == rgb, resumen)
        print("\nResumen (podés pegármelo):")
        for que, texto in resumen:
            print(f"  {que}: {texto}")
        print(f"  Modelo {antes[1]:#04x}, versión {antes[10]}")


if __name__ == "__main__":
    try:
        main()
    except Falla as e:
        sys.exit(str(e))
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nCancelado. Si la Cama quedó distinta, acomodala desde la app.")
