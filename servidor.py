"""Servidor local de la interfaz nueva (página web en la carpeta web/).

Escucha solo en el propio equipo (127.0.0.1). Para abrirla en una ventana propia: python app.py
Para ver el diseño con luces simuladas: python servidor.py --demo

En Android corre este mismo servidor adentro del celular, también en 127.0.0.1: lo arranca
android/app/src/main/python/arranque.py.
"""
import argparse, copy, datetime, json, os, re, secrets, sys, tempfile, threading, time, webbrowser
from concurrent.futures import ThreadPoolExecutor

from flask import Flask, jsonify, request

CARPETA = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(CARPETA, "web")
HOSTS_PERMITIDOS = ("127.0.0.1", "localhost")


class Puerta:
    """El servidor que se puede rehacer sin cerrar la ventana: al agregar, renombrar o quitar una luz, o
    al pasar de las luces de ejemplo a las propias, se arma la app de nuevo y toma el lugar de la anterior.

    cambiable: False con --demo (siempre luces de ejemplo). al_crear(app, demo): se llama con cada app nueva."""

    def __init__(self, demo=False, cambiable=True, al_crear=None, volver_tarde=False, **opciones):
        self.cambiable, self._al_crear, self._opciones = cambiable, al_crear, {"volver_tarde": volver_tarde, **opciones}
        self._candado = threading.Lock()
        self.app = None
        self._armar(demo)

    def _armar(self, demo):
        opciones = {**self._opciones, "volver_tarde": self._opciones["volver_tarde"] and not demo}
        if self.app is not None:
            opciones["token"] = self.app.config["TOKEN"]
        nueva = crear_app(demo=demo, puerta=self, **opciones)
        nueva.demo = demo
        if self._al_crear:
            self._al_crear(nueva, demo)
        if self.app is not None:
            for k in ("ULTIMO_LATIDO", "VINCULO_VISTO"):
                nueva.config[k] = self.app.config[k]
            if nueva.avisos is not None and self.app.avisos is not None:
                nueva.avisos.conocer(self.app.avisos)
        self.app = nueva

    def rehacer(self, demo=None):
        with self._candado:
            vieja = self.app
            vieja.cerrar()
            # Lo que se armó con la lista de luces anterior se carga de nuevo
            for nombre in ("luces_lib", "grupos", "moods"):
                sys.modules.pop(nombre, None)
            self._armar(vieja.demo if demo is None else demo)

    def __call__(self, entorno, empezar):
        return self.app(entorno, empezar)


def crear_app(demo=False, token=None, auto_reactivar=True, espera_verificar=1.5, espera_nube=None, volver_tarde=False,
              vinculo=None, avisos=None, puerta=None, pase=None):
    if demo:
        # grupos.py importa de luces_lib: en demo, que use las luces simuladas
        # (no se lee devices.json ni se manda nada a la red)
        import luces_demo
        sys.modules["luces_lib"] = luces_demo
        archivo_grupos = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_grupos.json")
        archivo_moods = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_moods.json")
        archivo_orden = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_orden.json")
        # Los respaldos de la demo tampoco van al repo
        carpeta_respaldos = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_respaldos")
        ruta_pausados = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_pausados.json")
        ruta_pausas_tuya = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_pausas_tuya.json")
        ruta_programaciones = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_programaciones.json")
        if os.path.exists(ruta_programaciones):
            os.remove(ruta_programaciones)  # las luces de la demo arrancan de cero: esto también
    else:
        archivo_grupos = archivo_moods = None
        carpeta_respaldos = None  # respaldos_horarios/ (en el .gitignore)
        ruta_pausados = None  # %APPDATA%\\LucesWifi\\horarios_pausados.json (fuera del repo)
        ruta_pausas_tuya = None  # %APPDATA%\\LucesWifi\\pausas_tuya.json (fuera del repo)
        ruta_programaciones = None  # %APPDATA%\\LucesWifi\\programaciones.json (fuera del repo)

    import luces_lib
    import horarios
    import respaldos
    import pausados
    import horarios_tuya
    import planes_tuya
    import pausas_tuya
    import programaciones
    import comedero as modulo_comedero
    import nube_tuya
    import base64
    ruta_pausados = ruta_pausados or pausados.ruta_por_defecto()
    ruta_pausas_tuya = ruta_pausas_tuya or pausas_tuya.ruta_por_defecto()
    ruta_programaciones = ruta_programaciones or programaciones.ruta_por_defecto()
    if espera_nube is None:
        espera_nube = 0.3 if demo else 4  # segundos entre mandar a la nube y cada relectura
    from grupos import Grupos, accion_grupo
    from moods import Moods, aplicar_mood, leer_para_mood

    LUCES = luces_lib.LUCES
    NoResponde = luces_lib.NoResponde
    SinColor = luces_lib.SinColor
    POR_NOMBRE = {luz.nombre: luz for luz in LUCES}
    # Una orden por vez por luz: las Tuya rechazan dos conexiones al mismo tiempo
    CANDADOS = {luz.nombre: threading.Lock() for luz in LUCES}
    # Lo que se hace por la nube de Tuya no usa la conexión local: tiene su propio candado, así
    # se puede manejar la luz mientras se guardan sus horarios
    CANDADOS_NUBE = {luz.nombre: threading.Lock() for luz in LUCES}
    CANDADO_GRUPOS = threading.Lock()

    nombres = [luz.nombre for luz in LUCES]
    if demo:
        # La demo arranca con su grupo y sus moods de ejemplo (en la carpeta temporal)
        grupos = Grupos(nombres, archivo=archivo_grupos, iniciales=luces_lib.GRUPOS_INICIALES)
        moods = Moods(archivo=archivo_moods, iniciales=luces_lib.MOODS_INICIALES)
    else:
        grupos = Grupos(nombres)
        moods = Moods()
    CANDADO_MOODS = threading.Lock()
    from orden import Orden, limpio
    orden = Orden(archivo_orden if demo else os.path.join(os.path.dirname(moods.archivo), "orden.json"))

    class ConCandado:
        # moods.py habla directo con cada luz: así pasa por el candado de esa luz
        def __init__(self, luz):
            self.luz = luz
            self.nombre = luz.nombre
            self.blanco = bool(getattr(luz, "blanco", False))

        def leer_controles(self):
            with CANDADOS[self.nombre]:
                return self.luz.leer_controles()

        def aplicar_controles(self, estado):
            with CANDADOS[self.nombre]:
                self.luz.aplicar_controles(estado)

    ENVUELTAS = [ConCandado(luz) for luz in LUCES]
    ENVUELTAS_POR_NOMBRE = {e.nombre: e for e in ENVUELTAS}

    app = Flask(__name__, static_folder=WEB, static_url_path="")
    app.config["TOKEN"] = token or secrets.token_urlsafe(24)
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
    # Los usa app.py para saber si la ventana sigue abierta
    app.config["ULTIMO_LATIDO"] = None
    app.config["ADIOS"] = None  # cuándo avisó la página que se cerraba

    # ---------- seguridad ----------

    @app.before_request
    def controlar():
        # Solo pedidos dirigidos a esta compu (evita que otra página use un nombre falso)
        if request.host.rsplit(":", 1)[0] not in HOSTS_PERMITIDOS:
            return jsonify(error="No permitido"), 403
        if request.path.startswith("/api/"):
            # Solo la ventana conoce el código: otra página abierta no puede mandar órdenes
            if not secrets.compare_digest(request.headers.get("X-Token", ""), app.config["TOKEN"]):
                return jsonify(error="No permitido"), 403
            app.config["ULTIMO_LATIDO"] = time.monotonic()
            # Cualquier pedido nuevo (por ejemplo, al recargar) cancela un "adiós" anterior
            app.config["ADIOS"] = None

    @app.after_request
    def cabeceras(resp):
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        # La pantalla usa solo los archivos de la app, y ninguna otra página puede mostrarla adentro.
        # Los estilos sueltos hacen falta para los colores de las luces; data:, para el QR del pase.
        resp.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    # Cuando otra app toma el lugar de esta (Puerta), sus hilos de fondo terminan
    CERRADA = threading.Event()

    # ---------- utilidades ----------

    def error(texto, codigo):
        return jsonify(error=texto), codigo

    def buscar_luz(i):
        if not 0 <= i < len(LUCES):
            return None
        return LUCES[i]

    def publico(c):
        # Solo valores para la pantalla: nunca IDs, IPs ni claves
        return {k: c.get(k) for k in ("encendida", "brillo", "modo", "temperatura", "color")}

    def entero(datos, minimo, maximo):
        try:
            v = int(datos.get("valor"))
        except (TypeError, ValueError):
            raise ValueError("Valor inválido")
        if not minimo <= v <= maximo:
            raise ValueError(f"El valor va de {minimo} a {maximo}")
        return v

    def rgb(datos):
        # Acepta "#rrggbb" (el color de las barras de tono y saturación, a intensidad máxima)
        texto = str(datos.get("color", ""))
        if len(texto) != 7 or texto[0] != "#":
            raise ValueError("Color inválido")
        try:
            return tuple(int(texto[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            raise ValueError("Color inválido")

    # Falta config_local.json (o su clave): el mensaje dice qué crear. La demo no lo tiene.
    FaltaConfig = getattr(luces_lib, "FaltaConfig", ())

    def texto_falla(e):
        if isinstance(e, FaltaConfig):
            return str(e), 500
        if isinstance(e, horarios.HorariosIlegibles):
            return str(e), 502
        if isinstance(e, SinColor):
            return "No se pudo ajustar el brillo", 409
        if isinstance(e, NoResponde):
            if getattr(e, "motivo", "") == "solo en casa":
                return "Solo en casa", 503
            return (str(e), 502) if str(e) else ("No responde", 503)
        return "Error", 500

    def tiene_temperatura(luz):
        return bool(getattr(luz, "tiene_temperatura", getattr(luz, "blanco", False)))

    def preparar_orden(luz, accion, datos):
        """Valida y devuelve una función sin argumentos que manda la orden."""
        if accion == "encender":
            return luz.encender
        if accion == "apagar":
            return luz.apagar
        if accion == "brillo":
            p = entero(datos, 1, 100)
            return lambda: luz.brillo(p)
        if accion == "color":
            if not getattr(luz, "tiene_color", True):
                raise ValueError("Esta luz no tiene color")
            r, g, b = rgb(datos)
            return lambda: luz.color_al_brillo(r, g, b)
        if accion == "modo" and getattr(luz, "blanco", False) and getattr(luz, "tiene_color", True):
            modo = datos.get("valor")
            if modo == "white":
                return luz.modo_blanco
            if modo == "colour":
                return luz.modo_color
            raise ValueError("Modo inválido")
        if accion == "temperatura" and tiene_temperatura(luz):
            t = entero(datos, 0, 100)
            return lambda: luz.temperatura(t)
        raise ValueError("Orden desconocida")

    # ---------- páginas ----------

    @app.get("/")
    def inicio():
        return app.send_static_file("index.html")

    # ---------- luces ----------

    @app.get("/api/latido")
    def latido():
        return jsonify(ok=True)

    @app.post("/api/adios")
    def adios():
        # La página se está cerrando (o recargando): app.py espera unos segundos y,
        # si no llega otro pedido, termina
        app.config["ADIOS"] = time.monotonic()
        return jsonify(ok=True)

    @app.get("/api/luces")
    def lista_luces():
        return jsonify([
            {"id": i, "nombre": luz.nombre, "blanco": bool(getattr(luz, "blanco", False)),
             "tiene_color": bool(getattr(luz, "tiene_color", True)), "tiene_temperatura": tiene_temperatura(luz),
             # Horarios en la sección Horarios: los de la Magic Home o los de la nube de Tuya
             "tiene_horarios": bool(getattr(luz, "tiene_horarios", False) or getattr(luz, "horarios_nube", False))}
            for i, luz in enumerate(LUCES)
        ])

    @app.get("/api/luces/<int:i>")
    def leer_luz(i):
        luz = buscar_luz(i)
        if luz is None:
            return error("Luz desconocida", 404)
        if request.args.get("cerca"):
            # Para ver solos los cambios hechos en otro lado: nunca gasta pedidos de la nube ni hace
            # esperar a una orden. Sin controles: no se leyó
            if not CANDADOS[luz.nombre].acquire(blocking=False):
                return jsonify(controles=None)
            try:
                c = getattr(luz, "leer_cerca", luz.leer_controles)()
                return jsonify(controles=c and publico(c))
            except Exception:
                return jsonify(controles=None)
            finally:
                CANDADOS[luz.nombre].release()
        try:
            with CANDADOS[luz.nombre]:
                return jsonify(controles=publico(luz.leer_controles()))
        except Exception as e:
            return error(*texto_falla(e))

    @app.post("/api/luces/<int:i>/<accion>")
    def orden_luz(i, accion):
        luz = buscar_luz(i)
        if luz is None:
            return error("Luz desconocida", 404)
        try:
            orden = preparar_orden(luz, accion, request.get_json(silent=True) or {})
        except ValueError as e:
            return error(str(e), 400)
        with CANDADOS[luz.nombre]:
            try:
                orden()
            except Exception as e:
                return error(*texto_falla(e))
            # Devolvemos cómo quedó (solo lectura)
            try:
                return jsonify(ok=True, controles=publico(luz.leer_controles()))
            except Exception:
                return jsonify(ok=True, controles=None)

    # ---------- horarios ----------

    def sin_horarios(luz):
        # Las rutas de la Magic Home (editar, pausar, respaldos, reloj) no van para las Tuya
        if luz is not None and getattr(luz, "horarios_nube", False):
            return error("Los horarios de esta luz están en la nube de Tuya: se manejan con sus propios botones.", 400)
        return error("Esta luz no tiene horarios", 404)

    @app.get("/api/luces/<int:i>/horarios")
    def leer_horarios(i):
        # Lee los horarios guardados en la luz y su reloj. No escribe nada.
        luz = buscar_luz(i)
        if luz is not None and getattr(luz, "horarios_nube", False):
            return leer_horarios_nube(luz)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return sin_horarios(luz)
        try:
            with CANDADOS[luz.nombre]:
                leido = luz.leer_horarios()
                # Con el candado tomado: ninguna pausa puede estar a mitad de camino
                limpiar_sobrantes(luz, leido["crudos"])
        except Exception as e:
            return error(*texto_falla(e))
        # Solo lo que muestra la pantalla: nunca la IP ni los bytes crudos
        # (la huella identifica esta lectura, para saber si cambió antes de revisar)
        return jsonify(**vista_horarios(leido, luz))

    def leer_horarios_nube(luz):
        # Tuya: los horarios están en su nube. Se leen con el candado de la luz (se manejan
        # con las rutas /horarios-nube/, más abajo).
        # A la pantalla van solo las filas: nunca IDs (del dispositivo ni de los horarios).
        # Los planes de sueño y despertar (si la luz los tiene) van aparte: si fallan, el
        # error queda en su bloque y los horarios se muestran igual. A la pantalla van solo
        # las filas y una huella de cada valor (para detectar cambios): nunca los bytes.
        planes = planes_error = planes_aviso = None
        try:
            with CANDADOS_NUBE[luz.nombre]:
                lista = horarios_tuya.lista_de_horarios(luz.leer_horarios_nube())
                # Con el candado tomado: ninguna escritura puede estar a mitad de camino
                vista_nube = datos_horarios_nube(luz, lista)
                if getattr(luz, "planes_nube", False):
                    try:
                        planes, planes_aviso = vista_planes(luz, luz.leer_estado_nube())
                    except horarios_tuya.ErrorNube as e:
                        planes_error = str(e)
                    except Exception:
                        planes_error = "No se pudieron leer los planes de sueño y despertar."
        except horarios_tuya.ErrorNube as e:
            return error(str(e), 403 if e.tipo == "permisos" else 502)
        except Exception:
            return error("No se pudieron leer los horarios de la nube.", 502)
        respuesta = {"tipo": "tuya", **vista_nube}
        if getattr(luz, "planes_nube", False):
            respuesta["planes"] = planes or {}
            respuesta["planes_error"] = planes_error
            respuesta["planes_aviso"] = planes_aviso
            respuesta["tono_editable"] = con_tono(luz)
        return jsonify(respuesta)

    def limpiar_sobrantes(luz, crudos):
        """Saca del archivo de pausados las pausas que ya no hacen falta: la luz
        tiene el horario original idéntico byte a byte (por ejemplo, se reactivó
        pero no se pudo anotar). En la forma B, además, el horario sin el día ya
        no está. Solo toca el archivo, nunca la luz; el original sigue en la luz y
        en los respaldos. Se llama con el candado de la luz tomado y una lectura
        recién hecha. Si el archivo no se puede leer, no hace nada."""
        if getattr(luz, "pausa_en_luz", False):
            return
        en_luz = [bytes(c) for c in crudos]
        try:
            _, propios = pausados.de_luz(ruta_pausados, luz.nombre)
        except (OSError, pausados.PausadosIlegibles):
            return
        for e in propios:
            try:
                original = bytes.fromhex(e["crudo"])
                # Más copias del original que las que quedaron al pausar: volvió a la luz
                if en_luz.count(original) <= e.get("copias_en_luz", 0):
                    continue
                if e.get("forma") == "B" and bytes.fromhex(e.get("crudo_en_luz", "")) in en_luz:
                    continue  # sigue salteando el día: la pausa vale
                pausados.quitar(ruta_pausados, e["id"])
            except (ValueError, KeyError, OSError, pausados.PausadosIlegibles):
                continue

    @app.post("/api/luces/<int:i>/horarios/revisar")
    def revisar_horario(i):
        # Etapa 3a: relee, compara con lo que se vio y simula el envío. No escribe nada.
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return sin_horarios(luz)
        datos = request.get_json(silent=True) or {}
        try:
            lugar = int(datos.get("lugar"))
        except (TypeError, ValueError):
            return error("Lugar inválido", 400)
        try:
            with CANDADOS[luz.nombre]:
                leido = luz.leer_horarios()
        except Exception as e:
            return error(*texto_falla(e))
        if horarios.huella(leido["crudos"]) != datos.get("huella"):
            return error("Los horarios de la luz cambiaron desde la última lectura. Leelos de nuevo antes de editar.", 409)
        try:
            nuevo = horarios.validar_nuevo(datos.get("horario"), bool(leido.get("admite_blanco")))
            plan = horarios.simular(leido["crudos"], lugar, nuevo, leido["protocolo"])
        except ValueError as e:
            return error(str(e), 400)
        plan.pop("esperados")  # los bytes no van a la pantalla: alcanza con la huella_plan
        return jsonify(plan)

    def vista_horarios(leido, luz=None):
        # Lo mismo que devuelve la lectura: sin IP ni bytes crudos
        vista = {"lugares": horarios.lugares(leido["crudos"]),
                 "reloj": horarios.reloj(leido["reloj"], datetime.datetime.now()),
                 "huella": horarios.huella(leido["crudos"]),
                 "admite_blanco": bool(leido.get("admite_blanco"))}
        if luz is not None and not getattr(luz, "pausa_en_luz", False):
            for h, crudo in zip(vista["lugares"], leido["crudos"]):
                h["no_pausable"] = horarios.motivo_no_pausable(crudo)
            vista.update(info_pausados(luz))
            try:
                _, propios = pausados.de_luz(ruta_pausados, luz.nombre)
            except (OSError, pausados.PausadosIlegibles):
                propios = []
            for e in propios:
                if e.get("forma") != "B":
                    continue
                en_luz = bytes.fromhex(e["crudo_en_luz"])
                for h, crudo in zip(vista["lugares"], leido["crudos"]):
                    if bytes(crudo) == en_luz and "pausa_id" not in h:
                        # Sigue en la luz sin ese día: el interruptor de su fila lo reactiva
                        h["saltea"] = e.get("proximo_texto", "")
                        h["pausa_id"] = e["id"]
                        h["no_pausable"] = "Tiene una pausa «Solo esta vez»"
                        break
        return vista

    def info_pausados(luz):
        """Los horarios pausados de esta luz (guardados en la app), sin bytes crudos.
        Si el archivo falta o está dañado, lo dice tal cual; nunca lo pisa."""
        try:
            estado, lista = pausados.de_luz(ruta_pausados, luz.nombre)
        except pausados.PausadosIlegibles as e:
            return {"pausados": [], "pausados_bloqueado": True,
                    "pausados_aviso": f"No se pudo leer horarios_pausados.json: {e}. No se muestra ni se "
                                      "cambia ningún horario pausado, y el archivo no se tocó."}
        except OSError:
            return {"pausados": [], "pausados_bloqueado": True,
                    "pausados_aviso": "No se pudo leer horarios_pausados.json. No se muestra ni se cambia "
                                      "ningún horario pausado."}
        aviso = None
        if estado == "falta":
            try:
                _, todos = respaldos.listar(luz.nombre, carpeta=carpeta_respaldos, maximo=None)
            except OSError:
                todos = []
            n = sum(1 for r in todos if r.get("motivo", "").startswith("pausar"))
            if n:
                aviso = (f"No se encontró el archivo de horarios pausados, pero hay {n} "
                         f"{'pausa registrada' if n == 1 else 'pausas registradas'} en los respaldos de esta luz. "
                         "Si tenías horarios pausados, se pueden recuperar desde «Restaurar desde un respaldo».")
        vista = [vista_pausado(e) for e in lista]
        return {"pausados": vista, "pausados_bloqueado": False, "pausados_aviso": aviso,
                "pausados_vencidos": sum(1 for p in vista if p.get("deberia_estar_activo"))}

    def vista_pausado(e):
        p = {"id": e["id"], "lugar": e.get("lugar"), "fecha": fecha_respaldo(e.get("fecha")),
             "tipo": e.get("tipo", "normal"),
             "horario": horarios.interpretar(bytes.fromhex(e["crudo"]), e.get("lugar") or 0)}
        if p["tipo"] != "una_vez":
            return p
        hasta = datetime.datetime.fromisoformat(e["hasta_pc"])
        ahora = datetime.datetime.now()
        p.update(forma=e["forma"], proximo=e.get("proximo_texto", ""),
                 hasta=f"{horarios.DIAS[hasta.weekday()][2]} {hasta:%d/%m}, {hasta:%H:%M}")
        if e.get("auto_fallo"):
            auto, motivo = False, e["auto_fallo"]
        elif not e.get("huella_luz"):
            auto, motivo = False, "No se pudo verificar la pausa en la luz"
        elif not a_tiempo(hasta):
            auto, motivo = False, "A esa hora la app estaba cerrada"
        else:
            auto, motivo = True, ""
        p.update(auto=auto, motivo_auto=motivo,
                 deberia_estar_activo=hasta <= ahora and not auto)
        return p

    @app.post("/api/luces/<int:i>/horarios/escribir")
    def escribir_horario(i):
        # Etapa 3b. Todo con el candado de la luz: releer, volver a simular, respaldo,
        # mandar una copia de la lista con sendTimers y releer para verificar.
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return sin_horarios(luz)
        datos = request.get_json(silent=True) or {}
        try:
            lugar = int(datos.get("lugar"))
        except (TypeError, ValueError):
            return error("Lugar inválido", 400)
        with CANDADOS[luz.nombre]:
            # 1. Releer: si la luz cambió desde que la viste, no se escribe nada
            try:
                leido = luz.leer_horarios()
            except Exception as e:
                return error(*texto_falla(e))
            if horarios.huella(leido["crudos"]) != datos.get("huella"):
                return error("Los horarios de la luz cambiaron desde la última lectura. "
                             "No se escribió nada: leelos de nuevo.", 409)
            # 2. Volver a simular: tiene que dar lo mismo que confirmaste
            try:
                nuevo = horarios.validar_nuevo(datos.get("horario"), bool(leido.get("admite_blanco")))
                plan = horarios.simular(leido["crudos"], lugar, nuevo, leido["protocolo"])
            except ValueError as e:
                return error(str(e), 400)
            if plan["bloqueos"]:
                return error("Ahora la revisión tiene bloqueos. No se escribió nada: revisá de nuevo.", 409)
            if plan["huella_plan"] != datos.get("huella_plan"):
                return error("El resultado cambió desde que lo revisaste. No se escribió nada: revisá de nuevo.", 409)
            # 3 a 5: respaldo, escribir y verificar
            copia = horarios.lista_para_enviar(leido["crudos"], lugar, nuevo, leido["protocolo"].timer_len)
            return respaldar_mandar_verificar(luz, leido, plan, copia, f"editar lugar {lugar}",
                                              {"pedido": {"lugar": lugar, **nuevo}})

    def respaldar_mandar_verificar(luz, leido, plan, copia, motivo, extra,
                                   antes_de_mandar=None, al_terminar=None):
        """Pasos comunes de editar, restaurar, pausar y reactivar, con el candado de la luz tomado.

        `copia` es una lista nueva de LedTimer armada con la misma receta que se simuló.
        `antes_de_mandar(respaldo)` puede devolver una respuesta de error: entonces no se manda.
        `al_terminar(estado)` devuelve datos para sumar a la respuesta.
        """
        # 3. Respaldo: si no se puede guardar, no se escribe
        protocolo = leido["protocolo"]
        try:
            nombre = respaldos.guardar(luz.nombre, motivo, {
                "reloj_luz": leido["reloj"].isoformat(timespec="seconds") if leido["reloj"] else None,
                "largo": protocolo.timer_len,
                "antes": respaldos.a_hex(leido["crudos"]),
                "antes_pantalla": horarios.lugares(leido["crudos"]),
                **extra,
                "esperado": respaldos.a_hex(plan["esperados"]),
            }, carpeta=carpeta_respaldos)
        except OSError:
            return error("No se pudo guardar el respaldo. No se escribió nada.", 500)
        if antes_de_mandar is not None:
            fallo = antes_de_mandar(nombre)
            if fallo is not None:
                return fallo
        # 4. Escribir: siempre una copia de la lista
        falla_envio = None
        try:
            luz.mandar_horarios(list(copia))
        except Exception as e:
            falla_envio = texto_falla(e)[0]  # igual se relee: puede haber llegado
        # 5. Verificar. El controlador puede tardar en aplicar lo que recibió: si la
        # relectura no coincide, se espera un poco y se relee (hasta dos veces más)
        # antes de decir que no lo recibió o que quedó distinta.
        despues = None
        for intento in range(3):
            if intento:
                time.sleep(espera_verificar)
            try:
                despues = luz.leer_horarios()
            except Exception:
                continue  # se queda con la última lectura que salió (si hubo)
            if [bytes(c) for c in despues["crudos"]] == plan["esperados"]:
                break
        if despues is None:
            mas = al_terminar("sin-verificar") if al_terminar else {}
            return jsonify(estado="sin-verificar", respaldo=nombre, falla_envio=falla_envio, **mas)
        crudos = [bytes(c) for c in despues["crudos"]]
        if crudos == plan["esperados"]:
            estado, distintos = "ok", []
        elif crudos == [bytes(c) for c in leido["crudos"]]:
            estado, distintos = "sin-cambios", []  # no llegó: la luz quedó como antes
        else:
            estado = "distinto"
            distintos = [k + 1 for k, (a, b) in enumerate(zip(crudos, plan["esperados"])) if a != b]
        mas = al_terminar(estado) if al_terminar else {}
        limpiar_sobrantes(luz, despues["crudos"])  # seguimos con el candado y la lectura recién hecha
        return jsonify(estado=estado, distintos=distintos, respaldo=nombre, falla_envio=falla_envio,
                       **mas, **vista_horarios(despues, luz))

    # ---------- restaurar desde un respaldo ----------

    def fecha_respaldo(texto):
        try:
            return datetime.datetime.fromisoformat(texto).strftime("%d/%m/%Y %H:%M")
        except (TypeError, ValueError):
            return ""

    @app.get("/api/luces/<int:i>/respaldos")
    def listar_respaldos(i):
        # Los 20 más recientes de esta luz y cuántos hay. Sin bytes ni IP. No borra nada.
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return sin_horarios(luz)
        try:
            total, lista = respaldos.listar(luz.nombre, carpeta=carpeta_respaldos)
        except OSError:
            return error("No se pudo leer la carpeta de respaldos", 500)
        salida = []
        for r in lista:
            if "problema" in r:
                salida.append({"nombre": r["nombre"], "problema": r["problema"]})
            else:
                salida.append({"nombre": r["nombre"], "fecha": fecha_respaldo(r["fecha_pc"]),
                               "motivo": r["motivo"], "lugares": horarios.lugares(r["crudos"])})
        return jsonify(total=total, respaldos=salida)

    def preparar_restaurar(luz, datos):
        """Relee la luz, revisa el respaldo y simula. Devuelve (leido, respaldo, crudos, plan)
        o una respuesta de error. Se llama con el candado de la luz tomado."""
        try:
            leido = luz.leer_horarios()
        except Exception as e:
            return error(*texto_falla(e))
        if horarios.huella(leido["crudos"]) != datos.get("huella"):
            return error("Los horarios de la luz cambiaron desde la última lectura. "
                         "No se escribió nada: leelos de nuevo.", 409)
        try:
            info, objetivo = respaldos.leer(datos.get("nombre"), luz.nombre,
                                            leido["protocolo"].timer_len, carpeta=carpeta_respaldos)
        except respaldos.RespaldoInvalido as e:
            return error(f"Ese respaldo no se puede usar: {e}.", 400)
        except OSError:
            return error("No se pudo leer el respaldo.", 500)
        plan = horarios.simular_restaurar(leido["crudos"], objetivo, leido["protocolo"])
        return leido, info, objetivo, plan

    @app.post("/api/luces/<int:i>/respaldos/revisar")
    def revisar_restaurar(i):
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return sin_horarios(luz)
        datos = request.get_json(silent=True) or {}
        with CANDADOS[luz.nombre]:
            r = preparar_restaurar(luz, datos)
        if not isinstance(r, tuple) or len(r) != 4:
            return r
        _, info, _, plan = r
        plan.pop("esperados")  # los bytes no van a la pantalla
        return jsonify(**plan, nombre=datos.get("nombre"), fecha=fecha_respaldo(info.get("fecha_pc")),
                       motivo=str(info.get("motivo", "")))

    @app.post("/api/luces/<int:i>/respaldos/restaurar")
    def restaurar_respaldo(i):
        # Los mismos controles que editar: releer, revisar el respaldo, volver a simular,
        # respaldo de cómo está ahora, mandar una copia y verificar.
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return sin_horarios(luz)
        datos = request.get_json(silent=True) or {}
        with CANDADOS[luz.nombre]:
            r = preparar_restaurar(luz, datos)
            if not isinstance(r, tuple) or len(r) != 4:
                return r
            leido, info, objetivo, plan = r
            if plan["bloqueos"]:
                return error("Ahora la revisión tiene bloqueos. No se escribió nada: revisá de nuevo.", 409)
            if plan["huella_plan"] != datos.get("huella_plan"):
                return error("El resultado cambió desde que lo revisaste. No se escribió nada: revisá de nuevo.", 409)
            return respaldar_mandar_verificar(luz, leido, plan, horarios.lista_de_respaldo(objetivo),
                                              "antes de restaurar", {"restaura": datos.get("nombre")})

    # ---------- pausar y reactivar (Magic Home: la copia queda en la app) ----------

    def luz_con_pausa(i):
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return None, sin_horarios(luz)
        if getattr(luz, "pausa_en_luz", False):  # Tuya, más adelante: usa el activado de la nube
            return None, error("Esta luz pausa sus horarios de otra forma", 400)
        return luz, None

    def pausados_legibles(luz):
        # Si el archivo está dañado, no se pausa ni se reactiva nada (no se pisa)
        info = info_pausados(luz)
        if info["pausados_bloqueado"]:
            return error(info["pausados_aviso"], 409)
        return None

    def preparar_pausa(luz, datos, accion):
        """Relee, revisa y simula. Devuelve (leido, plan, entrada) o una respuesta de error.
        Se llama con el candado de la luz tomado."""
        fallo = pausados_legibles(luz)
        if fallo is not None:
            return fallo
        try:
            leido = luz.leer_horarios()
        except Exception as e:
            return error(*texto_falla(e))
        if horarios.huella(leido["crudos"]) != datos.get("huella"):
            return error("Los horarios de la luz cambiaron desde la última lectura. "
                         "No se escribió nada: leelos de nuevo.", 409)
        if accion == "pausar":
            try:
                lugar = int(datos.get("lugar"))
                if datos.get("modo") == "una_vez":
                    plan = horarios.simular_solo_esta_vez(leido["crudos"], lugar, leido["protocolo"], leido["reloj"])
                else:
                    plan = horarios.simular_pausar(leido["crudos"], lugar, leido["protocolo"])
            except (TypeError, ValueError) as e:
                return error(str(e) if isinstance(e, ValueError) and str(e) else "Lugar inválido", 400)
            return leido, plan, None
        entrada = pausados.buscar(ruta_pausados, luz.nombre, datos.get("id"))
        if entrada is None:
            return error("Ese horario pausado ya no está en la app.", 404)
        plan = plan_reactivar(leido, entrada)
        if plan.get("sin_lugar"):
            return error("No hay lugar libre en la luz: los 6 lugares están ocupados. No se hizo nada.", 409)
        if plan.get("no_esta"):
            return error("Este horario ya no está en la luz como quedó al pausarlo, así que no se le puede "
                         "devolver el día. No se hizo nada. El original está en el respaldo "
                         f"{entrada.get('respaldo')}.", 409)
        return leido, plan, entrada

    def plan_reactivar(leido, entrada):
        original = bytes.fromhex(entrada["crudo"])
        if entrada.get("forma") == "B":
            return horarios.simular_devolver_dia(leido["crudos"], original, bytes.fromhex(entrada["crudo_en_luz"]),
                                                 leido["protocolo"], entrada.get("lugar"))
        return horarios.simular_reactivar(leido["crudos"], original, leido["protocolo"], entrada.get("lugar"))

    def respuesta_revision(plan):
        plan = {k: v for k, v in plan.items()
                if k not in ("esperados", "crudo_pausado", "crudo_borrado", "objetivo", "crudo_en_luz")}
        return jsonify(plan)  # sin bytes: alcanza con la huella_plan

    @app.post("/api/luces/<int:i>/horarios/pausar/revisar")
    def revisar_pausar(i):
        luz, fallo = luz_con_pausa(i)
        if fallo:
            return fallo
        with CANDADOS[luz.nombre]:
            r = preparar_pausa(luz, request.get_json(silent=True) or {}, "pausar")
        return respuesta_revision(r[1]) if isinstance(r, tuple) and len(r) == 3 else r

    @app.post("/api/luces/<int:i>/horarios/reactivar/revisar")
    def revisar_reactivar(i):
        luz, fallo = luz_con_pausa(i)
        if fallo:
            return fallo
        with CANDADOS[luz.nombre]:
            r = preparar_pausa(luz, request.get_json(silent=True) or {}, "reactivar")
        return respuesta_revision(r[1]) if isinstance(r, tuple) and len(r) == 3 else r

    def otros_cambios(plan):
        """Lo que cambia además del horario pedido (sin revisión previa, va en el aviso):
        horarios que flux_led corre de lugar y vencidos de una sola vez que borra."""
        corridos = [{"de": int(f["nota"].rsplit(" ", 1)[1]), "a": f["lugar"], "hora": f["despues"].get("hora")}
                    for f in plan.get("filas", []) if f["nota"].startswith("Viene del lugar")]
        borrados = [{"lugar": b["lugar"], "hora": (b.get("horario") or {}).get("hora")}
                    for b in plan.get("borrados", [])]
        return {"corridos": corridos, "borrados": borrados}

    def controlar_plan(plan, datos):
        # "directo": la pantalla no mostró una revisión (pausar y reactivar desde la fila).
        # Los mismos resguardos corren igual; si hay un bloqueo se devuelve cuál, para mostrarlo.
        if datos.get("directo"):
            if plan["bloqueos"]:
                return jsonify(error="No se hizo nada: la simulación encontró un bloqueo.",
                               bloqueos=plan["bloqueos"]), 409
            # flux_led borraría horarios de una sola vez ya vencidos: se pregunta antes.
            # La confirmación vale solo para esos mismos lugares (si cambió, se vuelve a preguntar).
            borrar = sorted(b["lugar"] for b in plan.get("borrados", []))
            if borrar and sorted(datos.get("acepta_borrar") or []) != borrar:
                return jsonify(error="Hace falta confirmar un borrado.",
                               confirmar_borrado=otros_cambios(plan)["borrados"]), 409
            return None
        if plan["bloqueos"]:
            return error("Ahora la revisión tiene bloqueos. No se escribió nada: revisá de nuevo.", 409)
        if plan["huella_plan"] != datos.get("huella_plan"):
            return error("El resultado cambió desde que lo revisaste. No se escribió nada: revisá de nuevo.", 409)
        return None

    # ---------- borrar un horario (Magic Home): el lugar queda vacío ----------
    # Los mismos resguardos que editar: releer y comparar la huella, simular con la función
    # de flux_led (construct_set_timers), comparar byte a byte los demás (bloquea si alguno
    # no queda idéntico), respaldo con la captura «antes», mandar una copia y verificar.

    def preparar_borrar(luz, datos):
        """Relee, compara la huella y simula. Devuelve (leido, plan, lugar) o una respuesta de
        error. Con el candado de la luz tomado."""
        try:
            lugar = int(datos.get("lugar"))
        except (TypeError, ValueError):
            return error("Lugar inválido", 400)
        try:
            leido = luz.leer_horarios()
        except Exception as e:
            return error(*texto_falla(e))
        if horarios.huella(leido["crudos"]) != datos.get("huella"):
            return error("Los horarios de la luz cambiaron desde la última lectura. "
                         "No se borró nada: leelos de nuevo.", 409)
        try:
            plan = horarios.simular_borrar(leido["crudos"], lugar, leido["protocolo"])
        except ValueError as e:
            return error(str(e), 400)
        return leido, plan, lugar

    @app.post("/api/luces/<int:i>/horarios/borrar/revisar")
    def revisar_borrar(i):
        # Solo simula (no escribe): qué se corre o se borra además, y si hay bloqueos
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return sin_horarios(luz)
        with CANDADOS[luz.nombre]:
            r = preparar_borrar(luz, request.get_json(silent=True) or {})
        return respuesta_revision(r[1]) if isinstance(r, tuple) and len(r) == 3 else r

    @app.post("/api/luces/<int:i>/horarios/borrar")
    def borrar_horario(i):
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return sin_horarios(luz)
        datos = request.get_json(silent=True) or {}
        with CANDADOS[luz.nombre]:
            r = preparar_borrar(luz, datos)
            if not (isinstance(r, tuple) and len(r) == 3):
                return r
            leido, plan, lugar = r
            # Tiene que dar lo mismo que se confirmó (huella_plan) y sin bloqueos
            fallo = controlar_plan(plan, datos)
            if fallo:
                return fallo
            return respaldar_mandar_verificar(
                luz, leido, plan, horarios.lista_de_respaldo(plan["objetivo"]), f"borrar lugar {lugar}",
                {"borrado": respaldos.a_hex([plan["crudo_borrado"]])[0]},
                al_terminar=lambda estado: {"borrado": plan["borrado"], **otros_cambios(plan)} if estado == "ok" else {})

    @app.post("/api/luces/<int:i>/horarios/pausar")
    def pausar_horario(i):
        luz, fallo = luz_con_pausa(i)
        if fallo:
            return fallo
        datos = request.get_json(silent=True) or {}
        with CANDADOS[luz.nombre]:
            r = preparar_pausa(luz, datos, "pausar")
            if not (isinstance(r, tuple) and len(r) == 3):
                return r
            leido, plan, _ = r
            fallo = controlar_plan(plan, datos)
            if fallo:
                return fallo
            lugar = int(datos["lugar"])
            anotado = {}
            extra = None
            una_vez = plan.get("una_vez")
            if una_vez:
                # Cuándo vuelve, en hora de la compu: el próximo disparo según el reloj de la
                # luz, corrido por la diferencia entre los dos relojes, más un minuto
                proximo = datetime.datetime.fromisoformat(una_vez["proximo"])
                hasta = datetime.datetime.now() + (proximo - leido["reloj"]) + datetime.timedelta(minutes=1)
                extra = {"tipo": "una_vez", "forma": una_vez["forma"], "proximo": una_vez["proximo"],
                         "proximo_texto": una_vez["texto"], "hasta_pc": hasta.isoformat(timespec="seconds"),
                         "huella_luz": None}
                if una_vez["forma"] == "B":
                    extra["crudo_en_luz"] = plan["crudo_en_luz"].hex().upper()
            # Cuántas copias idénticas del original quedan en la luz después de pausar
            # (casi siempre 0): para saber después si la pausa quedó de más
            extra = extra or {}
            extra["copias_en_luz"] = sum(1 for c in plan["esperados"] if bytes(c) == bytes(plan["crudo_pausado"]))

            def anotar(respaldo):
                # La copia queda en la app ANTES de quitarlo de la luz: nunca se pierde
                try:
                    anotado.update(pausados.agregar(ruta_pausados, "magic", luz.nombre,
                                                    plan["crudo_pausado"], lugar, respaldo, extra))
                except (OSError, pausados.PausadosIlegibles):
                    return error("No se pudo guardar el horario en la app. No se escribió nada en la luz "
                                 f"(el respaldo quedó guardado: {respaldo}).", 500)
                return None

            def al_terminar(estado):
                if estado == "sin-cambios":
                    # No llegó a la luz: sigue ahí, así que no queda como pausado
                    try:
                        pausados.quitar(ruta_pausados, anotado["id"])
                        return {"pausa_nota": "Como la luz no recibió el cambio, el horario sigue en la luz "
                                              "y no quedó pausado."}
                    except (OSError, pausados.PausadosIlegibles):
                        return {"pausa_nota": "La luz no recibió el cambio, pero no se pudo sacar de la lista de "
                                              "pausados: aparece en los dos lados. Reactivarlo no haría falta."}
                if estado == "ok":
                    hecho = {"pausado_id": anotado["id"], "pausado": plan["pausado"], **otros_cambios(plan),
                             "una_vez": una_vez and {"texto": una_vez["texto"], "forma": una_vez["forma"]}}
                    if una_vez:
                        # Para volver solo: la luz tiene que seguir así (la huella de lo verificado)
                        try:
                            pausados.actualizar(ruta_pausados, anotado["id"],
                                                {"huella_luz": horarios.huella(plan["esperados"])})
                        except (OSError, pausados.PausadosIlegibles):
                            hecho["pausa_nota"] = ("No se pudo anotar la verificación: no se va a reactivar "
                                                   "solo, tocá el interruptor para reactivarlo.")
                    return hecho
                return {"pausa_nota": "Quedó guardado en la app como pausado. Leé de nuevo para ver cómo quedó la luz."
                                      + (" No se va a reactivar solo." if una_vez else "")}

            motivo = f"solo esta vez lugar {lugar}" if una_vez else f"pausar lugar {lugar}"
            return respaldar_mandar_verificar(
                luz, leido, plan, horarios.lista_de_respaldo(plan["objetivo"]), motivo,
                {"pausado": respaldos.a_hex([plan["crudo_pausado"]])[0]},
                antes_de_mandar=anotar, al_terminar=al_terminar)

    @app.post("/api/luces/<int:i>/horarios/reactivar")
    def reactivar_horario(i):
        luz, fallo = luz_con_pausa(i)
        if fallo:
            return fallo
        datos = request.get_json(silent=True) or {}
        with CANDADOS[luz.nombre]:
            r = preparar_pausa(luz, datos, "reactivar")
            if not (isinstance(r, tuple) and len(r) == 3):
                return r
            leido, plan, entrada = r
            fallo = controlar_plan(plan, datos)
            if fallo:
                return fallo

            def al_terminar(estado):
                if estado != "ok":
                    return {"pausa_nota": "Sigue guardado en la app como pausado."}
                # Recién verificado en la luz se saca de pausados
                try:
                    pausados.quitar(ruta_pausados, entrada["id"])
                    return {"reactivado": plan["reactivado"], **otros_cambios(plan)}
                except (OSError, pausados.PausadosIlegibles):
                    return {"pausa_nota": "Se reactivó, pero no se pudo sacar de la lista de pausados: "
                                          "aparece en los dos lados. No lo reactives de nuevo."}

            return respaldar_mandar_verificar(
                luz, leido, plan, horarios.lista_de_respaldo(plan["objetivo"]), "reactivar",
                {"reactivado": entrada["crudo"]}, al_terminar=al_terminar)

    # ---------- "Solo esta vez": volver solo, si la app está abierta ----------
    # Solo si se cumplen las tres: la luz sigue como quedó al pausar (huella), la
    # simulación no tiene bloqueos y (forma A) hay lugar libre. Con respaldo antes de escribir.
    # Lo que venció con la app cerrada no se hace solo: se avisa y se pide el OK.

    # En el celular (volver_tarde) es distinto: Android despierta la app a esa hora, así que lo
    # atrasado también vuelve, y si la luz no se puede leer (fuera de casa, sin señal) queda
    # pendiente y se reintenta, en vez de anotarse como falla.

    AUTO = {"inicio": datetime.datetime.now()}
    CANDADO_VOLVER = threading.Lock()  # el que vigila y el que despierta Android, de a uno
    SIN_LEER = {}  # luz → cuándo no se pudo leer (para no insistir cada 30 segundos)

    def a_tiempo(cuando):
        return volver_tarde or cuando >= AUTO["inicio"]

    def se_puede_leer(luz, leer, candado):
        if not volver_tarde:
            return True
        clave = (luz.nombre, leer)
        if time.monotonic() - SIN_LEER.get(clave, float("-inf")) < 300:
            return False
        with candado:
            try:
                getattr(luz, leer)()
            except Exception:
                SIN_LEER[clave] = time.monotonic()
                return False
        SIN_LEER.pop(clave, None)
        return True

    def volver_pendientes():
        """Una pasada: reactiva todo lo que ya tenía que volver."""
        with CANDADO_VOLVER:
            for hacer in (reactivar_vencidos, reactivar_planes_vencidos, reactivar_horarios_nube_vencidos, reactivar_comidas):
                try:
                    hacer()
                except Exception:
                    pass  # nunca tira abajo el servidor; lo pendiente queda en su archivo

    def proxima_vuelta():
        """Cuándo tiene que volver solo el primero de los apagados «solo esta vez», o None."""
        fechas = []
        try:
            fechas += [e["hasta_pc"] for e in pausados.leer(ruta_pausados)[1]
                       if e.get("tipo") == "una_vez" and not e.get("auto_fallo") and e.get("huella_luz")]
        except (OSError, pausados.PausadosIlegibles):
            pass
        try:
            fechas += [e["vuelve"] for e in pausas_tuya.leer(ruta_pausas_tuya) if not e.get("fallo")]
        except (OSError, pausas_tuya.PausasIlegibles):
            pass
        return min(map(datetime.datetime.fromisoformat, fechas), default=None)

    app.volver_pendientes = volver_pendientes
    app.proxima_vuelta = proxima_vuelta

    def reactivar_vencidos(ahora=None):
        ahora = ahora or datetime.datetime.now()
        try:
            _, lista = pausados.leer(ruta_pausados)
        except (OSError, pausados.PausadosIlegibles):
            return []  # dañado: no se toca nada (la pantalla ya lo avisa)
        hechos = []
        for e in lista:
            if e.get("tipo") != "una_vez" or e.get("auto_fallo") or not e.get("huella_luz"):
                continue
            hasta = datetime.datetime.fromisoformat(e["hasta_pc"])
            if hasta > ahora or not a_tiempo(hasta):
                continue
            luz = POR_NOMBRE.get(e["luz"])
            if luz is None or not getattr(luz, "tiene_horarios", False):
                continue
            if not se_puede_leer(luz, "leer_horarios", CANDADOS[luz.nombre]):
                continue
            hechos.append((e["id"], reactivar_solo(luz, e)))
        return hechos

    def reactivar_solo(luz, e):
        def fallo(motivo):
            try:
                pausados.actualizar(ruta_pausados, e["id"], {"auto_fallo": motivo})
            except (OSError, pausados.PausadosIlegibles):
                pass
            return motivo

        with CANDADOS[luz.nombre]:
            try:
                leido = luz.leer_horarios()
            except Exception as ex:
                return fallo(f"No se pudo leer la luz ({texto_falla(ex)[0]})")
            if horarios.huella(leido["crudos"]) != e["huella_luz"]:
                return fallo("Los horarios de la luz cambiaron desde la pausa")
            plan = plan_reactivar(leido, e)
            if plan.get("sin_lugar"):
                return fallo("No hay lugar libre en la luz")
            if plan.get("no_esta"):
                return fallo("El horario ya no está en la luz como quedó al pausarlo")
            if plan["bloqueos"]:
                return fallo("La revisión tiene bloqueos")
            resultado = {}

            def al_terminar(estado):
                resultado["estado"] = estado
                if estado == "ok":
                    try:
                        pausados.quitar(ruta_pausados, e["id"])
                    except (OSError, pausados.PausadosIlegibles):
                        pass
                return {}

            with app.app_context():
                r = respaldar_mandar_verificar(luz, leido, plan, horarios.lista_de_respaldo(plan["objetivo"]),
                                               "reactivar solo", {"reactivado": e["crudo"]},
                                               al_terminar=al_terminar)
            if resultado.get("estado") == "ok":
                return "ok"
            if not resultado:
                return fallo("No se pudo guardar el respaldo")
            return fallo("No se pudo verificar que volviera")

    # ---------- planes de sueño y despertar de las Tuya (por la nube) ----------
    # Apagar, prender y editar: cada escritura toma el candado de la luz y, adentro,
    # relee de la nube, compara la huella con la que tenía la pantalla, arma el valor nuevo
    # cambiando solo los bytes de ese plan (planes_tuya controla que el resto quede
    # idéntico), guarda un respaldo con la captura «antes», manda una sola vez y relee para
    # verificar. Solo se avisa algo si hay un problema.

    DIAS_CORTOS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
    VOLVER = {}  # "Volver a como estaba" después de un problema: id → (luz, dato, valor de antes, huella)

    class Problema(Exception):
        def __init__(self, texto, codigo=502, **extra):
            super().__init__(texto)
            self.codigo, self.extra = codigo, extra

    def problema(p):
        return jsonify(error=str(p), **p.extra), p.codigo

    def bytes_de(estado, dato):
        codigo = planes_tuya.CODIGO[dato]
        return planes_tuya.a_bytes(estado[codigo])[0] if codigo in estado else None

    def texto_fecha(dt):
        return f"{DIAS_CORTOS[dt.weekday()]} {dt:%d/%m %H:%M}"

    def con_color(luz):
        """¿Sus horarios simples de la nube pueden llevar color? (falta confirmarlo en las reales)"""
        return bool(getattr(luz, "color_horarios", False))

    def con_tono(luz):
        """¿Se puede elegir el tono de sus planes?"""
        return planes_tuya.TONO_EDITABLE or bool(getattr(luz, "tono_planes", False))

    def vista_planes(luz, estado):
        """Filas de los planes y, en los apagados «solo esta vez», cuándo vuelven.
        Saca del archivo las pausas que ya no hacen falta (el plan está activo o ya no está)."""
        vista = planes_tuya.vista(estado)
        try:
            pausas = [e for e in pausas_tuya.leer(ruta_pausas_tuya) if e["luz"] == luz.nombre]
        except (OSError, pausas_tuya.PausasIlegibles) as e:
            return vista, (f"No se pudo leer pausas_tuya.json ({e}): no se muestra cuándo vuelven los planes "
                           "apagados solo esta vez, y la app no los reactiva.")
        sobrantes = []
        for e in pausas:
            bloque = vista.get(e["dato"])
            if not bloque or bloque.get("error"):
                continue
            numeros = planes_tuya.buscar_por_contenido(bytes_de(estado, e["dato"]), e["dato"], e["contenido"])
            apagados = [f for f in bloque["planes"] if f["n"] in numeros and f["activo"] is False]
            if not apagados:
                sobrantes.append(e["id"])
                continue
            vuelve = datetime.datetime.fromisoformat(e["vuelve"])
            if e.get("fallo"):
                auto, motivo = False, e["fallo"]
            elif not a_tiempo(vuelve):
                auto, motivo = False, "A esa hora la app estaba cerrada"
            elif len(apagados) > 1:
                auto, motivo = False, "Hay más de un plan igual"
            else:
                auto, motivo = True, ""
            for f in apagados:
                f["pausa"] = {"vuelve": texto_fecha(vuelve), "auto": auto, "motivo": motivo}
        if sobrantes:
            try:
                pausas_tuya.quitar(ruta_pausas_tuya, lambda e: e["id"] in sobrantes)
            except (OSError, pausas_tuya.PausasIlegibles):
                pass
        return vista, None

    def escribir_plan(luz, dato, huella, transformar, motivo, otro_largo=False):
        """Con el candado de la luz tomado. Devuelve el estado releído (o el leído, si no
        hizo falta escribir). Errores: Problema (con el texto para la pantalla)."""
        codigo = planes_tuya.CODIGO[dato]
        try:
            estado = luz.leer_estado_nube()
        except horarios_tuya.ErrorNube as e:
            raise Problema(f"No se pudieron leer los planes: {e} No se cambió nada.")
        except Exception:
            raise Problema("No se pudieron leer los planes. No se cambió nada.")
        antes = bytes_de(estado, dato)
        if antes is None:
            raise Problema("La nube no informó ese dato. No se cambió nada.")
        if huella is not None and planes_tuya.huella(antes) != huella:
            raise Problema("Los planes cambiaron desde que los leíste (por ejemplo en SmartLife). "
                           "No se cambió nada: se vuelven a leer.", 409)
        try:
            nuevo = transformar(antes)
        except planes_tuya.ErrorPlan as e:
            raise Problema(str(e), 400)
        if nuevo == antes:
            return estado
        # otro_largo: se agrega o se saca un plan (programaciones con fade)
        if (len(nuevo) != len(antes) and not otro_largo) or planes_tuya.planes(nuevo, *planes_tuya.FORMA[planes_tuya.DP[dato]]) is None:
            raise Problema("Error interno: el valor armado no encaja con el formato. No se cambió nada.", 500)
        try:
            respaldo = respaldos.guardar(luz.nombre, motivo, {
                "plataforma": "tuya", "dato": codigo,
                # Captura «antes»: los valores de los planes tal como vinieron de la nube
                "antes": {c: estado[c] for c in planes_tuya.DATOS.values() if c in estado},
                "esperado": base64.b64encode(nuevo).decode()}, carpeta=carpeta_respaldos)
        except OSError:
            raise Problema("No se pudo guardar el respaldo: no se cambió nada.", 500)
        incierto = False
        try:
            luz.mandar_dato_nube(codigo, nuevo)
        except horarios_tuya.ErrorNube as e:
            if e.tipo != "conexion":
                raise Problema(f"La nube no aceptó el cambio: {e} No cambió nada.")
            incierto = True
        except Exception:
            incierto = True
        leido = None
        for _ in range(3):  # la lámpara tarda en informar el valor nuevo
            time.sleep(espera_nube)
            try:
                estado_leido = luz.leer_estado_nube()
            except Exception:
                continue
            leido = bytes_de(estado_leido, dato)
            if leido == nuevo:
                return estado_leido
        id_volver = secrets.token_hex(6)
        VOLVER[id_volver] = (luz.nombre, dato, antes, planes_tuya.huella(leido) if leido is not None else None)
        if leido is None:
            texto = "Se mandó el cambio, pero no se pudo releer: no se sabe cómo quedó."
        elif leido == antes:
            texto = ("No se sabe si el cambio llegó: la luz sigue como estaba." if incierto
                     else "La nube aceptó el cambio, pero al releer la luz sigue como estaba.")
        else:
            texto = "Al releer, los planes no quedaron como se esperaba."
        raise Problema(texto + f" (Respaldo: {respaldo})", 502, volver=id_volver)

    def luz_con_planes(i):
        luz = buscar_luz(i)
        return luz if luz is not None and getattr(luz, "planes_nube", False) else None

    def respuesta_planes(luz, estado, nota=""):
        vista, aviso = vista_planes(luz, estado)
        return jsonify(planes=vista, planes_aviso=aviso, tono_editable=con_tono(luz), nota=nota)

    def pedido_plan(datos):
        dato, n, huella = datos.get("dato"), datos.get("n"), datos.get("huella")
        if dato not in planes_tuya.DP or not isinstance(n, int) or isinstance(n, bool) or not isinstance(huella, str):
            return None
        return dato, n, huella

    @app.post("/api/luces/<int:i>/planes/activo")
    def plan_activo(i):
        # Apagar (hasta que lo prendas, o solo esta vez) o prender un plan: solo el byte de activado
        luz = luz_con_planes(i)
        if luz is None:
            return error("Esa luz no tiene planes de sueño y despertar.", 404)
        datos = request.get_json(silent=True) or {}
        pedido, activo, solo = pedido_plan(datos), datos.get("activo"), datos.get("solo_esta_vez", False)
        if pedido is None or not isinstance(activo, bool) or not isinstance(solo, bool) or (activo and solo):
            return error("Pedido no válido.", 400)
        dato, n, huella = pedido
        info = {}

        def transformar(b):
            info["contenido"] = planes_tuya.contenido(b, dato, n)
            if solo:
                info["vuelve"] = planes_tuya.proxima_vuelta(b, dato, n, datetime.datetime.now())
                if info["vuelve"] is None:
                    raise planes_tuya.ErrorPlan("Este plan no tiene días: solo se puede apagar hasta que lo prendas.")
            return planes_tuya.con_activado(b, dato, n, activo)

        with CANDADOS_NUBE[luz.nombre]:
            try:
                estado = escribir_plan(luz, dato, huella, transformar, "prender plan" if activo else "apagar plan")
            except Problema as p:
                return problema(p)
            nota = ""
            mismo = lambda e: e["luz"] == luz.nombre and e["dato"] == dato and e["contenido"] == info["contenido"]
            try:
                if solo:
                    pausas_tuya.agregar(ruta_pausas_tuya, luz.nombre, dato, info["contenido"], info["vuelve"])
                else:
                    pausas_tuya.quitar(ruta_pausas_tuya, mismo)  # prendido, o apagado hasta que lo prendas
            except (OSError, pausas_tuya.PausasIlegibles):
                if solo:
                    nota = "Se apagó, pero no se pudo anotar cuándo vuelve: queda apagado hasta que lo prendas."
            return respuesta_planes(luz, estado, nota)

    @app.post("/api/luces/<int:i>/planes/guardar")
    def plan_guardar(i):
        # Guardar de la ventana del plan (es la confirmación): varios campos de un plan a la vez
        luz = luz_con_planes(i)
        if luz is None:
            return error("Esa luz no tiene planes de sueño y despertar.", 404)
        datos = request.get_json(silent=True) or {}
        pedido, cambios = pedido_plan(datos), datos.get("cambios")
        if pedido is None or not isinstance(cambios, dict):
            return error("Pedido no válido.", 400)
        dato, n, huella = pedido
        info = {}

        def transformar(b):
            info["antes"] = planes_tuya.contenido(b, dato, n)
            nuevo = planes_tuya.con_cambios(b, dato, n, cambios, con_tono(luz))
            info["despues"] = planes_tuya.contenido(nuevo, dato, n)
            info["vuelve"] = planes_tuya.proxima_vuelta(nuevo, dato, n, datetime.datetime.now())
            return nuevo

        with CANDADOS_NUBE[luz.nombre]:
            try:
                estado = escribir_plan(luz, dato, huella, transformar, "editar plan")
            except Problema as p:
                return problema(p)
            nota = ""
            if info.get("antes") and info["antes"] != info["despues"]:
                # Si estaba apagado solo esta vez, la pausa sigue con el plan nuevo y su próxima vuelta
                try:
                    for e in pausas_tuya.leer(ruta_pausas_tuya):
                        if e["luz"] == luz.nombre and e["dato"] == dato and e["contenido"] == info["antes"]:
                            pausas_tuya.actualizar(ruta_pausas_tuya, e["id"], {
                                "contenido": info["despues"], "fallo": None,
                                "vuelve": info["vuelve"].isoformat(timespec="seconds")})
                except (OSError, pausas_tuya.PausasIlegibles):
                    nota = "Se guardó, pero no se pudo actualizar cuándo vuelve: prendelo a mano."
            return respuesta_planes(luz, estado, nota)

    @app.post("/api/luces/<int:i>/planes/crear")
    def plan_crear(i):
        # Un horario con fade: un plan más, con el color de otro del mismo tipo. Los demás no se tocan
        luz = luz_con_planes(i)
        if luz is None:
            return error("Esa luz no puede hacer fade.", 404)
        datos = request.get_json(silent=True) or {}
        dato, huella, cambios = datos.get("dato"), datos.get("huella"), datos.get("cambios")
        if (dato not in planes_tuya.DP or not isinstance(huella, str) or not isinstance(cambios, dict)
                or not {"inicio", "dias", "transicion"} <= set(cambios)):
            return error("Pedido no válido.", 400)

        def transformar(b):
            nuevo = planes_tuya.con_plan_nuevo(b, dato, cambios, con_tono(luz))
            n = nuevo[planes_tuya.FORMA[planes_tuya.DP[dato]][0] - 1] - 1
            if planes_tuya.firma(nuevo, dato, n) in [planes_tuya.firma(b, dato, k) for k in range(n)]:
                raise planes_tuya.ErrorPlan("Ya hay un plan a esa hora, con esos días y ese fade.")
            return nuevo

        with CANDADOS_NUBE[luz.nombre]:
            try:
                return respuesta_planes(luz, escribir_plan(luz, dato, huella, transformar, "crear plan", otro_largo=True))
            except Problema as p:
                return problema(p)

    @app.post("/api/luces/<int:i>/planes/borrar")
    def plan_borrar(i):
        luz = luz_con_planes(i)
        if luz is None:
            return error("Esa luz no tiene planes de sueño y despertar.", 404)
        pedido = pedido_plan(request.get_json(silent=True) or {})
        if pedido is None:
            return error("Pedido no válido.", 400)
        dato, n, huella = pedido

        def transformar(b):
            if b[planes_tuya.FORMA[planes_tuya.DP[dato]][0] - 1] == 1:
                # Los nuevos copian el color de otro: sin ninguno no se podría volver a crear
                raise planes_tuya.ErrorPlan("Es el único de su tipo: apagalo, o borralo en SmartLife.")
            return planes_tuya.sin_plan(b, dato, n)

        with CANDADOS_NUBE[luz.nombre]:
            try:
                return respuesta_planes(luz, escribir_plan(luz, dato, huella, transformar, "borrar plan", otro_largo=True))
            except Problema as p:
                return problema(p)

    @app.post("/api/luces/<int:i>/planes/volver")
    def plan_volver(i):
        # Después de un problema: vuelve a escribir el valor de antes (con los mismos resguardos)
        luz = luz_con_planes(i)
        datos = request.get_json(silent=True) or {}
        guardado = VOLVER.get(datos.get("volver")) if isinstance(datos.get("volver"), str) else None
        if luz is None or guardado is None or guardado[0] != luz.nombre:
            return error("Ya no se puede volver desde acá: usá el respaldo.", 404)
        _, dato, antes, huella = guardado
        with CANDADOS_NUBE[luz.nombre]:
            try:
                estado = escribir_plan(luz, dato, huella, lambda b: antes, "volver plan", otro_largo=True)
            except Problema as p:
                return problema(p)
            VOLVER.pop(datos["volver"], None)
            return respuesta_planes(luz, estado)

    def reactivar_planes_vencidos(ahora=None):
        # Con la app abierta: reactiva los apagados «solo esta vez» cuya vuelta ya llegó.
        # Los que vencieron con la app cerrada quedan apagados (la fila lo dice).
        ahora = ahora or datetime.datetime.now()
        try:
            lista = pausas_tuya.leer(ruta_pausas_tuya)
        except (OSError, pausas_tuya.PausasIlegibles):
            return []
        hechos = []
        for e in lista:
            vuelve = datetime.datetime.fromisoformat(e["vuelve"])
            if e["dato"] in ("horario", "comida") or e.get("fallo") or vuelve > ahora or not a_tiempo(vuelve):
                continue
            luz = POR_NOMBRE.get(e["luz"])
            if luz is not None and getattr(luz, "planes_nube", False) \
                    and se_puede_leer(luz, "leer_estado_nube", CANDADOS_NUBE[luz.nombre]):
                hechos.append((e["id"], reactivar_plan(luz, e)))
        return hechos

    def reactivar_plan(luz, e):
        def transformar(b):
            # Se busca por contenido, no por número: si no está o hay dos iguales, no se toca nada
            numeros = planes_tuya.buscar_por_contenido(b, e["dato"], e["contenido"])
            if not numeros:
                raise planes_tuya.ErrorPlan("El plan ya no está como quedó al apagarlo")
            if len(numeros) > 1:
                raise planes_tuya.ErrorPlan("Hay más de un plan igual")
            return planes_tuya.con_activado(b, e["dato"], numeros[0], True)

        with CANDADOS_NUBE[luz.nombre]:
            try:
                escribir_plan(luz, e["dato"], None, transformar, "reactivar plan solo")
            except Problema as p:
                try:
                    pausas_tuya.actualizar(ruta_pausas_tuya, e["id"], {"fallo": str(p)})
                except (OSError, pausas_tuya.PausasIlegibles):
                    pass
                return str(p)
            try:
                pausas_tuya.quitar(ruta_pausas_tuya, lambda x: x["id"] == e["id"])
            except (OSError, pausas_tuya.PausasIlegibles):
                pass
            return "ok"

    app.reactivar_planes_vencidos = reactivar_planes_vencidos

    # ---------- horarios simples de las Tuya (por la nube) ----------
    # Prender, apagar (también «solo esta vez»), crear, editar y borrar. Igual que los planes:
    # cada escritura toma el candado de la luz y, adentro, relee de la nube, compara la
    # huella de la lista con la que tenía la pantalla, guarda un respaldo con la captura
    # «antes», manda cada pedido una sola vez y relee para verificar. Solo se toca el
    # horario elegido (por su lugar en la lista leída, que la huella garantiza), y nunca
    # «borrar todos» (nube_tuya lo bloquea). La pantalla nunca recibe IDs.

    VOLVER_H = {}  # id → (luz, lo que hay que hacer para volver)

    class Paso:
        """Un pedido a la nube y cómo saber, al releer, que quedó hecho."""

        def __init__(self, hacer, listo, volver=None, falla="", boton="Volver a como estaba"):
            self.hacer, self.listo, self.volver, self.falla, self.boton = hacer, listo, volver, falla, boton

    def por_id(lista, timer_id):
        return next((h for h in (lista or []) if horarios_tuya.id_de(h) == timer_id), None)

    def pasos_estado(luz, timer_id, activo):
        return [Paso(lambda: luz.estado_horario_nube(timer_id, activo),
                     lambda l: (por_id(l, timer_id) or {}).get("enable") is activo,
                     volver=lambda l: {"tipo": "estado", "timer_id": timer_id, "activo": not activo},
                     falla="La nube aceptó el cambio, pero al releer el horario sigue como estaba.")]

    def pasos_editar(luz, cuerpo, apagar_despues, volver):
        timer_id = cuerpo["timer_id"]
        pasos = [Paso(lambda: luz.editar_horario_nube(cuerpo),
                      lambda l: horarios_tuya.coincide(por_id(l, timer_id), cuerpo),
                      volver=lambda l: volver,
                      falla="Al releer, el horario no quedó como se guardó.")]
        if apagar_despues:  # editar lo reactiva (prueba real): si estaba apagado, se vuelve a apagar
            pasos.append(Paso(lambda: luz.estado_horario_nube(timer_id, False),
                              lambda l: (por_id(l, timer_id) or {}).get("enable") is False,
                              volver=lambda l: {"tipo": "estado", "timer_id": timer_id, "activo": False},
                              falla="Se guardó, pero quedó prendido (al editar, la nube lo reactiva) y no se pudo "
                                    "volver a apagarlo.", boton="Apagarlo"))
        return pasos

    def pasos_borrar(luz, timer_id):
        return [Paso(lambda: luz.borrar_horario_nube(timer_id), lambda l: por_id(l, timer_id) is None,
                     falla="La nube aceptó el borrado, pero al releer el horario sigue ahí.")]

    def pasos_crear(luz, cuerpo, ids_antes):
        def nuevos(l):
            return [h for h in (l or []) if horarios_tuya.id_de(h) not in ids_antes]

        def volver(l):
            hechos = [h for h in nuevos(l) if horarios_tuya.coincide(h, cuerpo)]
            return {"tipo": "borrar", "timer_id": horarios_tuya.id_de(hechos[0])} if len(hechos) == 1 else None

        return [Paso(lambda: luz.crear_horario_nube(cuerpo),
                     lambda l: len(nuevos(l)) == 1 and horarios_tuya.coincide(nuevos(l)[0], cuerpo),
                     volver=volver, boton="Borrarlo",
                     falla="Al releer, el horario nuevo no aparece como se creó.")]

    def lista_nube(luz):
        try:
            return horarios_tuya.lista_de_horarios(luz.leer_horarios_nube())
        except horarios_tuya.ErrorNube as e:
            raise Problema(f"No se pudieron leer los horarios: {e} No se cambió nada.")
        except Exception:
            raise Problema("No se pudieron leer los horarios. No se cambió nada.")

    def texto_rechazo(e):
        if horarios_tuya.nombre_rechazado(e):
            return ("La nube no aceptó el nombre de este horario (error 40004001): editalo en SmartLife.")
        return f"La nube no aceptó el cambio: {e}"

    def escribir_horario_nube(luz, huella, armar, motivo):
        """Con el candado de la luz tomado. armar(lista) → pasos ([] = no hay nada que cambiar).
        Devuelve la lista releída. Errores: Problema (con el texto para la pantalla)."""
        lista = lista_nube(luz)
        if huella is not None and horarios_tuya.huella(lista) != huella:
            raise Problema("Los horarios cambiaron desde que los leíste (por ejemplo en SmartLife). "
                           "No se cambió nada: se vuelven a leer.", 409)
        try:
            pasos = armar(lista)
        except horarios_tuya.ErrorHorario as e:
            raise Problema(str(e), 400)
        if not pasos:
            return lista
        try:
            # Captura «antes»: la lista como vino de la nube (con los IDs de los horarios,
            # sin claves ni el ID de la luz). respaldos_horarios/ está en el .gitignore
            respaldo = respaldos.guardar(luz.nombre, motivo, {"plataforma": "tuya", "tipo": "horarios simples",
                                                              "antes": lista}, carpeta=carpeta_respaldos)
        except OSError:
            raise Problema("No se pudo guardar el respaldo: no se cambió nada.", 500)

        def fallar(paso, actual, texto):
            volver = paso.volver(actual) if paso.volver else None
            extra = {}
            if volver:
                id_volver = secrets.token_hex(6)
                VOLVER_H[id_volver] = (luz.nombre, volver)
                extra = {"volver": id_volver, "texto_volver": paso.boton}
            raise Problema(f"{texto} (Respaldo: {respaldo})", 502, **extra)

        for k, paso in enumerate(pasos):
            incierto = False
            try:
                paso.hacer()
            except horarios_tuya.ErrorNube as e:
                if e.tipo != "conexion":
                    if k == 0:
                        raise Problema(texto_rechazo(e) + " No cambió nada.")
                    fallar(paso, lista, texto_rechazo(e))
                incierto = True
            except Exception:
                incierto = True
            leida = None
            for _ in range(3):  # la nube tarda un poco en mostrar el cambio
                time.sleep(espera_nube)
                try:
                    leida = horarios_tuya.lista_de_horarios(luz.leer_horarios_nube())
                except Exception:
                    continue
                if paso.listo(leida):
                    break
            else:
                if leida is None:
                    fallar(paso, lista, "Se mandó el cambio, pero no se pudo releer: no se sabe cómo quedó.")
                fallar(paso, leida, "No se sabe si el cambio llegó: el horario sigue como estaba." if incierto
                       else paso.falla)
            lista = leida
        return lista

    def vista_horarios_nube(luz, lista):
        """Filas para la pantalla y, en los apagados «solo esta vez», cuándo vuelven. Saca del
        archivo las pausas que ya no hacen falta (el horario está prendido o ya no está)."""
        filas = horarios_tuya.filas(lista, datetime.datetime.now(), con_color(luz))
        try:
            pausas = [e for e in pausas_tuya.leer(ruta_pausas_tuya) if e["luz"] == luz.nombre and e["dato"] == "horario"]
        except (OSError, pausas_tuya.PausasIlegibles) as e:
            return filas, (f"No se pudo leer pausas_tuya.json ({e}): no se muestra cuándo vuelven los horarios "
                           "apagados solo esta vez, y la app no los reactiva.")
        sobrantes = []
        for e in pausas:
            iguales = [f for f in filas if horarios_tuya.contenido(lista[f["n"]]) == e["contenido"]]
            apagados = [f for f in iguales if f["activo"] is False]
            if not apagados:
                sobrantes.append(e["id"])
                continue
            vuelve = datetime.datetime.fromisoformat(e["vuelve"])
            if e.get("fallo"):
                auto, motivo = False, e["fallo"]
            elif not a_tiempo(vuelve):
                auto, motivo = False, "A esa hora la app estaba cerrada"
            elif len(iguales) > 1:
                auto, motivo = False, "Hay más de un horario igual"
            else:
                auto, motivo = True, ""
            for f in apagados:
                f["pausa"] = {"vuelve": texto_fecha(vuelve), "auto": auto, "motivo": motivo}
        if sobrantes:
            try:
                pausas_tuya.quitar(ruta_pausas_tuya, lambda e: e["id"] in sobrantes)
            except (OSError, pausas_tuya.PausasIlegibles):
                pass
        return filas, None

    ZONA_CASA = {}

    def zona_de(luz, lista):
        """La zona horaria de la luz. Sin ningún horario todavía, la de los horarios de las otras Tuya."""
        if lista:
            return horarios_tuya.zona(lista)
        for otra in LUCES if not ZONA_CASA else []:
            if otra.nombre == luz.nombre or not getattr(otra, "horarios_nube", False):
                continue
            try:
                z = horarios_tuya.zona(horarios_tuya.lista_de_horarios(otra.leer_horarios_nube()))
            except Exception:
                continue
            if z:
                ZONA_CASA["zona"] = z
                break
        return ZONA_CASA.get("zona")

    def datos_horarios_nube(luz, lista):
        filas, aviso = vista_horarios_nube(luz, lista)
        return {"horarios": filas, "huella_horarios": horarios_tuya.huella(lista),
                "puede_crear": zona_de(luz, lista) is not None, "horarios_aviso": aviso,
                "color_editable": con_color(luz)}

    def luz_con_horarios_nube(i):
        luz = buscar_luz(i)
        return luz if luz is not None and getattr(luz, "horarios_nube", False) else None

    def pedido_horario(datos, n_opcional=False):
        n, huella = datos.get("n"), datos.get("huella")
        if not isinstance(huella, str):
            return None
        if n is None and n_opcional:
            return n, huella
        if not isinstance(n, int) or isinstance(n, bool):
            return None
        return n, huella

    @app.post("/api/luces/<int:i>/horarios-nube/activo")
    def horario_nube_activo(i):
        # Prender, o apagar (hasta que lo prendas, o solo esta vez): PUT .../state, nada más
        luz = luz_con_horarios_nube(i)
        if luz is None:
            return error("Esa luz no tiene horarios en la nube.", 404)
        datos = request.get_json(silent=True) or {}
        pedido, activo, solo = pedido_horario(datos), datos.get("activo"), datos.get("solo_esta_vez", False)
        if pedido is None or not isinstance(activo, bool) or not isinstance(solo, bool) or (activo and solo):
            return error("Pedido no válido.", 400)
        n, huella = pedido
        info = {}

        def armar(lista):
            h = horarios_tuya.buscar(lista, n)
            info["contenido"] = horarios_tuya.contenido(h)
            if solo:
                info["vuelve"] = horarios_tuya.proxima_vuelta(h, datetime.datetime.now())
                if info["vuelve"] is None:
                    raise horarios_tuya.ErrorHorario("Es de una sola vez: solo se puede apagar hasta que lo prendas.")
            if h.get("enable") is activo:
                return []
            return pasos_estado(luz, horarios_tuya.id_de(h), activo)

        with CANDADOS_NUBE[luz.nombre]:
            try:
                lista = escribir_horario_nube(luz, huella, armar, "prender horario" if activo else "apagar horario")
            except Problema as p:
                return problema(p)
            nota = ""
            mismo = lambda e: e["luz"] == luz.nombre and e["dato"] == "horario" and e["contenido"] == info["contenido"]
            try:
                if solo:
                    pausas_tuya.agregar(ruta_pausas_tuya, luz.nombre, "horario", info["contenido"], info["vuelve"])
                else:
                    pausas_tuya.quitar(ruta_pausas_tuya, mismo)  # prendido, o apagado hasta que lo prendas
            except (OSError, pausas_tuya.PausasIlegibles):
                if solo:
                    nota = "Se apagó, pero no se pudo anotar cuándo vuelve: queda apagado hasta que lo prendas."
            return jsonify(nota=nota, **datos_horarios_nube(luz, lista))

    @app.post("/api/luces/<int:i>/horarios-nube/guardar")
    def horario_nube_guardar(i):
        # Crear (n = null) o editar (hora, días, prender o apagar). Guardar es la confirmación.
        luz = luz_con_horarios_nube(i)
        if luz is None:
            return error("Esa luz no tiene horarios en la nube.", 404)
        datos = request.get_json(silent=True) or {}
        pedido = pedido_horario(datos, n_opcional=True)
        if pedido is None:
            return error("Pedido no válido.", 400)
        n, huella = pedido
        info = {}

        def armar(lista):
            ahora = datetime.datetime.now()
            if n is None:
                cuerpo = horarios_tuya.cuerpo_nuevo(datos, zona_de(luz, lista), ahora, con_color(luz))
                return pasos_crear(luz, cuerpo, {horarios_tuya.id_de(h) for h in lista})
            h = horarios_tuya.buscar(lista, n)
            cuerpo = horarios_tuya.cuerpo_editado(h, datos, horarios_tuya.zona(lista), ahora, con_color(luz))
            if horarios_tuya.coincide(h, cuerpo):
                return []  # no cambió nada
            despues = dict(h, **{k: v for k, v in cuerpo.items() if k != "timer_id"})
            info.update(antes=horarios_tuya.contenido(h), despues=horarios_tuya.contenido(despues),
                        vuelve=horarios_tuya.proxima_vuelta(despues, ahora))
            volver = {"tipo": "editar", "cuerpo": horarios_tuya.cuerpo_de(h), "apagar": h.get("enable") is False}
            return pasos_editar(luz, cuerpo, h.get("enable") is False, volver)

        with CANDADOS_NUBE[luz.nombre]:
            try:
                lista = escribir_horario_nube(luz, huella, armar, "crear horario" if n is None else "editar horario")
            except Problema as p:
                return problema(p)
            nota = ""
            if info.get("antes") and info["antes"] != info["despues"]:
                # Si estaba apagado solo esta vez, la pausa sigue con el horario nuevo y su próxima vuelta
                try:
                    for e in pausas_tuya.leer(ruta_pausas_tuya):
                        if e["luz"] == luz.nombre and e["dato"] == "horario" and e["contenido"] == info["antes"]:
                            if info["vuelve"] is None:  # ahora es de una sola vez: apagado hasta que lo prendas
                                pausas_tuya.quitar(ruta_pausas_tuya, lambda x, i=e["id"]: x["id"] == i)
                            else:
                                pausas_tuya.actualizar(ruta_pausas_tuya, e["id"], {
                                    "contenido": info["despues"], "fallo": None,
                                    "vuelve": info["vuelve"].isoformat(timespec="seconds")})
                except (OSError, pausas_tuya.PausasIlegibles):
                    nota = "Se guardó, pero no se pudo actualizar cuándo vuelve: prendelo a mano."
            return jsonify(nota=nota, **datos_horarios_nube(luz, lista))

    @app.post("/api/luces/<int:i>/horarios-nube/borrar")
    def horario_nube_borrar(i):
        # Borra UN horario (la confirmación está en la pantalla). Sin «volver»: no se recupera.
        luz = luz_con_horarios_nube(i)
        if luz is None:
            return error("Esa luz no tiene horarios en la nube.", 404)
        pedido = pedido_horario(request.get_json(silent=True) or {})
        if pedido is None:
            return error("Pedido no válido.", 400)
        n, huella = pedido
        with CANDADOS_NUBE[luz.nombre]:
            try:
                lista = escribir_horario_nube(
                    luz, huella, lambda l: pasos_borrar(luz, horarios_tuya.id_de(horarios_tuya.buscar(l, n))),
                    "borrar horario")
            except Problema as p:
                return problema(p)
            return jsonify(nota="", **datos_horarios_nube(luz, lista))  # vista_horarios_nube limpia su pausa

    def armar_volver(luz, accion):
        """Los pasos para deshacer lo que quedó a medias."""
        def armar(lista):
            timer_id = accion.get("timer_id") or accion["cuerpo"]["timer_id"]
            h = por_id(lista, timer_id)
            if h is None:
                raise horarios_tuya.ErrorHorario("Ese horario ya no está. No se cambió nada.")
            if accion["tipo"] == "estado":
                return [] if h.get("enable") is accion["activo"] else pasos_estado(luz, timer_id, accion["activo"])
            if accion["tipo"] == "borrar":
                return pasos_borrar(luz, timer_id)
            pasos = [] if horarios_tuya.coincide(h, accion["cuerpo"]) else pasos_editar(luz, accion["cuerpo"], False, None)
            if accion.get("apagar"):
                pasos += pasos_estado(luz, timer_id, False)
            return pasos
        return armar

    @app.post("/api/luces/<int:i>/horarios-nube/volver")
    def horario_nube_volver(i):
        # Después de un problema: deshace lo que se pudo hacer (con los mismos resguardos)
        luz = luz_con_horarios_nube(i)
        datos = request.get_json(silent=True) or {}
        guardado = VOLVER_H.get(datos.get("volver")) if isinstance(datos.get("volver"), str) else None
        if luz is None or guardado is None or guardado[0] != luz.nombre:
            return error("Ya no se puede volver desde acá: usá el respaldo.", 404)
        with CANDADOS_NUBE[luz.nombre]:
            try:
                lista = escribir_horario_nube(luz, None, armar_volver(luz, guardado[1]), "volver horario")
            except Problema as p:
                return problema(p)
            VOLVER_H.pop(datos["volver"], None)
            return jsonify(nota="", **datos_horarios_nube(luz, lista))

    def reactivar_horarios_nube_vencidos(ahora=None):
        # Con la app abierta: prende los apagados «solo esta vez» cuya vuelta ya llegó.
        # Los que vencieron con la app cerrada quedan apagados (la fila lo dice).
        ahora = ahora or datetime.datetime.now()
        try:
            lista = pausas_tuya.leer(ruta_pausas_tuya)
        except (OSError, pausas_tuya.PausasIlegibles):
            return []
        hechos = []
        for e in lista:
            if e["dato"] != "horario" or e.get("fallo"):
                continue
            vuelve = datetime.datetime.fromisoformat(e["vuelve"])
            if vuelve > ahora or not a_tiempo(vuelve):
                continue
            luz = POR_NOMBRE.get(e["luz"])
            if luz is not None and getattr(luz, "horarios_nube", False) \
                    and se_puede_leer(luz, "leer_horarios_nube", CANDADOS_NUBE[luz.nombre]):
                hechos.append((e["id"], reactivar_horario_nube(luz, e)))
        return hechos

    def reactivar_horario_nube(luz, e):
        def armar(lista):
            # Se busca por contenido, no por lugar ni ID: si no está o hay dos iguales, no se toca nada
            iguales = [h for h in lista if horarios_tuya.contenido(h) == e["contenido"]]
            if not iguales:
                raise horarios_tuya.ErrorHorario("El horario ya no está como quedó al apagarlo")
            if len(iguales) > 1:
                raise horarios_tuya.ErrorHorario("Hay más de un horario igual")
            h = iguales[0]
            return [] if h.get("enable") is True else pasos_estado(luz, horarios_tuya.id_de(h), True)

        with CANDADOS_NUBE[luz.nombre]:
            try:
                escribir_horario_nube(luz, None, armar, "reactivar horario solo")
            except Problema as p:
                try:
                    pausas_tuya.actualizar(ruta_pausas_tuya, e["id"], {"fallo": str(p)})
                except (OSError, pausas_tuya.PausasIlegibles):
                    pass
                return str(p)
            try:
                pausas_tuya.quitar(ruta_pausas_tuya, lambda x: x["id"] == e["id"])
            except (OSError, pausas_tuya.PausasIlegibles):
                pass
            return "ok"

    app.reactivar_horarios_nube_vencidos = reactivar_horarios_nube_vencidos

    # ---------- programaciones de varias luces ----------
    # Un mismo horario simple en varias luces. Cada luz lo guarda y lo ejecuta sola; acá se
    # anota qué horario puso la app en cada una (programaciones.json). «Revisar» lee todas las
    # luces sin escribir; «guardar» escribe de a una, con los mismos resguardos que un horario
    # suelto: candado, releer, comparar huella, respaldo, mandar una vez y verificar. Si una
    # falla, las demás siguen: queda anotado qué falta, y se puede reintentar o deshacer.

    CANDADO_PROG = threading.Lock()  # una programación por vez
    DESHACER_P = {}  # id → qué se hizo en cada luz (se pierde al cerrar la app)

    class NoSePuede(Exception):
        """Algo frena esta luz (el texto es para la pantalla). No se escribió nada en ella."""

    def tipo_prog(luz):
        if getattr(luz, "horarios_nube", False):
            return "tuya"
        return "magic" if getattr(luz, "tiene_horarios", False) else None

    def planear_magic(luz, leido, pieza, deseo, otras, lugar_elegido):
        """Qué hacer en una Magic Home ya leída. deseo None = sacar el horario. No escribe."""
        crudos, protocolo = [bytes(c) for c in leido["crudos"]], leido["protocolo"]
        propios = [bytes.fromhex(c) for c in (pieza or {}).get("contenidos", [])]
        lugar = next((k for k, c in enumerate(crudos, 1) if c in propios), None)
        p = {"huella": horarios.huella(crudos), "leido": leido, "contenido": None, "plan": None, "pisa": None,
             "elegir": None, "desfase": horarios.reloj(leido["reloj"], datetime.datetime.now())}
        if propios:
            # Si está pausado en la app, volvería solo aunque acá se cambie o se saque
            try:
                pausadas = pausados.de_luz(ruta_pausados, luz.nombre)[1]
            except (OSError, pausados.PausadosIlegibles):
                raise NoSePuede("No se pudo leer qué horarios están apagados en la app.")
            if any(bytes.fromhex(e["crudo"]) in propios for e in pausadas):
                raise NoSePuede("Su horario está apagado en la app: prendelo primero en el bloque de la luz.")
        if deseo is None:
            if lugar is None:
                return {**p, "hace": "nada", "nota": "Su horario ya no estaba en la luz."}
            p.update(hace="sacar", plan=horarios.simular_borrar(crudos, lugar, protocolo))
            p["copia"] = lambda: horarios.lista_de_respaldo(p["plan"]["objetivo"])
        else:
            nuevo = horarios.validar_nuevo(
                {"hora": int(deseo["hora"][:2]), "minuto": int(deseo["hora"][3:]), "dias": deseo["dias"],
                 "accion": "apagar" if not deseo["prender"] else "color" if "color" in deseo else "como_estaba",
                 "color": deseo.get("color"), "brillo": deseo.get("brillo")}, False)
            crudo = bytes(horarios.armar_timer(nuevo, protocolo.timer_len).toBytes())
            p["contenido"] = crudo.hex().upper()
            if (crudos[lugar - 1] == crudo if lugar else crudo in crudos and p["contenido"] not in otras):
                return {**p, "hace": "nada", "nota": "" if lugar else "Ya tenía un horario igual: se usa ese."}
            p["hace"] = "cambiar" if lugar else "crear"
            if lugar is None:
                lugar = next((k for k, c in enumerate(crudos, 1) if horarios.es_vacio_limpio(c)), None)
            if lugar is None:
                # Sin lugar libre: se elige cuál reemplazar (nunca uno de otra programación)
                p["elegir"] = [horarios.interpretar(c, k) for k, c in enumerate(crudos, 1)
                               if c.hex().upper() not in otras]
                if not p["elegir"]:
                    raise NoSePuede("No hay lugar libre: los 6 son de otras programaciones.")
                if lugar_elegido not in [h["lugar"] for h in p["elegir"]]:
                    return p  # falta elegir
                lugar = lugar_elegido
                p["pisa"] = horarios.interpretar(crudos[lugar - 1], lugar)
            p["plan"] = horarios.simular(crudos, lugar, nuevo, protocolo)
            p["copia"] = lambda: horarios.lista_para_enviar(crudos, lugar, nuevo, protocolo.timer_len)
            if not p["plan"]["bloqueos"] and crudo not in p["plan"]["esperados"]:
                raise NoSePuede("El horario no quedaría como se pidió.")
        if p["plan"]["bloqueos"]:
            b = p["plan"]["bloqueos"][0]
            raise NoSePuede((f"Lugar {b['lugar']}: " if b.get("lugar") else "") + b["motivo"] + ".")
        return p

    def planear_tuya(luz, lista, pieza, deseo, otras):
        """Qué hacer en una Tuya con la lista ya leída (como planear_magic). No escribe."""
        ahora = datetime.datetime.now()
        propios = (pieza or {}).get("contenidos", [])
        h = next((x for x in lista if horarios_tuya.contenido(x) in propios), None)
        if h is not None:
            horarios_tuya.buscar(lista, lista.index(h))  # ErrorHorario si la nube no dio su ID
        p = {"huella": horarios_tuya.huella(lista), "contenido": None, "pasos": [], "antes": h, "cuerpo": None,
             "ids": {horarios_tuya.id_de(x) for x in lista}, "plan": None, "pisa": None, "elegir": None}
        if deseo is None:
            if h is None:
                return {**p, "hace": "nada", "nota": "Su horario ya no estaba en la luz."}
            return {**p, "hace": "sacar", "pasos": pasos_borrar(luz, horarios_tuya.id_de(h))}
        zona = zona_de(luz, lista)
        if h is None:
            cuerpo = horarios_tuya.cuerpo_nuevo(deseo, zona, ahora, con_color(luz))
            igual = next((x for x in lista if x.get("enable") is True and horarios_tuya.id_de(x)
                          and horarios_tuya.coincide(x, cuerpo) and horarios_tuya.contenido(x) not in otras), None)
            if igual is not None:
                return {**p, "hace": "nada", "contenido": horarios_tuya.contenido(igual),
                        "nota": "Ya tenía un horario igual: se usa ese."}
            return {**p, "hace": "crear", "cuerpo": cuerpo, "contenido": horarios_tuya.contenido(cuerpo),
                    "pasos": pasos_crear(luz, cuerpo, p["ids"])}
        cuerpo = horarios_tuya.cuerpo_editado(h, deseo, zona, ahora, con_color(luz))
        p.update(cuerpo=cuerpo, contenido=horarios_tuya.contenido({**h, **cuerpo}))
        if not horarios_tuya.coincide(h, cuerpo):  # editar también lo deja activo
            return {**p, "hace": "cambiar", "pasos": pasos_editar(luz, cuerpo, False, None)}
        if h.get("enable") is not True:
            return {**p, "hace": "cambiar", "nota": "Estaba apagado: queda activo.",
                    "pasos": pasos_estado(luz, horarios_tuya.id_de(h), True)}
        return {**p, "hace": "nada"}

    def planear_plan(luz, estado, medio, pieza, deseo, otras):
        """Fade: qué hacer con los planes de sueño o despertar ya leídos. No escribe."""
        b = bytes_de(estado, medio)
        if b is None or planes_tuya.planes(b, *planes_tuya.FORMA[planes_tuya.DP[medio]]) is None:
            raise NoSePuede("La nube no informó sus planes, o no se entienden.")
        cuantos = b[planes_tuya.FORMA[planes_tuya.DP[medio]][0] - 1]
        firmas = [planes_tuya.firma(b, medio, n) for n in range(cuantos)]
        propios = (pieza or {}).get("contenidos", [])
        n = next((k for k, f in enumerate(firmas) if f in propios), None)
        p = {"huella": planes_tuya.huella(b), "contenido": None, "plan": None, "pisa": None, "elegir": None,
             "antes": b, "nuevo": b}
        if deseo is None:
            if n is None:
                return {**p, "hace": "nada", "nota": "Su plan ya no estaba en la luz."}
            return {**p, "hace": "sacar", "nuevo": planes_tuya.sin_plan(b, medio, n)}
        if n is None:
            nuevo = planes_tuya.con_plan_nuevo(b, medio, deseo, con_tono(luz))
            p["contenido"] = planes_tuya.firma(nuevo, medio, cuantos)
            igual = next((k for k, f in enumerate(firmas) if f == p["contenido"] and f not in otras
                          and planes_tuya.planes(b, *planes_tuya.FORMA[planes_tuya.DP[medio]])[k]["activado"] == 1), None)
            if igual is not None:
                return {**p, "hace": "nada", "nota": "Ya tenía un plan igual: se usa ese."}
            return {**p, "hace": "crear", "nuevo": nuevo}
        nuevo = planes_tuya.con_activado(planes_tuya.con_cambios(b, medio, n, deseo, con_tono(luz)), medio, n, True)
        return {**p, "hace": "nada" if nuevo == b else "cambiar", "nuevo": nuevo,
                "contenido": planes_tuya.firma(nuevo, medio, n)}

    def candado_prog(luz):
        return (CANDADOS_NUBE if tipo_prog(luz) == "tuya" else CANDADOS)[luz.nombre]

    def planear(luz, medio, pieza, deseo, otras, lugar):
        """Lee la luz (con su candado tomado) y planea. Cualquier problema: NoSePuede."""
        try:
            if medio != "horario":
                return planear_plan(luz, luz.leer_estado_nube(), medio, pieza, deseo, otras)
            if tipo_prog(luz) == "magic":
                return planear_magic(luz, luz.leer_horarios(), pieza, deseo, otras, lugar)
            return planear_tuya(luz, lista_nube(luz), pieza, deseo, otras)
        except NoSePuede:
            raise
        except (Problema, ValueError, horarios_tuya.ErrorNube) as e:  # ErrorHorario y ErrorPlan son ValueError
            raise NoSePuede(str(e))
        except Exception as e:
            raise NoSePuede(texto_falla(e)[0] + ".")

    def puede_color(luz, fade):
        return con_tono(luz) if fade else tipo_prog(luz) == "magic" or con_color(luz)

    def pedido_prog(datos):
        """(lista guardada, entrada o None, pedido o None si se borra, luces que participan)."""
        try:
            lista = programaciones.leer(ruta_programaciones)
        except (OSError, programaciones.ProgramacionesIlegibles) as e:
            raise Problema(f"No se pudo leer programaciones.json ({e}). No se cambió nada.", 500)
        entrada = programaciones.buscar(lista, datos.get("id")) if datos.get("id") else None
        if datos.get("id") and entrada is None:
            raise Problema("Esa programación ya no está.", 404)
        if datos.get("borrar") is True:
            if entrada is None:
                raise Problema("Falta decir qué programación borrar.", 400)
            return lista, entrada, None, []
        try:
            pedido = programaciones.validar_pedido(datos)
        except ValueError as e:
            raise Problema(str(e), 400)
        nombres_p = datos.get("luces")
        if not isinstance(nombres_p, list) or not nombres_p or not all(isinstance(n, str) for n in nombres_p):
            raise Problema("Elegí al menos una luz.", 400)
        for n in nombres_p:
            if n not in POR_NOMBRE or tipo_prog(POR_NOMBRE[n]) is None:
                raise Problema(f"«{n}» no tiene horarios que se puedan programar.", 400)
        for n in pedido["fades"]:
            if n not in nombres_p or not getattr(POR_NOMBRE[n], "planes_nube", False):
                raise Problema(f"«{n}» no puede hacer fade.", 400)
        for n in pedido["colores"]:
            if n not in nombres_p or not puede_color(POR_NOMBRE[n], n in pedido["fades"]):
                raise Problema(f"En «{n}» todavía no se puede elegir el color.", 400)
        return lista, entrada, pedido, nombres_p

    def tareas_prog(lista, entrada, pedido, nombres_p):
        """[(clave, luz, medio, pieza o None, deseo o None, contenidos de otras)]: primero lo que hay
        que escribir y después lo que se saca (si cambia el fade, la misma luz está en los dos)."""
        piezas = {programaciones.clave(p["luz"], p["medio"]): p for p in (entrada or {}).get("piezas", [])}
        id_ = entrada["id"] if entrada else None
        quiere = programaciones.deseos(pedido, [luz.nombre for luz in LUCES if luz.nombre in nombres_p]) if pedido else {}
        tareas = [(c, POR_NOMBRE[n], medio, piezas.get(c), q, programaciones.reclamados(lista, n, medio, id_))
                  for c, (n, medio, q) in quiere.items()]
        # Las que se sacan; si nunca se llegó a mandar nada a esa luz, no hay nada que sacar
        return tareas + [(c, POR_NOMBRE[p["luz"]], p["medio"], p, None, set()) for c, p in piezas.items()
                         if c not in quiere and p["luz"] in POR_NOMBRE and p["contenidos"]]

    def lugar_de(datos, nombre):
        lugares = datos.get("lugares")
        lugar = lugares.get(nombre) if isinstance(lugares, dict) else None
        return lugar if isinstance(lugar, int) and not isinstance(lugar, bool) else None

    def publica_prog(e):
        # Nunca los contenidos: alcanza con el estado de cada luz
        return {"id": e["id"], "hora": e["hora"], "dias": e["dias"], "prender": e["prender"], "fades": e["fades"],
                "colores": e["colores"], "apagados": e["apagados"],
                "texto_dias": horarios.texto_dias(sum(bit for (bit, _, _), on in zip(horarios.DIAS, e["dias"]) if on)),
                "luces": [{"nombre": p["luz"], "estado": p["estado"]} for p in e["piezas"]]}

    def lista_publica_prog():
        try:
            lista, aviso = programaciones.leer(ruta_programaciones), None
        except (OSError, programaciones.ProgramacionesIlegibles) as e:
            lista, aviso = [], f"No se pudo leer programaciones.json ({e}). El archivo no se tocó."
        return {"programaciones": sorted((publica_prog(e) for e in lista), key=lambda e: e["hora"]), "aviso": aviso}

    @app.get("/api/programaciones")
    def ver_programaciones():
        return jsonify(habilitada=True, luces=[{"nombre": luz.nombre, "tipo": tipo_prog(luz),
                                                "fade": bool(getattr(luz, "planes_nube", False)),
                                                "color": puede_color(luz, False), "color_fade": puede_color(luz, True)}
                                               for luz in LUCES if tipo_prog(luz)], **lista_publica_prog())

    @app.post("/api/programaciones/revisar")
    def revisar_programacion():
        # Lee todas las luces a la vez (cada una con su candado). No escribe nada.
        datos = request.get_json(silent=True) or {}
        try:
            tareas = tareas_prog(*pedido_prog(datos))
        except Problema as p:
            return problema(p)

        def revisar(tarea):
            clave, luz, medio, pieza, deseo, otras = tarea
            r = {"clave": clave, "luz": luz.nombre, "sacar": deseo is None, "error": None}
            try:
                with candado_prog(luz):
                    p = planear(luz, medio, pieza, deseo, otras, lugar_de(datos, luz.nombre))
            except NoSePuede as e:
                return {**r, "error": str(e)}
            r.update(hace=p["hace"], nota=p.get("nota", ""), huella=p["huella"], pisa=p["pisa"], elegir=p["elegir"],
                     desfase=p.get("desfase"), huella_plan=(p["plan"] or {}).get("huella_plan"),
                     **(otros_cambios(p["plan"]) if p["plan"] else {"corridos": [], "borrados": []}))
            return r

        with ThreadPoolExecutor(max_workers=max(1, len(tareas))) as ex:
            return jsonify(luces=list(ex.map(revisar, tareas)))

    def escribir_magic(luz, p, motivo):
        """Manda el plan de una Magic Home. "" si quedó verificado, o qué pasó."""
        r = respaldar_mandar_verificar(luz, p["leido"], p["plan"], p["copia"](), motivo, {},
                                       antes_de_mandar=lambda _: p.update(mandado=True))
        d = (r[0] if isinstance(r, tuple) else r).get_json()
        if isinstance(r, tuple):
            return d["error"]
        return {"ok": "", "sin-cambios": "La luz no recibió el cambio: sigue como estaba.",
                "distinto": "La luz quedó distinta de lo que se mandó.",
                "sin-verificar": "Se mandó, pero no se pudo releer: no se sabe cómo quedó."}[d["estado"]]

    def con_marca(pasos, p):
        """Anota en p cuándo empezó a mandarse algo (antes de eso, la luz seguro sigue igual)."""
        if pasos:
            hacer = pasos[0].hacer

            def primero():
                p["mandado"] = True
                hacer()
            pasos[0].hacer = primero
        return pasos

    def escribir_pieza(luz, medio, pieza, deseo, otras, lugar, visto):
        """Escribe una luz (con su candado tomado). Devuelve (texto de la falla o "", plan o None)."""
        if not isinstance(visto, dict) or not isinstance(visto.get("huella"), str):
            return "No se pudo revisar: no se escribió nada.", None
        try:
            p = planear(luz, medio, pieza, deseo, otras, lugar)
        except NoSePuede as e:
            return f"{e} No se escribió nada.", None
        p["mandado"] = False
        if p["huella"] != visto["huella"]:
            return "Sus horarios cambiaron desde que se revisó. No se escribió nada.", None
        if p["elegir"] is not None and p["plan"] is None:
            return "Falta elegir qué horario reemplazar. No se escribió nada.", None
        if p["plan"] and p["plan"]["huella_plan"] != visto.get("huella_plan"):
            return "El resultado cambió desde que se revisó. No se escribió nada.", None
        if p["hace"] == "nada":
            return "", p
        motivo = f"programacion {p['hace']}"
        if tipo_prog(luz) == "magic":
            return escribir_magic(luz, p, motivo), p
        if medio != "horario":
            def transformar(_):
                p["mandado"] = True
                return p["nuevo"]
            try:
                escribir_plan(luz, medio, visto["huella"], transformar, motivo, otro_largo=True)
            except Problema as e:
                return str(e), p
            return "", p
        try:
            lista = escribir_horario_nube(luz, visto["huella"], lambda _: con_marca(p["pasos"], p), motivo)
        except Problema as e:
            return str(e), p
        if p["cuerpo"]:  # el contenido, tal como lo devolvió la nube
            id_ = p["cuerpo"].get("timer_id")
            h = next((x for x in lista if horarios_tuya.coincide(x, p["cuerpo"])
                      and (horarios_tuya.id_de(x) == id_ if id_ else horarios_tuya.id_de(x) not in p["ids"])), None)
            if h is not None:
                p["contenido"] = horarios_tuya.contenido(h)
        return "", p

    @app.post("/api/programaciones/guardar")
    def guardar_programacion():
        # Escribe de a una luz. "vistos": lo que devolvió la revisión de cada una.
        datos = request.get_json(silent=True) or {}
        vistos = datos.get("vistos") if isinstance(datos.get("vistos"), dict) else {}
        with CANDADO_PROG:
            try:
                lista, entrada, pedido, nombres_p = pedido_prog(datos)
                tareas = tareas_prog(lista, entrada, pedido, nombres_p)
            except Problema as p:
                return problema(p)
            previa = copy.deepcopy(entrada)
            nueva = copy.deepcopy(entrada) if entrada else programaciones.nueva(pedido)
            if pedido:
                nueva.update(pedido)
            # Antes de escribir se anota qué falta: si la app se corta a mitad, se puede seguir
            piezas = {clave: {"luz": luz.nombre, "tipo": tipo_prog(luz), "medio": medio,
                              "contenidos": list((pieza or {}).get("contenidos", [])),
                              "estado": "falta" if deseo else "sacar"} for clave, luz, medio, pieza, deseo, _ in tareas}

            def anotar():
                nueva["piezas"] = list(piezas.values())
                programaciones.guardar(ruta_programaciones, nueva)

            try:
                anotar()  # (sin piezas, saca la programación del archivo)
            except (OSError, programaciones.ProgramacionesIlegibles):
                return error("No se pudo guardar programaciones.json: no se escribió nada en las luces.", 500)
            resultados, hechos, sin_anotar = [], [], False
            fallaron = set()
            for clave, luz, medio, pieza, deseo, otras in tareas:
                with candado_prog(luz):
                    try:
                        if deseo is None and luz.nombre in fallaron:
                            falla, p = "No se sacó su horario anterior, porque el nuevo falló.", None
                        else:
                            falla, p = escribir_pieza(luz, medio, pieza, deseo, otras, lugar_de(datos, luz.nombre),
                                                      vistos.get(clave))
                    except Exception:
                        falla, p = "Error inesperado: revisá los horarios de esta luz.", None
                if falla:
                    fallaron.add(luz.nombre)
                q = piezas[clave]
                if not falla and deseo is None:
                    del piezas[clave]
                elif not falla:
                    q.update(contenidos=[p["contenido"]], estado="ok")
                elif p and p.get("mandado") and p["contenido"] and p["contenido"] not in q["contenidos"]:
                    q["contenidos"].append(p["contenido"])  # no se sabe cuál de los dos quedó
                if p and p.get("mandado"):
                    hechos.append((luz.nombre, medio, p))
                resultados.append({"luz": luz.nombre, "ok": not falla, "texto": falla, "nota": (p or {}).get("nota", "")})
                try:
                    anotar()
                except (OSError, programaciones.ProgramacionesIlegibles):
                    sin_anotar = True
            id_deshacer = None
            if hechos and any(not r["ok"] for r in resultados):
                id_deshacer = secrets.token_hex(6)
                DESHACER_P[id_deshacer] = {"previa": previa, "nueva": copy.deepcopy(nueva), "hechos": hechos}
            nota = "No se pudo actualizar programaciones.json: revisá los horarios de cada luz." if sin_anotar else ""
            return jsonify(id=nueva["id"], resultados=resultados, deshacer=id_deshacer, nota=nota, **lista_publica_prog())

    def deshacer_magic(luz, p):
        antes = [bytes(c) for c in p["leido"]["crudos"]]
        leido = luz.leer_horarios()
        crudos = [bytes(c) for c in leido["crudos"]]
        if crudos == antes:
            return ""  # el cambio nunca llegó
        if crudos != p["plan"]["esperados"]:
            return "Sus horarios cambiaron después: no se tocó."
        plan = horarios.simular_restaurar(crudos, antes, leido["protocolo"])
        if plan["bloqueos"]:
            return f"No se pudo volver atrás: {plan['bloqueos'][0]['motivo'].lower()}."
        return escribir_magic(luz, {"leido": leido, "plan": plan, "copia": lambda: horarios.lista_de_respaldo(antes)},
                              "deshacer programacion")

    def deshacer_tuya(luz, p):
        antes, cuerpo = p["antes"], p["cuerpo"]
        motivo = "deshacer programacion"

        def armar(lista):
            if p["hace"] == "crear":
                nuevos = [h for h in lista if horarios_tuya.id_de(h) not in p["ids"] and horarios_tuya.coincide(h, cuerpo)]
                if len(nuevos) > 1:
                    raise horarios_tuya.ErrorHorario("Hay más de un horario igual: no se tocó.")
                return pasos_borrar(luz, horarios_tuya.id_de(nuevos[0])) if nuevos else []
            id_, viejo = horarios_tuya.id_de(antes), horarios_tuya.cuerpo_de(antes)
            h = por_id(lista, id_)
            apagado = antes.get("enable") is False
            if p["hace"] == "sacar":
                if h is not None:
                    return []  # nunca se borró
                viejo.pop("timer_id")
                return pasos_crear(luz, viejo, {horarios_tuya.id_de(x) for x in lista})
            if h is None or not (horarios_tuya.coincide(h, cuerpo) or horarios_tuya.coincide(h, viejo)):
                raise horarios_tuya.ErrorHorario("Su horario cambió después: no se tocó.")
            if not horarios_tuya.coincide(h, viejo):
                return pasos_editar(luz, viejo, apagado, None)
            return pasos_estado(luz, id_, not apagado) if h.get("enable") is apagado else []

        previos = {horarios_tuya.id_de(h) for h in lista_nube(luz)}
        lista = escribir_horario_nube(luz, None, armar, motivo)
        if p["hace"] == "sacar" and antes.get("enable") is False:
            # Crear lo deja activo: si estaba apagado, se vuelve a apagar
            for h in lista:
                if horarios_tuya.id_de(h) not in previos:
                    escribir_horario_nube(luz, None, lambda _, i=horarios_tuya.id_de(h): pasos_estado(luz, i, False), motivo)
        return ""

    def deshacer_plan(luz, medio, p):
        b = bytes_de(luz.leer_estado_nube(), medio)
        if b == p["antes"]:
            return ""
        if b != p["nuevo"]:
            return "Sus planes cambiaron después: no se tocó."
        escribir_plan(luz, medio, planes_tuya.huella(b), lambda _: p["antes"], "deshacer programacion", otro_largo=True)
        return ""

    @app.post("/api/programaciones/deshacer")
    def deshacer_programacion():
        # Después de una falla: vuelve cada luz a como estaba antes de guardar. Solo toca las
        # que siguen como las dejó la app.
        datos = request.get_json(silent=True) or {}
        clave = datos.get("deshacer") if isinstance(datos.get("deshacer"), str) else ""
        with CANDADO_PROG:
            d = DESHACER_P.pop(clave, None)
            if d is None:
                return error("Ya no se puede deshacer desde acá: están los respaldos de cada luz.", 404)
            previa, nueva = d["previa"], d["nueva"]
            resultados, quedan = [], {}
            for nombre, medio, p in reversed(d["hechos"]):
                luz = POR_NOMBRE[nombre]
                with candado_prog(luz):
                    try:
                        if medio != "horario":
                            falla = deshacer_plan(luz, medio, p)
                        else:
                            falla = (deshacer_magic if tipo_prog(luz) == "magic" else deshacer_tuya)(luz, p)
                    except (Problema, ValueError) as e:
                        falla = str(e)
                    except Exception as e:
                        falla = texto_falla(e)[0] + "."
                resultados.append({"luz": nombre, "ok": not falla, "texto": falla, "nota": ""})
                if falla:
                    quedan[(nombre, medio)] = [c for c in [p["contenido"]] if c]
            # Lo que se anota: la programación de antes, con lo que no se pudo volver atrás
            final = copy.deepcopy(previa) if previa else {**copy.deepcopy(nueva), "piezas": []}
            en_previa = {(x["luz"], x["medio"]): x for x in final["piezas"]}
            for (nombre, medio), contenidos in quedan.items():
                if (nombre, medio) in en_previa:
                    q = en_previa[(nombre, medio)]
                    q["estado"] = "falta"
                    q["contenidos"] += [c for c in contenidos if c not in q["contenidos"]]
                elif contenidos:
                    final["piezas"].append({"luz": nombre, "tipo": tipo_prog(POR_NOMBRE[nombre]),
                                            "medio": medio, "contenidos": contenidos, "estado": "sacar"})
            nota = ""
            try:
                programaciones.guardar(ruta_programaciones, final)
            except (OSError, programaciones.ProgramacionesIlegibles):
                nota = "No se pudo actualizar programaciones.json: revisá los horarios de cada luz."
            return jsonify(resultados=resultados, nota=nota, **lista_publica_prog())

    @app.get("/api/horarios/pausados-vencidos")
    def pausados_vencidos():
        # Al abrir la app: solo lee el archivo de pausados, no consulta ninguna luz
        cantidad = 0
        for luz in LUCES:
            if getattr(luz, "tiene_horarios", False) and not getattr(luz, "pausa_en_luz", False):
                try:
                    _, lista = pausados.de_luz(ruta_pausados, luz.nombre)
                except (OSError, pausados.PausadosIlegibles):
                    continue
                cantidad += sum(1 for e in lista if vista_pausado(e).get("deberia_estar_activo"))
        return jsonify(cantidad=cantidad)

    app.reactivar_vencidos = reactivar_vencidos
    app.estado_auto = AUTO

    if auto_reactivar:
        def vigilar():
            while not CERRADA.wait(30):
                volver_pendientes()

        threading.Thread(target=vigilar, daemon=True, name="reactivar-solo").start()

    @app.post("/api/luces/<int:i>/reloj")
    def poner_en_hora(i):
        # Pone el reloj de la luz con la hora de la compu (la página ya pidió confirmación).
        # No toca los horarios: siguen guardados y se disparan según la hora nueva.
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return error("Esta luz no tiene reloj", 404)
        try:
            with CANDADOS[luz.nombre]:
                nuevo = luz.poner_en_hora()
        except Exception as e:
            return error(*texto_falla(e))
        return jsonify(reloj=horarios.reloj(nuevo, datetime.datetime.now()))

    # ---------- comedero ----------
    # Va por la nube y es aparte de las luces: ni grupos, ni moods, ni Deshacer

    comedero = modulo_comedero.Servidor(modulo_comedero.ComederoDemo() if demo else modulo_comedero.Comedero(nube_tuya))
    app.comedero = comedero

    @app.get("/api/comedero")
    def ver_comedero():
        """{comedero: la vista o null}. Sin claves de la nube, null: no hay tarjeta."""
        try:
            return jsonify(comedero=comedero.leer())
        except horarios_tuya.ErrorNube as e:
            if e.tipo == "config":
                return jsonify(comedero=None)
            return error(str(e), 502)

    @app.post("/api/comedero/dar")
    def dar_de_comer():
        datos = request.get_json(silent=True) or {}
        try:
            return jsonify(antes=comedero.dar(datos.get("porciones")))
        except ValueError as e:
            return error(str(e), 400)
        except modulo_comedero.NoSeMando as e:
            return error(f"No se le dio de comer. {e}", 409)
        except modulo_comedero.NoSeSabe as e:
            return error(str(e), 504)

    # Comidas programadas: horarios de la nube, con los mismos resguardos que los de las luces
    # (huella, respaldo, un pedido por vez y sin reintentar, relectura)
    CANDADO_COMIDAS = threading.Lock()

    # «Solo esta vez»: se apaga y la app la prende un minuto después de esa hora. A diferencia de
    # las luces, lo atrasado se prende igual y lo que falla se reintenta: si no, no come.
    # En pausas_tuya.json, con dato «comida». Una vez prendida, la pausa se saca al releer; si
    # se salteó alguna comida, queda con «aviso» hasta que se lea.
    LUZ_COMIDAS = "(comedero)"
    ESPERA_COMIDAS = {"desde": float("-inf")}

    def pausas_comidas():
        return [e for e in pausas_tuya.leer(ruta_pausas_tuya) if e["dato"] == "comida"]

    def datos_comidas(lista, recien_escrita=False):
        """Con el candado tomado: saca las pausas que ya no hacen falta."""
        ahora, avisos = datetime.datetime.now(), []
        filas = modulo_comedero.comidas(lista, ahora)
        try:
            for e in pausas_comidas():
                if e.get("aviso"):
                    avisos.append(e["aviso"])
                    continue
                apagada = next((f for f in filas if f["activo"] is False and "pausa" not in f
                                and horarios_tuya.contenido(lista[f["n"]]) == e["contenido"]), None)
                if apagada:
                    vuelve = datetime.datetime.fromisoformat(e["vuelve"])
                    apagada["pausa"] = {"vuelve": texto_fecha(vuelve), "motivo": e.get("fallo") or "",
                                        "falta": max(0, int((vuelve - ahora).total_seconds()))}
                elif lista or recien_escrita:  # una lista vacía puede ser una respuesta rara de la nube
                    pausas_tuya.quitar(ruta_pausas_tuya, lambda x, i=e["id"]: x["id"] == i)
        except (OSError, pausas_tuya.PausasIlegibles) as e:
            avisos.append(f"No se pudo leer pausas_tuya.json ({e}): las comidas apagadas solo esta vez no vuelven solas.")
        return {"comidas": filas, "avisos": avisos, "huella": horarios_tuya.huella(lista),
                "puede_crear": horarios_tuya.zona(lista) is not None}

    def reactivar_comidas(ahora=None):
        ahora = ahora or datetime.datetime.now()
        try:
            tocan = [e for e in pausas_comidas()
                     if not e.get("fallo") and datetime.datetime.fromisoformat(e["vuelve"]) <= ahora]
        except (OSError, pausas_tuya.PausasIlegibles):
            return
        if not tocan or time.monotonic() - ESPERA_COMIDAS["desde"] < 300:
            return
        with CANDADO_COMIDAS:
            for e in tocan:
                info = {}

                def armar(lista):
                    if not lista:
                        raise Problema("La nube no informó las comidas.")
                    iguales = [k for k, h in enumerate(lista) if horarios_tuya.contenido(h) == e["contenido"]]
                    if not iguales or any(lista[k].get("enable") is True for k in iguales):
                        return []  # la cambiaron o ya está prendida
                    modulo_comedero.controlar_prender(lista, iguales[0], ahora)
                    info["comida"] = lista[iguales[0]]
                    return pasos_estado(comedero.comedero, horarios_tuya.id_de(lista[iguales[0]]), True)

                try:
                    try:
                        escribir_horario_nube(comedero.comedero, None, armar, "reactivar comida sola")
                        cambios = {}
                        if info:
                            siguiente = horarios_tuya.proxima_vuelta(info["comida"], datetime.datetime.fromisoformat(e["vuelve"]))
                            if siguiente is not None and siguiente <= ahora:
                                cambios = {"fallo": "listo", "aviso": f"La comida de las {info['comida'].get('time')} siguió apagada "
                                           "más de una vez y recién ahora se volvió a prender: revisá si comió."}
                    except Problema as p:
                        if p.codigo != 400:
                            raise
                        cambios = {"fallo": str(p)}
                    if cambios:
                        pausas_tuya.actualizar(ruta_pausas_tuya, e["id"], cambios)
                    else:
                        pausas_tuya.quitar(ruta_pausas_tuya, lambda x: x["id"] == e["id"])
                except Exception:  # sin internet, por ejemplo: sigue pendiente y se reintenta
                    ESPERA_COMIDAS["desde"] = time.monotonic()
                    return

    app.reactivar_comidas = reactivar_comidas

    def escribir_comidas(huella, armar, motivo, al_terminar=None):
        aparato = comedero.comedero
        with CANDADO_COMIDAS:
            try:
                if not aparato.nombre:
                    return error("No hay un comedero en la cuenta.", 404)
                lista = escribir_horario_nube(aparato, huella, armar, motivo)
                if al_terminar:
                    try:
                        al_terminar()
                    except (OSError, pausas_tuya.PausasIlegibles):
                        pass  # datos_comidas lo avisa
                return jsonify(**datos_comidas(lista, recien_escrita=True))
            except Problema as p:
                return problema(p)
            except horarios_tuya.ErrorNube as e:
                return error(f"{e} No se cambió nada.", 502)

    @app.get("/api/comedero/comidas")
    def ver_comidas():
        with CANDADO_COMIDAS:  # nunca en medio de un cambio
            try:
                return jsonify(**datos_comidas(lista_nube(comedero.comedero)))
            except Problema as p:
                return problema(p)

    @app.post("/api/comedero/comidas/enterado")
    def enterado_comidas():
        try:
            pausas_tuya.quitar(ruta_pausas_tuya, lambda e: e["dato"] == "comida" and bool(e.get("aviso")))
        except (OSError, pausas_tuya.PausasIlegibles):
            return error("No se pudo guardar.", 500)
        return jsonify(ok=True)

    @app.post("/api/comedero/comidas/guardar")
    def guardar_comida():
        # Crear (n = null) o editar (hora, días y porciones)
        datos = request.get_json(silent=True) or {}
        pedido = pedido_horario(datos, n_opcional=True)
        if pedido is None:
            return error("Pedido no válido.", 400)
        n, huella = pedido
        aparato, info = comedero.comedero, {}

        def armar(lista):
            cuerpo = modulo_comedero.cuerpo_comida(lista, datos, datetime.datetime.now(), n)
            if n is None:
                return pasos_crear(aparato, cuerpo, {horarios_tuya.id_de(h) for h in lista})
            h = horarios_tuya.buscar(lista, n)
            if horarios_tuya.coincide(h, cuerpo):
                return []
            apagada = h.get("enable") is False
            despues = dict(h, **{k: v for k, v in cuerpo.items() if k != "timer_id"})
            info.update(antes=horarios_tuya.contenido(h), despues=horarios_tuya.contenido(despues),
                        vuelve=horarios_tuya.proxima_vuelta(despues, datetime.datetime.now()))
            return pasos_editar(aparato, cuerpo, apagada,
                                {"tipo": "editar", "cuerpo": horarios_tuya.cuerpo_de(h), "apagar": apagada})

        def seguir_pausa():
            # Si estaba apagada solo esta vez, la pausa sigue con la comida cambiada
            for e in pausas_comidas() if info else []:
                if e["contenido"] == info["antes"] and not e.get("aviso"):
                    pausas_tuya.actualizar(ruta_pausas_tuya, e["id"], {
                        "contenido": info["despues"], "fallo": None, "vuelve": info["vuelve"].isoformat(timespec="seconds")})

        return escribir_comidas(huella, armar, "crear comida" if n is None else "editar comida", seguir_pausa)

    @app.post("/api/comedero/comidas/activo")
    def activar_comida():
        datos = request.get_json(silent=True) or {}
        pedido, activo, solo = pedido_horario(datos), datos.get("activo"), datos.get("solo_esta_vez", False)
        if pedido is None or not isinstance(activo, bool) or not isinstance(solo, bool) or (activo and solo):
            return error("Pedido no válido.", 400)
        n, huella = pedido

        def armar(lista):
            h = horarios_tuya.buscar(lista, n)
            if h.get("enable") is activo:
                return []
            if solo:
                vuelve = horarios_tuya.proxima_vuelta(h, datetime.datetime.now())
                if vuelve is None:
                    raise horarios_tuya.ErrorHorario("Es de una sola vez: solo se puede apagar hasta que la prendas.")
                # Se anota antes de apagar: si algo se corta en el medio, igual vuelve
                try:
                    pausas_tuya.agregar(ruta_pausas_tuya, LUZ_COMIDAS, "comida", horarios_tuya.contenido(h), vuelve)
                except (OSError, pausas_tuya.PausasIlegibles):
                    raise horarios_tuya.ErrorHorario("No se pudo anotar cuándo vuelve: no se apagó.")
            if activo:
                modulo_comedero.controlar_prender(lista, n, datetime.datetime.now())
            return pasos_estado(comedero.comedero, horarios_tuya.id_de(h), activo)

        return escribir_comidas(huella, armar, "prender comida" if activo else "apagar comida")

    @app.post("/api/comedero/comidas/borrar")
    def borrar_comida():
        pedido = pedido_horario(request.get_json(silent=True) or {})
        if pedido is None:
            return error("Pedido no válido.", 400)
        n, huella = pedido
        return escribir_comidas(huella, lambda l: pasos_borrar(comedero.comedero, horarios_tuya.id_de(horarios_tuya.buscar(l, n))),
                                "borrar comida")

    @app.post("/api/comedero/comidas/volver")
    def volver_comida():
        cual = (request.get_json(silent=True) or {}).get("volver")
        guardado = VOLVER_H.get(cual) if isinstance(cual, str) else None
        if guardado is None or guardado[0] != comedero.comedero.nombre:
            return error("Ya no se puede volver desde acá: revisá las comidas.", 404)
        VOLVER_H.pop(cual, None)
        return escribir_comidas(None, armar_volver(comedero.comedero, guardado[1]), "volver comida")

    # ---------- grupos ----------

    @app.get("/api/grupos")
    def lista_grupos():
        with CANDADO_GRUPOS:
            return jsonify(grupos=grupos.lista, aviso=grupos.aviso)

    def cambiar_grupos(funcion):
        datos = request.get_json(silent=True) or {}
        with CANDADO_GRUPOS:
            try:
                funcion(datos)
            except LookupError:
                return error("Grupo desconocido", 404)
            except ValueError as e:
                return error(str(e), 400)
            except OSError:
                return error("No se pudo guardar grupos.json", 500)
            return jsonify(grupos=grupos.lista)

    def exigir_grupo(nombre):
        if grupos.buscar(nombre) is None:
            raise LookupError()

    @app.post("/api/grupos/crear")
    def crear_grupo():
        return cambiar_grupos(lambda d: grupos.crear(str(d.get("nombre", "")), list(d.get("luces") or [])))

    @app.post("/api/grupos/editar")
    def editar_grupo():
        def editar(d):
            exigir_grupo(d.get("actual"))
            grupos.editar(d["actual"], str(d.get("nombre", "")), list(d.get("luces") or []))
        return cambiar_grupos(editar)

    @app.post("/api/grupos/borrar")
    def borrar_grupo():
        def borrar(d):
            exigir_grupo(d.get("nombre"))
            grupos.borrar(d["nombre"])
        return cambiar_grupos(borrar)

    @app.post("/api/grupos/accion")
    def accion_de_grupo():
        datos = request.get_json(silent=True) or {}
        with CANDADO_GRUPOS:
            grupo = grupos.buscar(datos.get("nombre"))
            nombres_grupo = list(grupo["luces"]) if grupo else None
        if nombres_grupo is None:
            return error("Grupo desconocido", 404)
        accion = datos.get("accion")
        if accion not in ("encender", "apagar", "brillo", "color"):
            return error("Orden desconocida", 400)
        luces = [POR_NOMBRE[n] for n in nombres_grupo if n in POR_NOMBRE]
        desconocidas = [n for n in nombres_grupo if n not in POR_NOMBRE]
        try:
            # Se valida una vez; cada luz arma su orden con el mismo valor
            if accion == "brillo":
                valor = entero(datos, 1, 100)
            elif accion == "color":
                valor = rgb(datos)
                luces = [luz for luz in luces if getattr(luz, "tiene_color", True)]  # las solo blancas quedan como están
        except ValueError as e:
            return error(str(e), 400)

        def orden(luz):
            with CANDADOS[luz.nombre]:
                if accion == "encender":
                    luz.encender()
                elif accion == "apagar":
                    luz.apagar()
                elif accion == "brillo":
                    luz.brillo(valor)
                else:
                    luz.color_al_brillo(*valor)

        fallas, salteadas = accion_grupo(luces, orden, necesita_color=accion == "color")
        return jsonify(fallas=fallas, salteadas=salteadas, desconocidas=desconocidas)

    # ---------- moods ----------
    # moods.json usa un formato común (ver luces_lib.validar_estado). No toca estado_luces.json.

    def mood_publico(m):
        # "faltan": luces que el mood nombra pero ya no existen (se aplica igual con las demás)
        return {"nombre": m["nombre"], "luces": m["luces"],
                "faltan": [n for n in m["luces"] if n not in POR_NOMBRE]}

    def lista_moods():
        return [mood_publico(m) for m in moods.lista]

    @app.get("/api/moods")
    def ver_moods():
        with CANDADO_MOODS:
            return jsonify(moods=lista_moods(), aviso=moods.aviso)

    @app.get("/api/moods/lectura")
    def lectura_para_mood():
        # Lee todas las luces a la vez para el diálogo "Guardar mood"
        return jsonify([
            {"nombre": luz.nombre, "estado": estado, "texto": texto}
            for luz, estado, texto in leer_para_mood(ENVUELTAS)
        ])

    def cambiar_moods(funcion):
        datos = request.get_json(silent=True) or {}
        with CANDADO_MOODS:
            try:
                funcion(datos)
            except LookupError:
                return error("Mood desconocido", 404)
            except ValueError as e:
                return error(str(e), 400)
            except OSError:
                return error("No se pudo guardar moods.json", 500)
            return jsonify(moods=lista_moods())

    def exigir_mood(nombre):
        if moods.buscar(nombre) is None:
            raise LookupError()

    @app.post("/api/moods/crear")
    def crear_mood():
        def crear(d):
            luces = d.get("luces")
            if not isinstance(luces, dict):
                raise ValueError("Elegí al menos una luz")
            # La página manda los estados que leyó: se revisan antes de guardarlos
            for nombre, estado in luces.items():
                if nombre not in POR_NOMBRE:
                    raise ValueError(f"No existe la luz {nombre}")
                try:
                    luces_lib.validar_estado(estado, bool(getattr(POR_NOMBRE[nombre], "blanco", False)))
                except ValueError as e:
                    raise ValueError(f"{nombre}: {e}")
            moods.crear(str(d.get("nombre", "")), luces)
        return cambiar_moods(crear)

    @app.post("/api/moods/renombrar")
    def renombrar_mood():
        def renombrar(d):
            exigir_mood(d.get("actual"))
            moods.renombrar(d["actual"], str(d.get("nombre", "")))
        return cambiar_moods(renombrar)

    @app.post("/api/moods/borrar")
    def borrar_mood():
        def borrar(d):
            exigir_mood(d.get("nombre"))
            moods.borrar(d["nombre"])
        return cambiar_moods(borrar)

    @app.post("/api/moods/ordenar")
    def ordenar_moods():
        return cambiar_moods(lambda d: moods.ordenar(limpio(d.get("nombres"))))

    @app.post("/api/moods/pista")
    def pista_moods():
        # ¿Es la primera vez que se usa un mood en este equipo? Queda anotado con un archivo vacío
        archivo = os.path.join(os.path.dirname(ruta_programaciones), "luces_wifi_demo_pista_moods" if demo else "pista_moods")
        try:
            os.makedirs(os.path.dirname(archivo), exist_ok=True)
            open(archivo, "x").close()
            return jsonify(primera=True)
        except OSError:
            return jsonify(primera=False)

    @app.route("/api/orden", methods=["GET", "POST"])
    def orden_luces():
        # El orden de las tarjetas de las luces y el comedero
        if request.method == "POST":
            try:
                orden.guardar((request.get_json(silent=True) or {}).get("luces"))
            except ValueError as e:
                return error(str(e), 400)
            except OSError:
                return error("No se pudo guardar el orden", 500)
        return jsonify(luces=orden.lista)

    @app.post("/api/moods/aplicar")
    def aplicar():
        datos = request.get_json(silent=True) or {}
        with CANDADO_MOODS:
            mood = moods.buscar(datos.get("nombre"))
            mood = {"nombre": mood["nombre"], "luces": dict(mood["luces"])} if mood else None
        if mood is None:
            return error("Mood desconocido", 404)
        # Las luces que faltan se saltean: el mood se aplica igual con las demás
        fallas, desconocidas = aplicar_mood(mood, ENVUELTAS_POR_NOMBRE)
        return jsonify(fallas=fallas, faltan=desconocidas)

    # ---------- vínculo con el otro equipo (vinculo.py) ----------

    def leer_compartido():
        # None: no se pudo leer, o se está escribiendo. Esa parte queda para la próxima vuelta
        with CANDADO_MOODS:
            los_moods = None if moods._roto else copy.deepcopy(moods.lista)
        with CANDADO_GRUPOS:
            los_grupos = None if grupos._roto else copy.deepcopy(grupos.lista)
        las_prog = None
        if CANDADO_PROG.acquire(blocking=False):
            try:
                las_prog = programaciones.leer(ruta_programaciones)
            except (OSError, programaciones.ProgramacionesIlegibles):
                pass
            finally:
                CANDADO_PROG.release()
        return {"moods": los_moods, "grupos": los_grupos, "programaciones": las_prog, "orden": list(orden.lista),
                "renombres": copy.deepcopy(luces_lib.leer_lista()["renombres"]) if puerta is not None and not demo else None}

    def escribir_compartido(seccion, valor, esperado):
        valor = copy.deepcopy(valor)
        if seccion == "programaciones":
            if not CANDADO_PROG.acquire(blocking=False):
                return False
            try:
                return programaciones.reemplazar(ruta_programaciones, valor, esperado)
            finally:
                CANDADO_PROG.release()
        if seccion == "renombres":
            return recibir_renombres(valor)
        if seccion == "orden":
            if orden.lista != esperado:
                return False
            orden.guardar(valor)
            return True
        candado, cosa = (CANDADO_MOODS, moods) if seccion == "moods" else (CANDADO_GRUPOS, grupos)
        with candado:
            if cosa.lista != esperado:
                return False
            cosa.lista = valor
            cosa.guardar()
            return True

    import vinculo as modulo_vinculo
    # La demo no se vincula (las pruebas pasan un GitHub simulado en `vinculo`)
    el_vinculo = None if demo and vinculo is None else modulo_vinculo.Vinculo(
        **{"ruta": modulo_vinculo.ruta_por_defecto(), **(vinculo or {})}, leer=leer_compartido, escribir=escribir_compartido)
    app.vinculo = el_vinculo
    HAY_QUE_SINCRONIZAR = threading.Event()
    EN_CELULAR = hasattr(sys, "getandroidapilevel")

    # Los avisos directos del otro equipo por la wifi (avisos.py)
    import avisos as modulo_avisos
    NOVEDAD = threading.Condition()
    LUCES_AFUERA = {"cambios": 0}  # cuántas veces avisó que cambió una luz

    def a_la_vista():
        visto = app.config["VINCULO_VISTO"]
        return visto is not None and time.monotonic() - visto < 20

    def llego_aviso(que):
        if que == modulo_avisos.LUCES:
            with NOVEDAD:
                LUCES_AFUERA["cambios"] += 1
                NOVEDAD.notify_all()
        else:
            HAY_QUE_SINCRONIZAR.set()

    app.avisos = los_avisos = None if el_vinculo is None else modulo_avisos.Avisos(
        lambda: (el_vinculo.datos or {}).get("clave"), llego_aviso, a_la_vista, **(avisos or {}))

    def seguir_vinculo():
        while not CERRADA.is_set():
            # Preguntar seguido no gasta cupo: si no cambió nada, GitHub no lo cuenta
            HAY_QUE_SINCRONIZAR.wait(15 if el_vinculo.error else 3)
            HAY_QUE_SINCRONIZAR.clear()
            if a_la_vista() and not CERRADA.is_set():
                antes, subidas = el_vinculo.cambios, el_vinculo.subidas
                if el_vinculo.sincronizar():
                    try:
                        emparejar_nombres()
                    except Exception:
                        pass  # ocupada o un archivo que no se pudo guardar: queda para la próxima vuelta
                if el_vinculo.subidas != subidas:
                    los_avisos.mandar(modulo_avisos.DATOS)
                if el_vinculo.cambios != antes:
                    with NOVEDAD:
                        NOVEDAD.notify_all()
                if REHACER.is_set():
                    puerta.rehacer()  # llegó un cambio de nombre: la app se arma con el nuevo

    app.config["VINCULO_VISTO"] = None
    if el_vinculo is not None and auto_reactivar:
        threading.Thread(target=seguir_vinculo, daemon=True, name="vinculo").start()
        if vinculo is None or avisos is not None:
            los_avisos.empezar()  # las pruebas con un GitHub simulado no salen a la red

    @app.after_request
    def avisar_cambio(resp):
        if (request.method == "POST" and resp.status_code == 200 and request.path.startswith("/api/")
                and (request.path == "/api/orden" or re.match(r"/api/(moods|grupos|programaciones|mis-luces)/(?!aplicar|accion|pista)", request.path))):
            HAY_QUE_SINCRONIZAR.set()
        if (los_avisos is not None and request.method == "POST" and resp.status_code == 200
                and re.fullmatch(r"/api/(luces/\d+/[a-z]+|grupos/accion|moods/aplicar|deshacer)", request.path)):
            los_avisos.mandar(modulo_avisos.LUCES)
        return resp

    def vista_vinculo():
        if el_vinculo is None:
            return jsonify(disponible=False, arranque=ARRANQUE)
        return jsonify(**el_vinculo.vista(), arranque=ARRANQUE, celular=EN_CELULAR, luces=LUCES_AFUERA["cambios"], marca=marca_vinculo(),
                       pase=el_pase is not None)

    def marca_vinculo():
        """Cambia cuando la pantalla tiene algo nuevo para mostrar."""
        v = el_vinculo.vista()
        return "|".join(map(str, (ARRANQUE, v["cambios"], LUCES_AFUERA["cambios"], v["vinculado"], bool(v["pedido"]), v["error"])))

    @app.get("/api/vinculo")
    def ver_vinculo():
        app.config["VINCULO_VISTO"] = time.monotonic()
        if request.args.get("ya"):
            HAY_QUE_SINCRONIZAR.set()
        if el_vinculo is not None and "marca" in request.args:
            # Se contesta recién cuando hay algo nuevo (o a los 15 segundos): la pantalla se entera en el momento
            hasta = time.monotonic() + 15
            with NOVEDAD:
                while not CERRADA.is_set() and marca_vinculo() == request.args["marca"] and time.monotonic() < hasta:
                    NOVEDAD.wait(0.5)
        return vista_vinculo()

    @app.post("/api/vinculo/<que>")
    def cambiar_vinculo(que):
        if el_vinculo is None or que not in ("empezar", "abrir", "cancelar", "desvincular") or (EN_CELULAR and que in ("empezar", "abrir")):
            return error("No se puede vincular desde acá", 400)
        try:
            if que == "abrir":
                if el_vinculo.pedido:
                    webbrowser.open(el_vinculo.pedido["url"])  # en el navegador de siempre: ahí ya se entró a GitHub
            else:
                getattr(el_vinculo, que)()
        except modulo_vinculo.ErrorVinculo as e:
            return error(str(e), 502)
        except OSError:
            return error("No se pudo cambiar el vínculo", 500)
        return vista_vinculo()

    # ---------- pasar las luces al celular con un QR (pasar_al_celular.py) ----------

    # Ni en el celular ni en la demo, que no lee claves (las pruebas pasan un Pase con datos falsos en `pase`)
    el_pase = pase
    if pase is None and not demo and not EN_CELULAR:
        import pasar_al_celular
        el_pase = pasar_al_celular.Pase()

    @app.get("/api/pase")
    def ver_pase():
        return jsonify(el_pase.vista()) if el_pase else error("No se puede pasar desde acá", 400)

    @app.post("/api/pase/<que>")
    def cambiar_pase(que):
        if el_pase is None or que not in ("empezar", "cancelar"):
            return error("No se puede pasar desde acá", 400)
        from pasar_al_celular import ErrorPase
        try:
            if que == "empezar":
                return jsonify(qr=el_pase.empezar().decode(), **el_pase.vista())
            el_pase.cancelar()
        except ErrorPase as e:
            return error(str(e), 502)
        except Exception as e:  # sin detalles: podrían tener datos privados
            return error(f"No se pudo armar el QR ({type(e).__name__})", 500)
        return jsonify(el_pase.vista())

    # ---------- mis luces: agregar, renombrar y quitar ----------

    import lista_luces
    ARRANQUE = secrets.token_hex(4)  # la pantalla se recarga sola si la app se rehízo
    REHACER = threading.Event()
    CANDADO_LISTA = threading.Lock()
    HALLADAS = {}  # lo de la última búsqueda: clave al azar → {ip, mac, modelo}. La IP no va a la pantalla

    def cerrar():
        CERRADA.set()
        if el_pase is not None:
            el_pase.cancelar()
        HAY_QUE_SINCRONIZAR.set()
        if los_avisos is not None:
            los_avisos.terminar()
        with NOVEDAD:
            NOVEDAD.notify_all()

    app.cerrar = cerrar

    class Ocupada(Exception):
        pass

    def usan(nombre):
        """¿Algún mood o grupo menciona esa luz?"""
        return any(nombre in m["luces"] for m in moods.lista) or any(nombre in g["luces"] for g in grupos.lista)

    def renombrar_en_todo(de, a):
        """Cambia el nombre en todos los archivos. Si uno falla, vuelve los anteriores atrás."""
        def en_moods(de, a):
            with CANDADO_MOODS:
                suyos = [m for m in moods.lista if de in m["luces"]]
                for m in suyos:
                    estado = m["luces"].pop(de)
                    m["luces"].setdefault(a, estado)
                if suyos:
                    moods.guardar()

        def en_grupos(de, a):
            with CANDADO_GRUPOS:
                suyos = [g for g in grupos.lista if de in g["luces"]]
                for g in suyos:
                    g["luces"] = list(dict.fromkeys(a if n == de else n for n in g["luces"]))
                if suyos:
                    grupos.guardar()

        def en_orden(de, a):
            if de in orden.lista:
                orden.guardar([a if n == de else n for n in orden.lista])

        # Se espera a que la luz termine lo que está haciendo
        tomados = []
        try:
            for c in (CANDADO_PROG, CANDADOS.get(de), CANDADOS_NUBE.get(de)):
                if c is not None:
                    if not c.acquire(timeout=5):
                        raise Ocupada()
                    tomados.append(c)
            hechos = []
            try:
                for paso in (en_moods, en_grupos, en_orden, lambda d, x: programaciones.renombrar(ruta_programaciones, d, x),
                             lambda d, x: pausados.renombrar(ruta_pausados, d, x),
                             lambda d, x: pausas_tuya.renombrar(ruta_pausas_tuya, d, x), respaldos.renombrar):
                    hechos.append(paso)
                    paso(de, a)
            except Exception:
                for paso in reversed(hechos):
                    try:
                        paso(a, de)
                    except Exception:
                        pass
                raise
        finally:
            for c in reversed(tomados):
                c.release()

    def misma_magic(a, b):
        ip = lambda f: luces_lib.leer_config("magic_ip")[0] if f.get("config") else f.get("ip")
        return a["tipo"] == b["tipo"] == "magic" and (bool(a.get("mac")) and a.get("mac") == b.get("mac") or ip(a) == ip(b))

    def recibir_renombres(valor):
        """Los cambios de nombre hechos en el otro equipo. False: ahora no se puede, se reintenta."""
        if not lista_luces.renombres_validos(valor):
            raise ValueError("Cambios de nombre inválidos")
        with CANDADO_LISTA:
            lista = luces_lib.leer_lista()
            sabidos, propias = {r["id"] for r in lista["renombres"]}, {f["id"] for f in lista["luces"]}
            for r in valor:
                if r["id"] in sabidos:
                    continue
                if r.get("luz") in propias:  # de esas se ocupa emparejar_nombres
                    lista["renombres"].append(r)
                    lista_luces.escribir(luces_lib.ARCHIVO_LUCES, lista)
                    continue
                # Una agregada por separado en cada equipo: solo se la conoce por el nombre
                ficha = next((f for f in lista["luces"] if f["nombre"] == r["de"]), None)
                # ¿La misma Magic Home estaba también con el nombre nuevo? Queda una sola
                doble = next((f for f in lista["luces"] if f is not ficha and f["nombre"].lower() == r["a"].lower()), None)
                if ficha is not None and doble is not None and misma_magic(ficha, doble):
                    lista["luces"].remove(doble)
                if ficha is not None and not any(f["nombre"].lower() == r["a"].lower() and f is not ficha for f in lista["luces"]):
                    try:
                        renombrar_en_todo(r["de"], r["a"])
                    except Ocupada:
                        return False
                    ficha["nombre"] = r["a"]
                    REHACER.set()
                lista["renombres"].append(r)
                lista_luces.escribir(luces_lib.ARCHIVO_LUCES, lista)
        return True

    def emparejar_nombres():
        """Cada luz queda con el nombre del último cambio, aunque acá se llamara de otra manera. Se mira en
        cada vuelta del vínculo: si ahora no se puede, sale en otra."""
        if puerta is None or demo or not CANDADO_LISTA.acquire(blocking=False):
            return
        try:
            lista = luces_lib.leer_lista()
            for ficha in list(lista["luces"]):
                a = lista_luces.nombre_final(ficha, lista["renombres"])
                if a is None:
                    continue
                if ficha.get("quitada"):  # si está agregada otra vez, es esa la que se usa
                    ficha = next((f for f in lista["luces"] if not f.get("quitada") and misma_magic(f, ficha)), ficha)
                if ficha["nombre"] == a:
                    continue
                for otra in [f for f in lista["luces"] if f is not ficha and f["nombre"].lower() == a.lower()]:
                    if misma_magic(ficha, otra):
                        lista["luces"].remove(otra)
                    elif otra.get("quitada"):
                        otra["nombre"] = f"{a} {otra['id'][:4]}"
                    else:
                        break  # otra luz usa ese nombre
                else:
                    renombrar_en_todo(ficha["nombre"], a)
                    ficha["nombre"] = a
                    lista_luces.escribir(luces_lib.ARCHIVO_LUCES, lista)
                    REHACER.set()
        finally:
            CANDADO_LISTA.release()

    def vista_mis_luces():
        if demo or puerta is None:
            return {"ejemplo": demo, "cambiable": puerta is not None and puerta.cambiable, "luces": [], "sugeridos": []}
        fichas = luces_lib.leer_lista()["luces"]
        nombres_f = {f["nombre"] for f in fichas if not f.get("quitada")}
        mencionadas = dict.fromkeys(n for x in (*moods.lista, *grupos.lista) for n in x["luces"])
        import nube_magic
        import nube_tuya
        return {"ejemplo": False, "cambiable": True, "celular": EN_CELULAR, "tuya": os.path.isfile(nube_tuya.ruta_claves()), "sugeridos": [n for n in mencionadas if n not in nombres_f][:6],
                "luces": [{"id": f["id"], "nombre": f["nombre"], "tipo": f["tipo"], "quitada": bool(f.get("quitada")),
                           **({"lejos": nube_magic.como_esta(f["id"])} if f["tipo"] == "magic" else {})} for f in fichas]}

    @app.get("/api/mis-luces")
    def ver_mis_luces():
        try:
            return jsonify(**vista_mis_luces())
        except lista_luces.ListaIlegible as e:
            return error(str(e), 500)

    @app.post("/api/mis-luces/<que>")
    def cambiar_mis_luces(que):
        datos = request.get_json(silent=True) or {}
        if puerta is None or not puerta.cambiable or demo != (que == "propias"):
            return error("Con las luces de ejemplo no se puede.", 400)
        if que not in ACCIONES_LISTA:
            return error("Orden desconocida", 404)
        if not CANDADO_LISTA.acquire(blocking=False):
            return error("Esperá a que termine lo anterior.", 409)
        try:
            return ACCIONES_LISTA[que](datos)
        except (ValueError, programaciones.ProgramacionesIlegibles, pausados.PausadosIlegibles, pausas_tuya.PausasIlegibles) as e:
            return error(str(e), 400)
        except Ocupada:
            return error("La luz está ocupada. Probá en un momento.", 409)
        except lista_luces.ListaIlegible as e:
            return error(str(e), 500)
        except OSError:
            return error("No se pudo guardar el cambio.", 500)
        finally:
            CANDADO_LISTA.release()

    def ml_propias(datos):
        import grupos as modulo_grupos
        archivo = lista_luces.ruta(modulo_grupos.CARPETA)
        if not lista_luces.hay(modulo_grupos.CARPETA):
            lista_luces.escribir(archivo, {"luces": [], "renombres": []})
        puerta.rehacer(demo=False)
        return jsonify(ok=True)

    def ml_ejemplo(datos):
        if luces_lib.leer_lista()["luces"] or os.path.exists(luces_lib.ARCHIVO_DEVICES):
            raise ValueError("Ya tenés luces propias.")
        if os.path.exists(luces_lib.ARCHIVO_LUCES):
            os.remove(luces_lib.ARCHIVO_LUCES)
        puerta.rehacer(demo=True)
        return jsonify(ok=True)

    def ml_buscar(datos):
        try:
            halladas = lista_luces.buscar_magic(conocidas=[luz.ip for luz in LUCES if getattr(luz, "ip", None)])
        except OSError:
            return error("No se pudo buscar en la wifi. ¿Está conectada?", 502)
        lista = luces_lib.leer_lista()
        juntas, cambio = lista_luces.reconocer(halladas, lista["luces"], luces_lib.leer_config("magic_ip")[0])
        if cambio:
            lista_luces.escribir(luces_lib.ARCHIVO_LUCES, lista)
        HALLADAS.clear()
        salida = []
        for h, ficha in juntas:
            clave = secrets.token_hex(6)
            HALLADAS[clave] = h
            salida.append({"clave": clave, "modelo": h["modelo"],
                           "ya": ficha["nombre"] if ficha and not ficha.get("quitada") else None})
        # Si una luz conocida cambió de dirección, la app ya abierta tiene que usar la nueva
        nuevas = {f["id"]: f["ip"] for f in lista["luces"] if f["tipo"] == "magic" and f.get("ip")}
        for luz in LUCES:
            if getattr(luz, "ficha", None) in nuevas:
                luz.ip = nuevas[luz.ficha]
        return jsonify(halladas=salida)

    def hallada(datos):
        h = HALLADAS.get(datos.get("clave"))
        if h is None:
            raise ValueError("Buscá las luces de nuevo.")
        return h

    def ml_probar(datos):
        try:
            luces_lib.LuzMagic("", hallada(datos)["ip"]).parpadear()
        except NoResponde:
            return error("La luz no contestó.", 503)
        return jsonify(ok=True)

    def ml_agregar(datos):
        lista = luces_lib.leer_lista()
        fichas = lista["luces"]
        if datos.get("id"):  # una que se había quitado
            ficha = next((f for f in fichas if f["id"] == datos["id"] and f.get("quitada")), None)
            if ficha is None:
                raise ValueError("Esa luz ya no está.")
            ficha.pop("quitada")
        else:
            h = hallada(datos)
            ficha = lista_luces.reconocer([h], fichas, luces_lib.leer_config("magic_ip")[0])[0][0][1]
            if ficha is not None and not ficha.get("quitada"):
                raise ValueError(f"Ya está: es «{ficha['nombre']}».")
            nombre = lista_luces.revisar_nombre(datos.get("nombre"), fichas, ficha and ficha["id"])
            try:
                if not luces_lib.LuzMagic(nombre, h["ip"]).sondear()["color"]:
                    raise ValueError("Esa luz no maneja colores: por ahora la app solo usa las que sí.")
            except NoResponde:
                return error("La luz no contestó. Fijate que esté enchufada y probá de nuevo.", 503)
            if ficha is not None:
                fichas.remove(ficha)
            fichas.append({"id": ficha["id"] if ficha else lista_luces.nuevo_id(), "nombre": nombre, "tipo": "magic",
                           "ip": h["ip"], "mac": h["mac"]})
        lista_luces.escribir(luces_lib.ARCHIVO_LUCES, lista)
        puerta.rehacer()
        return jsonify(ok=True)

    def la_ficha(datos, lista):
        ficha = next((f for f in lista["luces"] if f["id"] == datos.get("id") and not f.get("quitada")), None)
        if ficha is None:
            raise ValueError("Esa luz ya no está.")
        return ficha

    def ml_renombrar(datos):
        lista = luces_lib.leer_lista()
        ficha = la_ficha(datos, lista)
        de, a = ficha["nombre"], lista_luces.revisar_nombre(datos.get("nombre"), lista["luces"], ficha["id"])
        if a == de:
            return jsonify(ok=True)
        if usan(a):
            raise ValueError(f"Hay moods o grupos con una luz «{a}» que no está en la lista: elegí otro nombre.")
        cambio = lista_luces.nuevo_renombre(ficha, a)
        renombrar_en_todo(de, a)
        ficha["nombre"] = a
        lista["renombres"].append(cambio)
        try:
            lista_luces.escribir(luces_lib.ARCHIVO_LUCES, lista)
        except OSError:
            renombrar_en_todo(a, de)
            raise
        puerta.rehacer()
        return jsonify(ok=True)

    def ml_quitar(datos):
        lista = luces_lib.leer_lista()
        ficha = la_ficha(datos, lista)
        n = ficha["nombre"]
        if any(p["luz"] == n for e in programaciones.leer(ruta_programaciones) for p in e["piezas"]):
            raise ValueError(f"«{n}» está en una programación de varias luces: sacala de ahí primero.")
        if pausados.de_luz(ruta_pausados, n)[1] or any(e["luz"] == n for e in pausas_tuya.leer(ruta_pausas_tuya)):
            raise ValueError(f"«{n}» tiene horarios apagados en la app: prendelos primero.")
        ficha["quitada"] = True
        lista_luces.escribir(luces_lib.ARCHIVO_LUCES, lista)
        puerta.rehacer()
        return jsonify(ok=True)

    def ml_magic_entrar(datos):
        """Entra a la cuenta de Magic Home, para usar esa luz fuera de casa. La contraseña no se guarda."""
        import nube_magic
        fichas = luces_lib.leer_lista()["luces"]
        ficha = la_ficha(datos, {"luces": [f for f in fichas if f["tipo"] == "magic"]})
        mail, contrasena = (str(datos.get(k) or "") for k in ("mail", "contrasena"))
        if not mail.strip() or not contrasena:
            raise ValueError("Hacen falta el mail y la contraseña.")
        ip = luces_lib.leer_config("magic_ip")[0]
        try:
            halladas = nube_magic.entrar(mail.strip(), contrasena, [
                {"id": f["id"], "mac": f.get("mac"), "ip": ip if f.get("config") else f.get("ip")}
                for f in fichas if f["tipo"] == "magic" and not f.get("quitada")])
        except nube_magic.ErrorMagic as e:
            raise ValueError(str(e))
        if ficha["id"] not in halladas:
            raise ValueError(f"Entró, pero «{ficha['nombre']}» no está en esa cuenta. Fijate en la app Magic Home que esté con esa cuenta y conectada.")
        return jsonify(ok=True)

    def ml_magic_salir(datos):
        import nube_magic
        nube_magic.salir(la_ficha(datos, luces_lib.leer_lista())["id"])
        return jsonify(ok=True)

    # ---------- las de SmartLife (luces_tuya.py) ----------
    PENDIENTES = {}  # las claves que se escribieron en la guía, hasta que sirvan: así no hay que pegarlas de nuevo
    HALLADAS_TUYA = {}  # clave al azar → lo que se sabe de esa luz. Ni su clave, ni su ID, ni su IP van a la pantalla
    PAGINAS_TUYA = {"cuenta": "https://platform.tuya.com/", "proyectos": "https://platform.tuya.com/cloud/"}

    def ml_abrir(datos):
        if EN_CELULAR or datos.get("pagina") not in PAGINAS_TUYA:
            return error("Esa página no se puede abrir desde acá.", 400)
        webbrowser.open(PAGINAS_TUYA[datos["pagina"]])
        return jsonify(ok=True)

    def ids_tuya(fichas):
        """{ID de Tuya: ficha} de las que ya están en la lista."""
        import luces_tuya
        propias, ids = luces_tuya.leer(luces_lib.ARCHIVO_TUYA), {}
        por_nombre = {}
        if any(f.get("en_devices") for f in fichas):
            try:
                with open(luces_lib.ARCHIVO_DEVICES, encoding="utf-8") as a:
                    por_nombre = {d.get("name"): d.get("id") for d in json.load(a)}
            except (OSError, ValueError):
                pass
        for f in fichas:
            if f["tipo"] == "tuya":
                ids[propias.get(f["id"], {}).get("id") if f.get("propia") else por_nombre.get(f["en_devices"])] = f
        ids.pop(None, None)
        return ids

    def ml_tuya(datos):
        """Prueba las claves (las que llegan, las que quedaron de recién o las guardadas) y trae las luces."""
        import luces_tuya
        import nube_tuya
        from horarios_tuya import ErrorNube
        nuevas = [str(datos.get(k) or "").strip() for k in ("access_id", "access_secret")]
        if any(nuevas) and not all(re.fullmatch(r"[A-Za-z0-9]{8,64}", x) for x in nuevas):
            return jsonify(falla="Esas claves no están completas: copiá las dos enteras, sin espacios.", paso="claves")
        if all(nuevas):
            PENDIENTES["claves"] = nuevas
        try:
            if PENDIENTES:
                claves, lista = luces_tuya.probar_claves(*PENDIENTES["claves"])
            else:
                claves = nube_tuya.leer_claves()
                lista = luces_tuya.aparatos(claves)
                if not lista:
                    raise ErrorNube("Las claves andan, pero el proyecto no tiene ningún aparato.", "vacia")
            halladas = luces_tuya.luces(claves, lista)
        except ErrorNube as e:
            texto, paso = {
                "config": ("Tuya no aceptó las claves. Copialas de nuevo, enteras.", "claves"),
                "permisos": ("Las claves están bien, pero al proyecto le falta un servicio.", "servicios"),
                "vacia": ("Las claves están bien, pero el proyecto todavía no ve tus luces: falta vincular la cuenta de SmartLife, "
                          "o el proyecto quedó en un centro de datos que no es el de tu cuenta.", "vincular"),
                "conexion": ("No hay conexión con la nube de Tuya. Fijate que haya internet y probá de nuevo.", ""),
            }.get(e.tipo, (str(e), ""))
            return jsonify(falla=texto, paso=paso)
        if PENDIENTES:
            nube_tuya.guardar_claves(claves)
            PENDIENTES.clear()
        fichas = luces_lib.leer_lista()["luces"]
        ids, propias, cambio = ids_tuya(fichas), luces_tuya.leer(luces_lib.ARCHIVO_TUYA), False
        HALLADAS_TUYA.clear()
        salida = []
        for h in halladas:
            ficha, clave = ids.get(h["id"]), secrets.token_hex(6)
            HALLADAS_TUYA[clave] = h
            if ficha is not None and ficha.get("propia"):  # si cambió de dirección o de clave, se pone al día
                vieja = propias[ficha["id"]]
                nueva = {**vieja, **({"key": h["key"]} if h["key"] else {}), **({"ip": h["ip"], "version": h["version"]} if h["ip"] else {})}
                if nueva != vieja:
                    propias[ficha["id"]], cambio = nueva, True
            salida.append({"clave": clave, "nombre": ficha["nombre"] if ficha else h["nombre"], "color": h["color"], "blanco": h["blanco"], "temperatura": h["temperatura"],
                           "planes": h["planes"], "cerca": bool(h["ip"]), "ya": ficha is not None and not ficha.get("quitada")})
        if cambio:
            luces_tuya.guardar(luces_lib.ARCHIVO_TUYA, propias)
            for luz in LUCES:
                p = propias.get(getattr(luz, "ficha", None))
                if p:
                    luz.datos, luz.version, luz.solo_nube = (p["id"], p["ip"], p["key"]), float(p["version"]), not p["ip"]
        return jsonify(luces=salida, otros=len(lista) - len(halladas))

    def ml_agregar_tuya(datos):
        import luces_tuya
        pedidas = datos.get("luces")
        if not isinstance(pedidas, list) or not pedidas or not all(isinstance(p, dict) for p in pedidas):
            raise ValueError("Elegí al menos una luz.")
        lista = luces_lib.leer_lista()
        fichas, propias = lista["luces"], luces_tuya.leer(luces_lib.ARCHIVO_TUYA)
        ids = ids_tuya(fichas)
        for p in pedidas:
            h = HALLADAS_TUYA.get(p.get("clave"))
            if h is None:
                raise ValueError("Buscá las luces de nuevo.")
            if not h["color"] and not h["blanco"]:
                raise ValueError(f"«{h['nombre']}» solo se prende y se apaga: la app no la maneja.")
            ficha = ids.get(h["id"])
            if ficha is not None and not ficha.get("quitada"):
                raise ValueError(f"Ya está: es «{ficha['nombre']}».")
            nombre = lista_luces.revisar_nombre(p.get("nombre"), fichas, ficha and ficha["id"])
            if ficha is not None:  # una que se había quitado: vuelve con lo que tenía
                ficha.pop("quitada")
                if nombre != ficha["nombre"]:
                    cambio = lista_luces.nuevo_renombre(ficha, nombre)
                    renombrar_en_todo(ficha["nombre"], nombre)
                    lista["renombres"].append(cambio)
                    ficha["nombre"] = nombre
            else:
                ficha = {"id": lista_luces.nuevo_id(), "nombre": nombre, "tipo": "tuya", "propia": True, "blanco": h["blanco"], "planes": h["planes"],
                         **({} if h["color"] else {"solo_blanco": True, "sin_temperatura": not h["temperatura"]})}
                fichas.append(ficha)
                ids[h["id"]] = ficha
            if ficha.get("propia"):
                d = {k: h[k] for k in ("id", "key", "ip", "version")}
                if d["ip"] and not luces_lib.LuzTuya(nombre, None, None, propia=d).contesta():
                    d["ip"] = ""  # se la escucha, pero no contesta con esa clave: por la nube
                propias[ficha["id"]] = d
        # Primero las claves: una ficha sin la suya no se podría mostrar
        luces_tuya.guardar(luces_lib.ARCHIVO_TUYA, propias)
        lista_luces.escribir(luces_lib.ARCHIVO_LUCES, lista)
        puerta.rehacer()
        return jsonify(ok=True)

    ACCIONES_LISTA = {"magic-entrar": ml_magic_entrar, "magic-salir": ml_magic_salir, "tuya": ml_tuya, "agregar-tuya": ml_agregar_tuya, "abrir": ml_abrir, "propias": ml_propias, "ejemplo": ml_ejemplo, "buscar": ml_buscar, "probar": ml_probar,
                         "agregar": ml_agregar, "renombrar": ml_renombrar, "quitar": ml_quitar}

    # ---------- deshacer ----------

    @app.post("/api/deshacer")
    def deshacer():
        # La página manda cómo estaban las luces antes de su última acción, en el
        # formato común de los moods. Se aplica igual que un mood (cada luz por
        # separado, con su candado; si una falla, las demás siguen), pero sin
        # guardar nada en moods.json. Cada luz valida su estado al aplicarlo.
        datos = request.get_json(silent=True) or {}
        luces = datos.get("luces")
        if not isinstance(luces, dict) or not luces:
            return error("No hay luces para restaurar", 400)
        fallas, desconocidas = aplicar_mood({"nombre": "deshacer", "luces": luces}, ENVUELTAS_POR_NOMBRE)
        return jsonify(fallas=fallas, faltan=desconocidas)

    return app


def main():
    parser = argparse.ArgumentParser(description="Servidor local de Hi-lights")
    parser.add_argument("--demo", action="store_true", help="luces simuladas, sin tocar las reales")
    parser.add_argument("--puerto", type=int, default=8770)
    args = parser.parse_args()
    app = crear_app(demo=args.demo)
    print(f"Abrí: http://127.0.0.1:{args.puerto}/?t={app.config['TOKEN']}")
    app.run(host="127.0.0.1", port=args.puerto, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
