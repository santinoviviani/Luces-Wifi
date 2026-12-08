"""Servidor local de la interfaz nueva (página web en la carpeta web/).

Escucha solo en esta compu (127.0.0.1). Para abrirla en una ventana propia: python app.py
Para ver el diseño con luces simuladas: python servidor.py --demo

Más adelante, para abrirla desde el celular, alcanzaría con escuchar en la IP de la
compu en vez de 127.0.0.1 y pedir un PIN: el control por código secreto (X-Token)
ya está pensado para eso. Por ahora no se hace.
"""
import argparse, os, secrets, sys, tempfile, threading, time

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
    else:
        archivo_grupos = None

    import luces_lib
    from grupos import Grupos, accion_grupo

    LUCES = luces_lib.LUCES
    NoResponde = luces_lib.NoResponde
    SinColor = luces_lib.SinColor
    POR_NOMBRE = {luz.nombre: luz for luz in LUCES}
    # Una orden por vez por luz: las Tuya rechazan dos conexiones al mismo tiempo
    CANDADOS = {luz.nombre: threading.Lock() for luz in LUCES}
    CANDADO_GRUPOS = threading.Lock()

    nombres = [luz.nombre for luz in LUCES]
    grupos = Grupos(nombres, archivo=archivo_grupos) if archivo_grupos else Grupos(nombres)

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
        # Acepta "#rrggbb" (lo que da el selector de color de la página)
        texto = str(datos.get("color", ""))
        if len(texto) != 7 or texto[0] != "#":
            raise ValueError("Color inválido")
        try:
            return tuple(int(texto[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            raise ValueError("Color inválido")

    def texto_falla(e):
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
            return lambda: luz.color(r, g, b)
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
             "tiene_color": bool(getattr(luz, "tiene_color", True))}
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
                    luz.color(*valor)

        fallas, salteadas = accion_grupo(luces, orden, necesita_color=accion == "color")
        return jsonify(fallas=fallas, salteadas=salteadas, desconocidas=desconocidas)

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
