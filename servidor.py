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


def crear_app(demo=False, token=None):
    if demo:
        # grupos.py importa de luces_lib: en demo, que use las luces simuladas
        # (no se lee devices.json ni se manda nada a la red)
        import luces_demo
        sys.modules["luces_lib"] = luces_demo
        archivo_grupos = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_grupos.json")
        archivo_moods = os.path.join(tempfile.gettempdir(), "luces_wifi_demo_moods.json")
    else:
        archivo_grupos = archivo_moods = None

    import luces_lib
    import horarios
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
             "tiene_horarios": bool(getattr(luz, "tiene_horarios", False))}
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

    @app.get("/api/luces/<int:i>/horarios")
    def leer_horarios(i):
        # Lee los horarios guardados en la luz y su reloj. No escribe nada.
        luz = buscar_luz(i)
        if luz is None or not getattr(luz, "tiene_horarios", False):
            return error("Esta luz no tiene horarios", 404)
        try:
            with CANDADOS[luz.nombre]:
                leido = luz.leer_horarios()
        except Exception as e:
            return error(*texto_falla(e))
        # Solo lo que muestra la pantalla: nunca la IP ni los bytes crudos
        return jsonify(lugares=horarios.lugares(leido["crudos"]),
                       reloj=horarios.reloj(leido["reloj"], datetime.datetime.now()))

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
