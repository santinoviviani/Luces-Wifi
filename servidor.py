"""Servidor local de la interfaz nueva (página web en la carpeta web/).

Escucha solo en esta compu (127.0.0.1). Para abrirla en una ventana propia: python app.py
Para ver el diseño con luces simuladas: python servidor.py --demo

Más adelante, para abrirla desde el celular, alcanzaría con escuchar en la IP de la
compu en vez de 127.0.0.1 y pedir un PIN: el control por código secreto (X-Token)
ya está pensado para eso. Por ahora no se hace.
"""
import argparse, datetime, os, secrets, sys, tempfile, threading, time

from flask import Flask, jsonify, request

CARPETA = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(CARPETA, "web")
HOSTS_PERMITIDOS = ("127.0.0.1", "localhost")


def crear_app(demo=False, token=None, auto_reactivar=True, espera_verificar=1.5):
    if demo:
        # grupos.py importa de luces_lib: en demo, que use las luces simuladas
        # (no se lee devices.json ni se manda nada a la red)
        import luces_demo
        sys.modules["luces_lib"] = luces_demo
        archivo_grupos = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_grupos.json")
        archivo_moods = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_moods.json")
        # Los respaldos de la demo tampoco van al repo
        carpeta_respaldos = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_respaldos")
        ruta_pausados = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_pausados.json")
    else:
        archivo_grupos = archivo_moods = None
        carpeta_respaldos = None  # respaldos_horarios/ (en el .gitignore)
        ruta_pausados = None  # %APPDATA%\\LucesWifi\\horarios_pausados.json (fuera del repo)

    import luces_lib
    import horarios
    import respaldos
    import pausados
    import horarios_tuya
    ruta_pausados = ruta_pausados or pausados.ruta_por_defecto()
    from grupos import Grupos, accion_grupo
    from moods import Moods, aplicar_mood, leer_para_mood

    LUCES = luces_lib.LUCES
    NoResponde = luces_lib.NoResponde
    SinColor = luces_lib.SinColor
    POR_NOMBRE = {luz.nombre: luz for luz in LUCES}
    # Una orden por vez por luz: las Tuya rechazan dos conexiones al mismo tiempo
    CANDADOS = {luz.nombre: threading.Lock() for luz in LUCES}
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
        return resp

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
            return "No responde", 503
        return "Error", 500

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
            r, g, b = rgb(datos)
            return lambda: luz.color_al_brillo(r, g, b)
        if accion == "modo" and getattr(luz, "blanco", False):
            modo = datos.get("valor")
            if modo == "white":
                return luz.modo_blanco
            if modo == "colour":
                return luz.modo_color
            raise ValueError("Modo inválido")
        if accion == "temperatura" and getattr(luz, "blanco", False):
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
             "tiene_color": bool(getattr(luz, "tiene_color", True)),
             # Horarios en la sección Horarios: los de la Magic Home o los de la nube de Tuya
             "tiene_horarios": bool(getattr(luz, "tiene_horarios", False) or getattr(luz, "horarios_nube", False))}
            for i, luz in enumerate(LUCES)
        ])

    @app.get("/api/luces/<int:i>")
    def leer_luz(i):
        luz = buscar_luz(i)
        if luz is None:
            return error("Luz desconocida", 404)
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

    # ---------- horarios (solo lectura) ----------

    def sin_horarios(luz):
        # Las rutas de la Magic Home (editar, pausar, respaldos, reloj) no van para las Tuya
        if luz is not None and getattr(luz, "horarios_nube", False):
            return error("Los horarios de esta luz son de solo lectura: se editan en SmartLife.", 400)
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
        # Tuya: los horarios están en su nube. Solo lectura, con el candado de la luz.
        # A la pantalla van solo las filas: nunca IDs (del dispositivo ni de los horarios).
        try:
            with CANDADOS[luz.nombre]:
                resultado = luz.leer_horarios_nube()
            filas = horarios_tuya.filas(resultado, datetime.datetime.now())
        except horarios_tuya.ErrorNube as e:
            return error(str(e), 403 if e.tipo == "permisos" else 502)
        except Exception:
            return error("No se pudieron leer los horarios de la nube.", 502)
        return jsonify(tipo="tuya", horarios=filas)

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
        elif hasta < AUTO["inicio"]:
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
        plan = {k: v for k, v in plan.items() if k not in ("esperados", "crudo_pausado", "objetivo", "crudo_en_luz")}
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

    AUTO = {"inicio": datetime.datetime.now()}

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
            if not AUTO["inicio"] <= hasta <= ahora:
                continue
            luz = POR_NOMBRE.get(e["luz"])
            if luz is None or not getattr(luz, "tiene_horarios", False):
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
            while True:
                time.sleep(30)
                try:
                    reactivar_vencidos()
                except Exception:
                    pass  # nunca tira abajo el servidor; lo pendiente queda en pausados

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
    parser = argparse.ArgumentParser(description="Servidor local de Luces WiFi")
    parser.add_argument("--demo", action="store_true", help="luces simuladas, sin tocar las reales")
    parser.add_argument("--puerto", type=int, default=8770)
    args = parser.parse_args()
    app = crear_app(demo=args.demo)
    print(f"Abrí: http://127.0.0.1:{args.puerto}/?t={app.config['TOKEN']}")
    app.run(host="127.0.0.1", port=args.puerto, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
