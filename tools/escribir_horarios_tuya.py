"""Prueba crear, activar, desactivar, editar y borrar UN horario de prueba de una luz Tuya por
la nube (Device Timer). ESCRIBE EN LA NUBE: lo corre el usuario, no el agente.

Uso:  python tools/escribir_horarios_tuya.py Velador
      python tools/escribir_horarios_tuya.py Velador --limpiar      (desactiva y borra el de prueba)
      python tools/escribir_horarios_tuya.py Velador --zona America/Argentina/Buenos_Aires

Nunca toca un horario que ya existía: solo el que crea, que se llama NOMBRE_PRUEBA.
Pasos (antes de empezar los muestra todos; antes de cada escritura muestra el pedido y pide
escribir ENVIAR):
  1. Lee la lista y guarda la captura «antes» en capturas_horarios_tuya/ (ignorada por git).
  2. Crea el horario de prueba: «Apagar», una sola vez, dentro de DIAS_ADELANTE días.
  3. Lo desactiva (así no se puede disparar).  4. Lo activa.  5. Lo vuelve a desactivar.
  6. Le cambia la hora.  7. Lo borra (solo ese).  8. Compara la lista con la captura inicial.
Cada escritura se manda una vez, sin reintentar, y se relee para verificar. Si el script se
corta con el horario de prueba en la nube, dice cómo desactivarlo y borrarlo a mano.

Llamadas (documentación de Tuya, Device Timer):
  leer       GET    /v2.0/cloud/timer/device/{lámpara}
  crear      POST   /v2.0/cloud/timer/device/{lámpara}
  activar    PUT    /v2.0/cloud/timer/device/{lámpara}/state           {timer_id, enable}
  editar     PUT    /v2.0/cloud/timer/device/{lámpara}                 {timer_id, ...todo}
  borrar     DELETE /v2.0/cloud/timer/device/{lámpara}/batch?timer_ids={uno}
  NUNCA      DELETE /v2.0/cloud/timer/device/{lámpara}  (borra TODOS: bloqueado en nube_tuya)
Nunca muestra claves, el ID de la lámpara ni IDs de horarios.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import argparse
import copy
import datetime
import json
import os
import sys
import time

import leer_horarios_tuya as lht

# Solo letras ASCII, corto y sin espacios: con «PRUEBA app luces (borrar)» la nube respondió
# 40004001 «alias_name param is illegal» (la documentación no dice qué reglas tiene).
NOMBRE_PRUEBA = "PruebaAppLuces"
HORA_PRUEBA = "03:00"
HORA_NUEVA = "03:30"
DIAS_ADELANTE = 7
ACCION_PRUEBA = [{"code": "switch_led", "value": False}]  # Apagar
PALABRA = "ENVIAR"
ESPERA = 2       # segundos antes de cada relectura
RELECTURAS = 3
CARPETA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "capturas_horarios_tuya")
OCULTO = "«horario de prueba»"

SALIDA_OK, SALIDA_FRENO, SALIDA_PERMISOS, SALIDA_OTRO = 0, 1, 2, 3


class Freno(Exception):
    """Algo impide seguir. El texto es para la pantalla (sin claves ni IDs)."""

    def __init__(self, texto, salida=SALIDA_FRENO):
        super().__init__(texto)
        self.salida = salida


class Cortado(Exception):
    """El usuario no escribió ENVIAR: no se manda nada más."""


def id_de(h):
    """El ID de un horario. La documentación dice timer_id en unos lados y time_id en otros."""
    for clave in ("timer_id", "time_id", "id"):
        if isinstance(h, dict) and h.get(clave) not in (None, ""):
            return str(h[clave])
    return None


def resumen(h):
    estado = {True: "activo", False: "desactivado"}.get(h.get("enable"), "activo: sin dato")
    nombre = f" «{h['alias_name']}»" if h.get("alias_name") else ""
    return (f"{h.get('time', '—')} · {lht.texto_dias(h.get('loops'), h.get('date'))} · "
            f"{lht.texto_acciones(h.get('functions'))} · {estado}{nombre}")


def normal(lista):
    """La lista de horarios en un orden fijo, para comparar."""
    return sorted((json.dumps(h, sort_keys=True, ensure_ascii=False) for h in lista))


class Prueba:
    def __init__(self, nombre_luz, id_luz, cliente, secretos, entrada=input, espera=ESPERA):
        self.nombre_luz, self.id_luz, self.cliente = nombre_luz, id_luz, cliente
        self.secretos = secretos
        self.entrada, self.espera = entrada, espera
        self.iniciales = None      # lista de horarios al empezar
        self.ids_iniciales = set()
        self.prueba = None         # el horario de prueba como lo creamos (sin ID)
        self.prueba_id = None
        self.ultimo_estado = None  # True/False/None: lo último que se leyó del de prueba
        self.creado = self.borrado = False

    # ---------- nube ----------

    def url(self, resto=""):
        return f"/v2.0/cloud/timer/device/{self.id_luz}{resto}"

    def pedir(self, resto, nombre, action="GET", post=None, query=None):
        import nube_tuya
        from horarios_tuya import ErrorNube
        url = self.url(resto)
        try:
            nube_tuya.controlar_pedido(url, action, query)  # nunca «borrar todos»
        except ErrorNube as e:
            raise Freno(f"{e} No se mandó nada.")
        try:
            r = self.cliente.cloudrequest(url, action=action, post=post, query=query)
        except Exception as e:
            raise Freno(f"Nube ({nombre}): sin conexión ({type(e).__name__}). No sé si llegó.", SALIDA_OTRO)
        if not isinstance(r, dict) or ("Error" in r and "success" not in r):
            raise Freno(f"Nube ({nombre}): sin conexión con la nube. No sé si llegó.", SALIDA_OTRO)
        if r.get("success") is not True:
            codigo, mensaje = r.get("code"), lht.tapar(r.get("msg"), self.secretos)
            tipo = lht.tipo_de_error(codigo, mensaje)
            texto = f"Nube ({nombre}): error {codigo if codigo is not None else '—'}, «{mensaje}»."
            if tipo == "permisos":
                texto += (" Parece falta de permisos: revisá en la plataforma de Tuya que el proyecto tenga "
                          "el servicio de horarios (Device Timer) con permiso de escritura.")
            raise Freno(texto, SALIDA_PERMISOS if tipo == "permisos" else SALIDA_OTRO)
        return r.get("result")

    def leer(self):
        horarios, forma = lht.lista_de_horarios(self.pedir("", "leer"))
        if horarios is None:
            raise Freno(f"La nube respondió con una forma que este script no conoce ({forma}).")
        return [h for h in horarios if isinstance(h, dict)]

    # ---------- pantalla ----------

    def oculto(self, datos):
        """Una copia para mostrar: el ID del horario de prueba reemplazado."""
        texto = json.dumps(datos, ensure_ascii=False, indent=2)
        if self.prueba_id:
            texto = texto.replace(self.prueba_id, OCULTO)
        return lht.tapar(texto, self.secretos)

    def confirmar(self, paso, metodo, resto, cuerpo=None, consulta=None):
        print()
        print(f"Paso {paso}")
        ruta = "/v2.0/cloud/timer/device/{lámpara}" + resto
        if consulta:
            ruta += "?" + "&".join(f"{k}={v}" for k, v in consulta.items())
        print(f"  Voy a mandar: {metodo} {self.oculto(ruta).strip(chr(34))}")
        if cuerpo is not None:
            print("  Con este cuerpo:")
            for linea in self.oculto(cuerpo).splitlines():
                print("    " + linea)
        if self.entrada(f"  Escribí {PALABRA} para mandarlo (otra cosa corta la prueba): ").strip().upper() != PALABRA:
            raise Cortado()

    # ---------- resguardos ----------

    def solo_el_de_prueba(self, timer_id):
        """Toda escritura sobre un horario existente pasa por acá: solo el de prueba."""
        if not self.prueba_id or timer_id != self.prueba_id or timer_id in self.ids_iniciales:
            raise Freno("Freno de seguridad: ese pedido tocaría un horario que no es el de prueba. "
                        "No se mandó nada.")

    def buscar_prueba(self, lista):
        return next((h for h in lista if id_de(h) == self.prueba_id), None)

    def releer_hasta(self, condicion, que):
        """Relee hasta que se cumpla la condición. Devuelve (lista, horario de prueba o None)."""
        lista = h = None
        for _ in range(RELECTURAS):
            time.sleep(self.espera)
            try:
                lista = self.leer()
            except Freno as e:
                print(f"  Relectura: {e}")
                continue
            h = self.buscar_prueba(lista)
            if h is not None:
                self.ultimo_estado = h.get("enable")
            if condicion(h):
                print(f"  Relectura: {que}. OK")
                return lista, h
        if lista is None:
            raise Freno("No pude releer la lista: no sé cómo quedó.", SALIDA_OTRO)
        print(f"  Relectura: NO {que}." + (f" Quedó así: {resumen(h)}" if h else " (el de prueba no está)"))
        raise Freno("El resultado no es el esperado: corto la prueba acá.", SALIDA_OTRO)

    # ---------- pasos ----------

    def guardar_captura(self, lista):
        os.makedirs(CARPETA, exist_ok=True)
        base = f"{datetime.datetime.now():%Y-%m-%d_%H-%M-%S}_{self.nombre_luz}_antes"
        for n in range(1, 100):
            nombre = base + (f"-{n}" if n > 1 else "") + ".json"
            try:
                with open(os.path.join(CARPETA, nombre), "x", encoding="utf-8") as f:
                    json.dump({"luz": self.nombre_luz, "fecha": datetime.datetime.now().isoformat(timespec="seconds"),
                               "horarios": lista}, f, ensure_ascii=False, indent=2)
                return nombre
            except FileExistsError:
                continue
        raise Freno("No se pudo guardar la captura.")

    def zona(self, lista, pedida):
        if pedida:
            return pedida
        zonas = {h.get("timezone_id") for h in lista if h.get("timezone_id")}
        if len(zonas) == 1:
            return zonas.pop()
        if not zonas:
            raise Freno("Ningún horario dice su zona horaria. Corré de nuevo con --zona "
                        "(por ejemplo --zona America/Argentina/Buenos_Aires).")
        raise Freno(f"Los horarios tienen zonas distintas ({', '.join(sorted(zonas))}): elegí una con --zona.")

    def correr(self, zona_pedida=None):
        # 1. Lista inicial y captura
        print("\nPaso 1 · Leo la lista de horarios (solo lectura).")
        self.iniciales = self.leer()
        self.ids_iniciales = {id_de(h) for h in self.iniciales if id_de(h)}
        print(f"  Horarios ahora: {len(self.iniciales)}")
        for h in self.iniciales:
            print("   - " + resumen(h))
        if any(h.get("alias_name") == NOMBRE_PRUEBA for h in self.iniciales):
            raise Freno(f"Ya hay un horario llamado «{NOMBRE_PRUEBA}» (de una prueba anterior). "
                        "Borralo primero con --limpiar. No mandé nada.")
        if len(self.ids_iniciales) != len(self.iniciales):
            raise Freno("Algún horario vino sin ID: no puedo asegurar que no lo toco. No mandé nada.")
        zona = self.zona(self.iniciales, zona_pedida)
        captura = self.guardar_captura(self.iniciales)
        print(f"  Captura «antes»: capturas_horarios_tuya/{captura}")
        print("  Antes de seguir: copiala FUERA del repo (por ejemplo a Documentos).")

        # 2. Crear
        fecha = datetime.date.today() + datetime.timedelta(days=DIAS_ADELANTE)
        self.prueba = {"alias_name": NOMBRE_PRUEBA, "time": HORA_PRUEBA, "timezone_id": zona,
                       "date": f"{fecha:%Y%m%d}", "loops": "0000000", "functions": copy.deepcopy(ACCION_PRUEBA)}
        self.fecha_texto = f"{fecha:%d/%m}"
        self.confirmar(f"2 · Crear el horario de prueba (Apagar, una vez, {self.fecha_texto} {HORA_PRUEBA}). "
                       "La API lo crea activo; el paso 3 lo desactiva enseguida.", "POST", "", self.prueba)
        self.creado = True  # desde acá, si algo falla, hay que limpiar (puede haber llegado)
        resultado = self.pedir("", "crear", action="POST", post=self.prueba)
        devuelto = id_de(resultado) if isinstance(resultado, dict) else (str(resultado) if resultado else None)
        nuevos = []
        for _ in range(RELECTURAS):
            time.sleep(self.espera)
            lista = self.leer()
            nuevos = [h for h in lista if id_de(h) not in self.ids_iniciales]
            if nuevos:
                break
        if len(nuevos) != 1 or nuevos[0].get("alias_name") != NOMBRE_PRUEBA:
            raise Freno(f"Después de crear esperaba exactamente 1 horario nuevo llamado «{NOMBRE_PRUEBA}» "
                        f"y encontré {len(nuevos)}. No sigo.", SALIDA_OTRO)
        self.prueba_id = id_de(nuevos[0])
        self.ultimo_estado = nuevos[0].get("enable")
        if devuelto and devuelto != self.prueba_id:
            print("  Ojo: el ID que devolvió «crear» no coincide con el que aparece en la lista; uso el de la lista.")
        print(f"  Relectura: apareció el horario de prueba. OK ({resumen(nuevos[0])})")
        iguales = all(nuevos[0].get(k) == v for k, v in self.prueba.items() if k != "alias_name")
        if not iguales:
            print("  Ojo: algún campo no quedó como se mandó (ver arriba).")

        # 3-5. Desactivar, activar, desactivar
        for paso, enable in (("3 · Desactivarlo (así no se puede disparar)", False),
                             ("4 · Activarlo", True), ("5 · Desactivarlo otra vez", False)):
            self.cambiar_estado(paso, enable)

        # 6. Editar la hora
        self.solo_el_de_prueba(self.prueba_id)
        editado = dict(self.prueba, timer_id=self.prueba_id, time=HORA_NUEVA)
        self.confirmar(f"6 · Cambiarle la hora a {HORA_NUEVA} (se manda el horario completo)", "PUT", "", editado)
        self.pedir("", "editar", action="PUT", post=editado)
        self.prueba["time"] = HORA_NUEVA
        lista, h = self.releer_hasta(lambda h: h is not None and h.get("time") == HORA_NUEVA,
                                     f"la hora quedó en {HORA_NUEVA}")
        otros = [k for k, v in self.prueba.items() if h.get(k) != v]
        print("  El resto de los campos: " + ("igual." if not otros else f"cambió {', '.join(otros)}."))
        if h.get("enable") is not False:
            print("  Ojo: después de editar quedó ACTIVO (editar lo reactivó). Lo desactivo antes de borrar.")
            self.cambiar_estado("6b · Desactivarlo de nuevo", False)
        else:
            print("  Sigue desactivado después de editar.")

        # 7. Borrar solo el de prueba
        self.solo_el_de_prueba(self.prueba_id)
        consulta = {"timer_ids": self.prueba_id}
        self.confirmar("7 · Borrar el horario de prueba (solo ese)", "DELETE", "/batch", dict(consulta), consulta)
        self.pedir("/batch", "borrar", action="DELETE", post=dict(consulta), query=consulta)
        lista, _ = self.releer_hasta(lambda h: h is None, "el horario de prueba ya no está")
        self.borrado = True

        # 8. Comparar con la captura inicial
        print("\nPaso 8 · Comparo la lista con la captura inicial.")
        if normal(lista) == normal(self.iniciales):
            print(f"  La lista quedó IDÉNTICA a la inicial ({len(lista)} horarios).")
            return SALIDA_OK
        antes = {id_de(h): h for h in self.iniciales}
        despues = {id_de(h): h for h in lista}
        for i in antes.keys() - despues.keys():
            print("  Falta: " + resumen(antes[i]))
        for i in despues.keys() - antes.keys():
            print("  Sobra: " + resumen(despues[i]))
        for i in antes.keys() & despues.keys():
            if normal([antes[i]]) != normal([despues[i]]):
                print(f"  Cambió: {resumen(antes[i])}  →  {resumen(despues[i])}")
        print("  La lista NO quedó igual a la inicial: revisala en SmartLife (tenés la captura «antes»).")
        return SALIDA_OTRO

    def cambiar_estado(self, paso, enable):
        self.solo_el_de_prueba(self.prueba_id)
        cuerpo = {"timer_id": self.prueba_id, "enable": enable}
        self.confirmar(paso, "PUT", "/state", cuerpo)
        self.pedir("/state", "activar" if enable else "desactivar", action="PUT", post=cuerpo)
        self.releer_hasta(lambda h: h is not None and h.get("enable") is enable,
                          "quedó activo" if enable else "quedó desactivado")

    # ---------- si se corta ----------

    def como_limpiar(self):
        if not self.creado or self.borrado:
            return
        estado = {False: "desactivado", True: "ACTIVO"}.get(self.ultimo_estado, "en un estado que no sé")
        hora = (self.prueba or {}).get("time", HORA_PRUEBA)
        print()
        print("=" * 70)
        print(f"ATENCIÓN: el horario de prueba «{NOMBRE_PRUEBA}» puede haber quedado en la nube")
        print(f"(Apagar, una sola vez, el {getattr(self, 'fecha_texto', '?')} a las {hora}). Lo último que leí: {estado}.")
        print("Para que no se dispare, desactivalo y borralo:")
        print(f"  - con este script:  python tools/escribir_horarios_tuya.py {self.nombre_luz} --limpiar")
        print(f"  - o a mano en SmartLife: {self.nombre_luz} → Programación → el de las {hora} del "
              f"{getattr(self, 'fecha_texto', '?')} → apagá su interruptor y después borralo.")
        print("Los demás horarios no se tocaron.")
        print("=" * 70)

    def limpiar(self):
        lista = self.leer()
        candidatos = [h for h in lista if h.get("alias_name") == NOMBRE_PRUEBA and h.get("functions") == ACCION_PRUEBA
                      and str(h.get("loops") or "0000000") == "0000000" and h.get("date")]
        if not candidatos:
            print(f"No hay ningún horario de prueba «{NOMBRE_PRUEBA}» en la nube. No hice nada.")
            return SALIDA_OK
        self.ids_iniciales = {id_de(h) for h in lista if h not in candidatos}
        for h in candidatos:
            self.prueba_id = id_de(h)
            if not self.prueba_id:
                raise Freno("El horario de prueba vino sin ID: borralo a mano en SmartLife.")
            self.creado, self.borrado, self.ultimo_estado = True, False, h.get("enable")
            self.prueba, self.fecha_texto = h, f"{str(h['date'])[6:8]}/{str(h['date'])[4:6]}"
            print("Horario de prueba: " + resumen(h))
            if h.get("enable") is not False:
                self.cambiar_estado("L1 · Desactivarlo", False)
            consulta = {"timer_ids": self.prueba_id}
            self.solo_el_de_prueba(self.prueba_id)
            self.confirmar("L2 · Borrarlo (solo ese)", "DELETE", "/batch", dict(consulta), consulta)
            self.pedir("/batch", "borrar", action="DELETE", post=dict(consulta), query=consulta)
            self.releer_hasta(lambda x: x is None, "el horario de prueba ya no está")
            self.borrado = True
        return SALIDA_OK


def mostrar_plan(nombre, limpiar):
    print(f"Luz: {nombre}. Esto es lo que va a hacer el script (nada se manda sin que escribas {PALABRA}):")
    if limpiar:
        print("  Lee   GET    /v2.0/cloud/timer/device/{lámpara}           la lista de horarios")
        print(f"  Busca los horarios llamados «{NOMBRE_PRUEBA}» (Apagar, una sola vez). Ningún otro.")
        print("  Escribe PUT   …/{lámpara}/state   {timer_id: «horario de prueba», enable: false}  (si estaba activo)")
        print("  Escribe DELETE …/{lámpara}/batch?timer_ids=«horario de prueba»                   (lo borra)")
        print("  Relee la lista para confirmar que ya no está.")
        return
    print("  1. Lee   GET    /v2.0/cloud/timer/device/{lámpara}   la lista; guarda la captura «antes».")
    print(f"  2. Escribe POST  …/{{lámpara}}   crea «{NOMBRE_PRUEBA}»: Apagar, una sola vez, dentro de "
          f"{DIAS_ADELANTE} días a las {HORA_PRUEBA}.")
    print("  3. Escribe PUT   …/{lámpara}/state   enable: false (lo desactiva: así no se dispara).")
    print("  4. Escribe PUT   …/{lámpara}/state   enable: true  (lo activa).")
    print("  5. Escribe PUT   …/{lámpara}/state   enable: false (lo desactiva otra vez).")
    print(f"  6. Escribe PUT   …/{{lámpara}}         el horario completo con la hora {HORA_NUEVA}.")
    print("  7. Escribe DELETE …/{lámpara}/batch?timer_ids=«horario de prueba»   (borra solo ese).")
    print("  8. Lee la lista y la compara con la captura inicial.")
    print("  Después de cada escritura relee la lista para verificar. Solo se toca el horario de prueba;")
    print("  «borrar todos» (DELETE …/{lámpara} sin /batch) está bloqueado.")


def main(argv=None, entrada=input, cliente=None, espera=ESPERA):
    ap = argparse.ArgumentParser(description="Prueba crear, activar, editar y borrar un horario de prueba (escribe en la nube).")
    ap.add_argument("luz", nargs="?", default="Velador")
    ap.add_argument("--limpiar", action="store_true", help=f"desactiva y borra los horarios «{NOMBRE_PRUEBA}»")
    ap.add_argument("--zona", help="zona horaria (timezone_id) si los horarios no la dicen")
    args = ap.parse_args(argv)

    region, access_id, access_secret = lht.leer_claves()
    nombre, id_luz = lht.id_de_luz(args.luz)
    secretos = (access_id, access_secret, id_luz)
    mostrar_plan(nombre, args.limpiar)
    if entrada("¿Arranco? Escribí SI para seguir (solo el paso 1 lee; nada se escribe sin ENVIAR): ").strip().upper() != "SI":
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
    prueba = Prueba(nombre, id_luz, cliente, secretos, entrada=entrada, espera=espera)
    try:
        return prueba.limpiar() if args.limpiar else prueba.correr(args.zona)
    except Cortado:
        print("Cortado: no mandé nada más.")
        prueba.como_limpiar()
        return SALIDA_OK if not prueba.creado or prueba.borrado else SALIDA_OTRO
    except Freno as e:
        print(lht.tapar(e, secretos))
        prueba.como_limpiar()
        return e.salida
    except (KeyboardInterrupt, EOFError):
        print("\nInterrumpido.")
        prueba.como_limpiar()
        return SALIDA_OTRO


if __name__ == "__main__":
    sys.exit(main())
