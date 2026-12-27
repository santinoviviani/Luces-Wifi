"""Prueba si una luz Tuya acepta COLOR en sus horarios. ESCRIBE EN LA NUBE y PRENDE LA LUZ:
lo corre el usuario, no el agente.

Uso:  python tools/escribir_color_tuya.py Velador
      python tools/escribir_color_tuya.py Techo
      python tools/escribir_color_tuya.py Velador --solo fade     (o --solo horario)
      python tools/escribir_color_tuya.py Velador --limpiar       (borra lo que haya quedado de prueba)

Con la luz apagada y sin tocarla. Antes de cada escritura muestra qué manda y pide ENVIAR.
  A. Horario simple: crea «PruebaAppColor» (una sola vez, dentro de unos minutos) que prende
     con color, espera a que se dispare, pregunta qué se vio y lo borra. La nube rechazó
     «colour_data_v2» en los horarios (40004002, 23/12/2026): prueba en orden los otros nombres
     y formas del color, y se queda con el primero que la nube acepta (uno solo se crea).
  B. Fade (solo si la luz tiene planes de despertar): agrega un despertar de prueba con otro
     color, que sube en 5 minutos; pregunta qué se vio y lo saca.
El color de cada prueba es distinto del que tenía la luz: así se nota si lo puso el horario.
Nunca toca los horarios ni los planes que ya existían, y al final compara. Guarda capturas en
capturas_horarios_tuya/ (ignorada por git). Nunca muestra claves ni IDs.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import argparse
import base64
import datetime
import json
import os
import sys
import time

import escribir_horarios_tuya as eh
import leer_horarios_tuya as lht
import planes_tuya as pt
from escribir_horarios_tuya import (Cortado, Freno, PALABRA, SALIDA_FRENO, SALIDA_OK, SALIDA_OTRO,
                                    SALIDA_PERMISOS, id_de, normal, resumen)

NOMBRE_PRUEBA = "PruebaAppColor"  # solo letras: la nube rechaza espacios y paréntesis
COLORES = (("verde", 120), ("azul", 240), ("violeta", 300))
MINUTOS = 3          # cuánto falta para que se dispare
MARGEN = 60          # segundos: si falta menos que esto después de confirmar, se elige otra hora
TRANSICION = 5
DESPERTAR = "wakeup_mode"


def cerca(a, b):
    return min((a - b) % 360, (b - a) % 360) < 50


class PruebaColor(eh.Prueba):
    def __init__(self, *a, dormir=time.sleep, ahora=datetime.datetime.now, **k):
        super().__init__(*a, **k)
        self.dormir, self.ahora = dormir, ahora
        self.resultados = []
        self.plan_puesto = False  # puede haber quedado el despertar de prueba
        self.cuando = None

    # ---------- nube ----------

    def url(self, resto=""):
        return resto if resto.startswith("/v1.") else super().url(resto)

    def estado(self):
        r = self.pedir(f"/v1.0/devices/{self.id_luz}/status", "estado")
        return {s["code"]: s.get("value") for s in r or [] if isinstance(s, dict) and s.get("code")}

    def formas_color(self):
        """Las formas de escribir el color, en el orden en que se prueban: [(código, máximo, como texto)].
        Los nombres salen de las dos listas de instrucciones que da la nube para esta luz."""
        nombres = {}
        for url, que in ((f"/v1.0/devices/{self.id_luz}/functions", "instrucciones"),
                         (f"/v1.1/devices/{self.id_luz}/specifications", "especificación")):
            try:
                r = self.pedir(url, que)
            except Freno as e:
                print(f"  {e} Sigo sin esa lista.")
                continue
            for f in (r or {}).get("functions") or []:
                codigo = str(f.get("code")) if isinstance(f, dict) else ""
                if not codigo.startswith("colour_data") or codigo in nombres:
                    continue
                try:
                    v = f.get("values")
                    nombres[codigo] = int((json.loads(v) if isinstance(v, str) else v)["s"]["max"])
                except (KeyError, TypeError, ValueError):
                    nombres[codigo] = 1000 if codigo.endswith("_v2") else 255
        if not nombres:
            raise Freno("La nube no dice que esta luz acepte un color. No mandé nada.")
        print("  Color según la nube: " + ", ".join(f"{c} (hasta {m})" for c, m in nombres.items()))
        self.resultados.append("nombres del color: " + ", ".join(f"{c} hasta {m}" for c, m in nombres.items()))
        # colour_data aunque no figure: es el nombre de siempre en las instrucciones estándar
        nombres.setdefault("colour_data", max(nombres.values()))
        orden = sorted(nombres, key=lambda c: c.endswith("_v2"))
        return [(c, nombres[c], texto) for c in orden for texto in (False, True)]

    # ---------- preguntas ----------

    def elegir_color(self, estado):
        """Un color lejos del que la luz tiene guardado."""
        tono = None
        for codigo in ("colour_data_v2", "colour_data"):
            valor = estado.get(codigo)
            try:
                valor = json.loads(valor) if isinstance(valor, str) else valor
                tono = int(valor["h"])
                break
            except (KeyError, TypeError, ValueError):
                continue
        return next(c for c in COLORES if tono is None or not cerca(c[1], tono))

    def pedir_apagada(self):
        for _ in range(3):
            self.entrada("\nApagá la luz desde la app (no desde la llave de la pared) y apretá Enter: ")
            estado = self.estado()
            if estado.get("switch_led") is False:
                return estado
            print("  La nube dice que sigue prendida. Esperá unos segundos y probá de nuevo.")
        raise Freno("La luz sigue prendida según la nube: así no se nota si prendió sola. No sigo.")

    def esperar(self, hasta):
        print(f"  Ahora no toques la luz. Tiene que pasar a las {hasta:%H:%M}.")
        while (falta := (hasta - self.ahora()).total_seconds()) > 0:
            self.dormir(min(falta, 30))
        self.dormir(30)  # margen: la nube puede tardar

    def preguntar(self, color):
        while True:
            r = self.entrada(f"  ¿Qué hizo la luz? 1 = prendió en {color} · 2 = prendió en otro color · "
                             "3 = no prendió: ").strip()
            if r in ("1", "2", "3"):
                return {"1": f"prendió en {color}", "2": "prendió en OTRO color", "3": "NO prendió"}[r], r == "1"

    # ---------- A: horario simple ----------

    def probar_horario(self, zona, formas):
        """Crea el horario con la primera de `formas` que la nube acepte y pregunta qué se vio.
        Devuelve (salió bien, las formas que quedan sin probar)."""
        nombre, tono = self.elegir_color(self.pedir_apagada())
        while True:
            self.cuando = (self.ahora() + datetime.timedelta(minutes=MINUTOS + 1)).replace(second=0, microsecond=0)
            print(f"\nPaso A · Crear UN horario de prueba: prender en {nombre.upper()} a las {self.cuando:%H:%M}, una sola vez.")
            print("  Pruebo estas formas de escribir el color, y paro en la primera que la nube acepte:")
            for codigo, maximo, texto in formas:
                print(f"    - {codigo}, hasta {maximo}, como {'texto' if texto else 'objeto'}")
            if self.entrada(f"  Escribí {PALABRA} para mandarlo (otra cosa corta la prueba): ").strip().upper() != PALABRA:
                raise Cortado()
            if (self.cuando - self.ahora()).total_seconds() >= MARGEN:
                break
            print("  Pasó mucho tiempo: elijo una hora nueva. No mandé nada todavía.")
        for k, forma in enumerate(formas):
            if (self.cuando - self.ahora()).total_seconds() < MARGEN / 2:
                raise Freno("Se hizo tarde para esa hora. Empezá de nuevo.")
            creado = self.crear_con(zona, tono, *forma)
            if creado:
                return self.mirar(nombre, *creado), formas[k + 1:]
        return False, []

    def crear_con(self, zona, tono, codigo, maximo, como_texto):
        """(qué se mandó, el horario creado), o None si la nube lo rechazó."""
        valor = {"h": tono, "s": maximo, "v": maximo}
        if como_texto:
            valor = json.dumps(valor, separators=(",", ":"))
        self.prueba = {"alias_name": NOMBRE_PRUEBA, "time": f"{self.cuando:%H:%M}", "timezone_id": zona,
                       "date": f"{self.cuando:%Y%m%d}", "loops": "0000000",
                       "functions": [{"code": "switch_led", "value": True}, {"code": "work_mode", "value": "colour"},
                                     {"code": codigo, "value": valor}]}
        que = f"horario con {codigo} (hasta {maximo}, " + ("texto)" if como_texto else "objeto)")
        self.creado, self.borrado, self.prueba_id = True, False, None
        rechazo = None
        try:
            self.pedir("", "crear", action="POST", post=self.prueba)
        except Freno as e:
            rechazo = e
            print(f"  {que}: {e}")
        nuevos = []
        for _ in range(1 if rechazo else eh.RELECTURAS):
            self.dormir(self.espera)
            nuevos = [h for h in self.leer() if id_de(h) not in self.ids_iniciales]
            if nuevos:
                break
        if not nuevos:
            if rechazo is None:
                raise Freno("La nube dijo que sí, pero el horario no aparece en la lista. No sigo.", SALIDA_OTRO)
            self.borrado = True  # no llegó a crearse
            if rechazo.salida == SALIDA_PERMISOS:
                raise rechazo
            self.resultados.append(f"{que}: la nube lo RECHAZÓ. {rechazo}")
            return None
        if len(nuevos) != 1 or nuevos[0].get("alias_name") != NOMBRE_PRUEBA:
            raise Freno(f"Esperaba un solo horario nuevo llamado «{NOMBRE_PRUEBA}» y encontré {len(nuevos)}. No sigo.",
                        SALIDA_OTRO)
        self.prueba_id, self.ultimo_estado = id_de(nuevos[0]), nuevos[0].get("enable")
        return que, nuevos[0]

    def mirar(self, nombre, que, creado):
        igual = creado.get("functions") == self.prueba["functions"]
        guardado = "guardado igual" if igual else "guardado DISTINTO: " + lht.texto_acciones(creado.get("functions"))
        print(f"  Creado. {resumen(creado)}")
        self.esperar(self.cuando)
        texto, bien = self.preguntar(nombre)
        self.resultados.append(f"{que}: {guardado}; {texto}")
        self.borrar_horario()
        return bien

    def borrar_horario(self):
        if self.buscar_prueba(self.leer()) is None:
            print("  El horario de prueba ya no está en la nube.")
        else:
            self.solo_el_de_prueba(self.prueba_id)
            consulta = {"timer_ids": self.prueba_id}
            self.confirmar("Borrar el horario de prueba (solo ese)", "DELETE", "/batch", dict(consulta), consulta)
            self.pedir("/batch", "borrar", action="DELETE", post=dict(consulta), query=consulta)
            self.releer_hasta(lambda h: h is None, "el horario de prueba ya no está")
        self.borrado = True

    # ---------- B: fade ----------

    def leer_despertar(self):
        b, _ = pt.a_bytes(self.estado().get(DESPERTAR))
        if b is None or pt.planes(b, *pt.FORMA["32"]) is None:
            raise Freno("No pude interpretar los planes de despertar. No mandé nada.")
        return b

    def mandar_despertar(self, b, paso):
        print(f"\nPaso {paso}")
        print(f"  Voy a mandar los planes de despertar de la luz ({b[1]} en total). Los tuyos van idénticos.")
        if self.entrada(f"  Escribí {PALABRA} para mandarlo (otra cosa corta la prueba): ").strip().upper() != PALABRA:
            raise Cortado()

    def enviar_despertar(self, b):
        self.pedir(f"/v1.0/iot-03/devices/{self.id_luz}/commands", "mandar planes", action="POST",
                   post={"commands": [{"code": DESPERTAR, "value": base64.b64encode(b).decode()}]})
        for _ in range(6):
            self.dormir(self.espera)
            if self.leer_despertar() == b:
                print("  Relectura: quedó como se mandó. OK")
                return
        raise Freno("La relectura no coincide con lo mandado. No sigo.", SALIDA_OTRO)

    def ruta_pendiente(self):
        return os.path.join(eh.CARPETA, f"color_pendiente_{self.nombre_luz}.json")

    def probar_fade(self):
        nombre, tono = self.elegir_color(self.pedir_apagada())
        antes = self.leer_despertar()
        while True:
            ahora = self.ahora()
            inicio = (ahora + datetime.timedelta(minutes=MINUTOS + 1)).replace(second=0, microsecond=0)
            pico = inicio + datetime.timedelta(minutes=TRANSICION)
            hoy = [k == inicio.weekday() for k in range(7)]
            try:
                nuevo = pt.con_plan_nuevo(antes, "despertar", {
                    "inicio": f"{inicio:%H:%M}", "dias": hoy, "transicion": TRANSICION, "duracion": 0,
                    "tono": tono, "saturacion": 100, "valor": 100}, con_tono=True)
            except pt.ErrorPlan as e:
                raise Freno(f"No se puede armar el despertar de prueba: {e} No mandé nada.")
            self.mandar_despertar(nuevo, f"B · Agregar un despertar de prueba en {nombre.upper()}: "
                                         f"sube de {inicio:%H:%M} a {pico:%H:%M}")
            if (inicio - self.ahora()).total_seconds() >= MARGEN:
                break
            print("  Pasó mucho tiempo: elijo una hora nueva. No mandé nada todavía.")
        if self.leer_despertar() != antes:
            raise Freno("Los planes cambiaron mientras tanto. No mandé nada: empezá de nuevo.")
        os.makedirs(eh.CARPETA, exist_ok=True)
        with open(self.ruta_pendiente(), "w", encoding="utf-8") as f:
            json.dump({"contenido": pt.contenido(nuevo, "despertar", nuevo[1] - 1), "antes": antes.hex()}, f)
        self.plan_puesto, self.cuando = True, inicio
        self.enviar_despertar(nuevo)
        self.esperar(pico)
        texto, bien = self.preguntar(nombre)
        gradual = self.entrada("  ¿Subió de a poco? (si / no): ").strip().lower().startswith("s") if texto[0] != "N" else None
        self.resultados.append(f"fade: {texto}" + ("" if gradual is None else ", de a poco" if gradual else ", de golpe"))
        self.quitar_plan()
        return bien

    def quitar_plan(self):
        """Saca solo el despertar de prueba, buscado por su contenido. False si no quedó ninguno."""
        try:
            with open(self.ruta_pendiente(), encoding="utf-8") as f:
                datos = json.load(f)
            contenido, antes = datos["contenido"], bytes.fromhex(datos["antes"])
        except FileNotFoundError:
            return False
        except (OSError, ValueError, KeyError, TypeError):
            raise Freno("No pude leer cuál era el despertar de prueba: borralo a mano en SmartLife.")
        b = self.leer_despertar()
        lugares = pt.buscar_por_contenido(b, "despertar", contenido)
        if len(lugares) > 1:
            raise Freno("Hay más de un despertar igual al de prueba: borralo a mano en SmartLife.")
        if lugares:
            self.plan_puesto = True
            sin = pt.sin_plan(b, "despertar", lugares[0])
            self.mandar_despertar(sin, "Sacar el despertar de prueba (solo ese)")
            self.enviar_despertar(sin)
            print("  Los planes quedaron " + ("IDÉNTICOS a los de antes." if sin == antes else
                                                "distintos de los de antes: miralos en SmartLife."))
        else:
            print("  El despertar de prueba ya no está.")
        self.plan_puesto = False
        os.remove(self.ruta_pendiente())
        return True

    # ---------- todo ----------

    def correr_color(self, zona_pedida=None, solo=None):
        if os.path.exists(self.ruta_pendiente()):
            raise Freno("Quedó un despertar de prueba de antes: corré primero con --limpiar. No mandé nada.")
        self.iniciales = self.leer()
        self.ids_iniciales = {id_de(h) for h in self.iniciales if id_de(h)}
        if any(h.get("alias_name") == NOMBRE_PRUEBA for h in self.iniciales):
            raise Freno(f"Quedó un horario «{NOMBRE_PRUEBA}» de antes: corré primero con --limpiar. No mandé nada.")
        if len(self.ids_iniciales) != len(self.iniciales):
            raise Freno("Algún horario vino sin ID: no puedo asegurar que no lo toco. No mandé nada.")
        self.guardar_captura(self.iniciales)
        print(f"  Leí {len(self.iniciales)} horarios y guardé una captura.")
        if solo != "fade":
            zona = self.zona(self.iniciales, zona_pedida)
            bien, quedan = self.probar_horario(zona, self.formas_color())
            while not bien and quedan and self.entrada(
                    "\nNo salió. ¿Pruebo con otra forma de escribir el color? (si / no): ").strip().lower().startswith("s"):
                bien, quedan = self.probar_horario(zona, quedan)
        if solo != "horario":
            if DESPERTAR in self.estado():
                self.probar_fade()
            elif solo == "fade":
                print("Esta luz no tiene planes de despertar: no hay fade para probar.")
        final = self.leer()
        iguales = normal(final) == normal(self.iniciales)
        self.resultados.append("tus horarios: " + ("quedaron idénticos" if iguales else "NO quedaron iguales, revisalos en SmartLife"))
        return SALIDA_OK if iguales else SALIDA_OTRO

    def limpiar_color(self):
        algo = False
        lista = self.leer()
        de_prueba = [h for h in lista if h.get("alias_name") == NOMBRE_PRUEBA and h.get("date")
                     and str(h.get("loops") or "0000000") == "0000000"]
        self.ids_iniciales = {id_de(h) for h in lista if h not in de_prueba}
        for h in de_prueba:
            self.prueba_id, self.creado, self.borrado, algo = id_de(h), True, False, True
            print("Horario de prueba: " + resumen(h))
            self.borrar_horario()
        algo = self.quitar_plan() or algo
        if not algo:
            print("No quedó nada de prueba. No hice nada.")
        return SALIDA_OK

    def mostrar_resumen(self):
        if self.resultados:
            print("\n" + "=" * 60 + f"\nRESUMEN PARA PEGAR · {self.nombre_luz}")
            for r in self.resultados:
                print("  - " + lht.tapar(r, self.secretos))
            print("=" * 60)

    def como_limpiar(self):
        horario = self.creado and not self.borrado
        if not horario and not self.plan_puesto:
            return
        que = "el horario de prueba" if horario else "el despertar de prueba"
        print("\n" + "=" * 60)
        print(f"ATENCIÓN: puede haber quedado {que}" +
              (f" de las {self.cuando:%H:%M}" if self.cuando else "") + ", que prende la luz.")
        if self.plan_puesto:
            print("Se repite todas las semanas hasta que lo saques.")
        print(f"Para borrarlo:  python tools/escribir_color_tuya.py {self.nombre_luz} --limpiar")
        print("O borralo a mano en SmartLife. Lo tuyo no se tocó.")
        print("=" * 60)


def main(argv=None, entrada=input, cliente=None, espera=eh.ESPERA, dormir=time.sleep, ahora=datetime.datetime.now):
    ap = argparse.ArgumentParser(description="Prueba si una luz Tuya acepta color en los horarios (escribe y prende la luz).")
    ap.add_argument("luz")
    ap.add_argument("--solo", choices=("horario", "fade"))
    ap.add_argument("--limpiar", action="store_true", help="borra lo que haya quedado de prueba")
    ap.add_argument("--zona", help="zona horaria, si los horarios no la dicen")
    args = ap.parse_args(argv)

    region, access_id, access_secret = lht.leer_claves()
    nombre, id_luz = lht.id_de_luz(args.luz)
    secretos = (access_id, access_secret, id_luz)
    if args.limpiar:
        print(f"{nombre}: busco y borro solo lo que haya quedado de la prueba de color.")
    else:
        print(f"{nombre}: voy a crear horarios de prueba que PRENDEN LA LUZ con color, y después los borro.")
        print("Tarda unos 5 minutos por prueba, 10 la del fade. No toco tus horarios.")
        print("Antes: cerrá Hi-lights en la compu y no uses SmartLife para cambiar horarios mientras corre.")
    print(f"Nada se escribe sin que pongas {PALABRA}.")
    if entrada("¿Arranco? Escribí SI: ").strip().upper() != "SI":
        print("No hice nada.")
        return SALIDA_OK

    if cliente is None:
        import nube_tuya
        from horarios_tuya import ErrorNube
        try:
            cliente = nube_tuya._cliente((region, access_id, access_secret))
        except ErrorNube as e:
            print(lht.tapar(e, secretos))
            return SALIDA_PERMISOS if e.tipo == "permisos" else SALIDA_FRENO
    prueba = PruebaColor(nombre, id_luz, cliente, secretos, entrada=entrada, espera=espera, dormir=dormir, ahora=ahora)
    try:
        return prueba.limpiar_color() if args.limpiar else prueba.correr_color(args.zona, args.solo)
    except Cortado:
        print("Cortado: no mandé nada más.")
        return SALIDA_OTRO if prueba.plan_puesto or (prueba.creado and not prueba.borrado) else SALIDA_OK
    except Freno as e:
        print(lht.tapar(e, secretos))
        return e.salida
    except (KeyboardInterrupt, EOFError):
        print("\nInterrumpido.")
        return SALIDA_OTRO
    finally:
        prueba.mostrar_resumen()
        prueba.como_limpiar()


if __name__ == "__main__":
    sys.exit(main())
