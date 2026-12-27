"""Lee (solo lee) los horarios de una luz Tuya por la nube, para confirmar los permisos.

Uso:  python tools/leer_horarios_tuya.py Velador
      python tools/leer_horarios_tuya.py Techo

Qué hace:
- Toma las claves de %APPDATA%\\LucesWifi\\tuya_nube.json (modelo: tuya_nube.example.json)
  y se las pasa explícitamente a tinytuya.Cloud. Si el archivo falta o está incompleto,
  se frena: no usa un tinytuya.json que haya en la carpeta.
- Toma el ID de la luz de devices.json (a través de luces_lib), sin mostrarlo.
- Hace un solo pedido de lectura: GET /v2.0/cloud/timer/device/{id} (consultar horarios).
  No lista dispositivos, no escribe ni manda nada a las luces.
- Dice cuántos horarios devolvió la nube, y distingue "0 horarios" de un error de permisos.
- Nunca muestra claves, IDs, IPs ni la respuesta cruda.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import json
import os
import sys

REGIONES = {  # las que entiende tinytuya; cualquier otra la mandaría a China sin avisar
    "us": "Western America", "us-e": "Eastern America", "eu": "Central Europe",
    "eu-w": "Western Europe", "in": "India", "sg": "Singapore", "cn": "China",
}
DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"]  # loops empieza en domingo

# Códigos de Tuya que indican falta de permisos (API no autorizada, proyecto sin el servicio,
# dispositivo que no está vinculado al proyecto) y los que indican claves o región mal.
CODIGOS_PERMISO = {1106, 28841101, 28841102, 28841105, 28841106}
CODIGOS_CLAVES = {1004, 1005, 1010, 1011, 1012}
PALABRAS_PERMISO = ("permission", "not subscribed", "not authorized", "no permissions", "unauthorized")
PALABRAS_CLAVES = ("sign invalid", "token invalid", "clientid", "client id", "secret", "token expired")

SALIDA_OK, SALIDA_CONFIG, SALIDA_PERMISOS, SALIDA_OTRO = 0, 1, 2, 3


def frenar(texto, codigo=SALIDA_CONFIG):
    print(texto)
    sys.exit(codigo)


def ruta_claves():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        frenar("No se encontró la carpeta APPDATA de Windows.")
    return os.path.join(appdata, "LucesWifi", "tuya_nube.json")


def leer_claves():
    ruta = ruta_claves()
    if not os.path.isfile(ruta):
        frenar("Falta %APPDATA%\\LucesWifi\\tuya_nube.json. Copiá tuya_nube.example.json ahí "
               "y completá region, access_id y access_secret. No se consultó la nube.")
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        frenar("No se pudo leer tuya_nube.json (¿está bien escrito el JSON?). No se consultó la nube.")
    if not isinstance(datos, dict):
        frenar("tuya_nube.json tiene que ser un objeto con region, access_id y access_secret.")
    region = str(datos.get("region") or "").strip().lower()
    access_id = str(datos.get("access_id") or "").strip()
    access_secret = str(datos.get("access_secret") or "").strip()
    if region not in REGIONES:
        frenar(f"En tuya_nube.json, \"region\" tiene que ser una de: {', '.join(REGIONES)}. "
               "No se consultó la nube.")
    for nombre, valor in (("access_id", access_id), ("access_secret", access_secret)):
        if not valor or set(valor.lower()) == {"x"}:
            frenar(f"En tuya_nube.json falta \"{nombre}\" (o todavía tiene el valor de ejemplo). "
                   "No se consultó la nube.")
    return region, access_id, access_secret


def id_de_luz(nombre):
    try:
        import luces_lib  # lee devices.json y config_local.json; no se conecta a nada
    except Exception as e:
        frenar(f"No se pudo cargar la lista de luces ({type(e).__name__}): revisá devices.json.")
    tuyas = [l for l in luces_lib.LUCES if type(l).__name__ == "LuzTuya"]
    luz = next((l for l in tuyas if l.nombre.lower() == nombre.lower()), None)
    if luz is None:
        frenar(f"No hay una luz Tuya llamada «{nombre}». Las que hay: {', '.join(l.nombre for l in tuyas)}.")
    return luz.nombre, luz.datos[0]


def tapar(texto, secretos):
    """Por si acaso: cualquier clave o ID que aparezca en un texto de Tuya se tapa."""
    texto = str(texto)
    for s in secretos:
        if s:
            texto = texto.replace(s, "…")
    return texto


def tipo_de_error(codigo, mensaje):
    m = (mensaje or "").lower()
    if codigo in CODIGOS_CLAVES or any(p in m for p in PALABRAS_CLAVES):
        return "claves"
    if codigo in CODIGOS_PERMISO or any(p in m for p in PALABRAS_PERMISO):
        return "permisos"
    return "otro"


def explicar_error(codigo, mensaje, secretos):
    mensaje = tapar(mensaje, secretos)
    tipo = tipo_de_error(codigo, mensaje)
    print(f"La nube respondió con un error: código {codigo if codigo is not None else '—'}, «{mensaje}».")
    if tipo == "permisos":
        print("ERROR DE PERMISOS (no es lo mismo que «0 horarios»). Revisá en la plataforma de Tuya:")
        print("  - que el proyecto tenga autorizado el servicio Device Timer (y IoT Core);")
        print("  - que tu cuenta de SmartLife esté vinculada al proyecto (Devices → Link App Account)")
        print("    y que esta luz aparezca en la lista de dispositivos del proyecto;")
        print("  - que la prueba de IoT Core no esté vencida.")
        return SALIDA_PERMISOS
    if tipo == "claves":
        print("Parece un problema de claves o de región: revisá access_id, access_secret y que «region»")
        print("sea el centro de datos del proyecto (el mismo que el de tu cuenta de SmartLife).")
        return SALIDA_CONFIG
    print("No es un error de permisos conocido. Guardá el código y el mensaje para revisarlo.")
    return SALIDA_OTRO


def lista_de_horarios(resultado):
    """La documentación dice que "result" es una lista de horarios. Si viniera agrupada en un
    objeto, se buscan las listas de adentro. Devuelve (lista, forma) o (None, forma)."""
    if isinstance(resultado, list):
        return resultado, "lista"
    if isinstance(resultado, dict):
        juntos = []
        for clave, valor in resultado.items():
            if isinstance(valor, list):
                for x in valor:
                    if isinstance(x, dict) and isinstance(x.get("timers"), list):
                        juntos.extend(x["timers"])  # grupos con horarios adentro
                    elif isinstance(x, dict):
                        juntos.append(x)
        if juntos or any(isinstance(v, list) for v in resultado.values()):
            return juntos, "objeto con " + ", ".join(sorted(resultado))
        return None, "objeto con " + ", ".join(sorted(resultado))
    return None, type(resultado).__name__


def texto_dias(loops, fecha):
    loops = str(loops or "")
    if len(loops) == 7 and set(loops) <= {"0", "1"} and "1" in loops:
        dias = [DIAS[k] for k, c in enumerate(loops) if c == "1"]
        if len(dias) == 7:
            return "todos los días"
        # en orden de lunes a domingo
        dias.sort(key=lambda d: (DIAS.index(d) - 1) % 7)
        return ", ".join(dias)
    fecha = str(fecha or "")
    if len(fecha) == 8 and fecha.isdigit() and fecha != "00000000":
        return f"una vez: {fecha[6:8]}/{fecha[4:6]}/{fecha[0:4]}"
    return f"días sin interpretar ({loops or '—'})"


def texto_acciones(funciones):
    if not isinstance(funciones, list) or not funciones:
        return "sin acciones"
    partes = []
    for f in funciones:
        if isinstance(f, dict):
            partes.append(f"{f.get('code', '?')}={json.dumps(f.get('value'), ensure_ascii=False)}")
    return ", ".join(partes) or "sin acciones"


def mostrar(horarios):
    for k, h in enumerate(horarios, 1):
        if not isinstance(h, dict):
            print(f"  {k}. (formato inesperado)")
            continue
        activo = h.get("enable")
        estado = "activo" if activo is True else "desactivado" if activo is False else "activo: sin dato"
        nombre = f" «{h['alias_name']}»" if h.get("alias_name") else ""
        print(f"  {k}. {h.get('time', '—')} · {texto_dias(h.get('loops'), h.get('date'))} · "
              f"{texto_acciones(h.get('functions'))} · {estado}{nombre}")


def main():
    if len(sys.argv) != 2:
        frenar("Uso: python tools/leer_horarios_tuya.py <nombre de la luz>   (por ejemplo: Velador)")
    region, access_id, access_secret = leer_claves()
    nombre, id_luz = id_de_luz(sys.argv[1])
    secretos = (access_id, access_secret, id_luz)
    print(f"Luz: {nombre} · región: {region} ({REGIONES[region]})")

    import tinytuya
    try:
        # Claves explícitas: tinytuya solo busca tinytuya.json si NO las recibe, y igual
        # se le pasa un archivo que no existe para que nunca use otro.
        nube = tinytuya.Cloud(apiRegion=region, apiKey=access_id, apiSecret=access_secret,
                              configFile=os.devnull)
    except Exception as e:
        frenar(f"No se pudo conectar con la nube de Tuya ({type(e).__name__}). ¿Hay internet?", SALIDA_OTRO)
    if not nube.token:
        # Falló el token: casi siempre claves o región mal (el mensaje viene de Tuya)
        error = nube.error or {}
        print("No se pudo obtener el permiso de acceso (token) de la nube.")
        sys.exit(explicar_error(None, (error.get("Payload") if isinstance(error, dict) else "") or "sin detalle",
                                secretos))

    try:
        r = nube.cloudrequest(f"/v2.0/cloud/timer/device/{id_luz}")
    except Exception as e:
        # El texto de estos errores puede traer la dirección (con el ID): solo el tipo
        frenar(f"Falló el pedido a la nube ({type(e).__name__}).", SALIDA_OTRO)
    if not isinstance(r, dict):
        frenar("La nube no devolvió una respuesta que se pueda leer.", SALIDA_OTRO)
    if "Error" in r and "success" not in r:
        frenar(f"tinytuya no pudo completar el pedido: {tapar(r.get('Error'), secretos)}.", SALIDA_OTRO)
    if r.get("success") is not True:
        sys.exit(explicar_error(r.get("code"), r.get("msg"), secretos))

    horarios, forma = lista_de_horarios(r.get("result"))
    if horarios is None:
        frenar(f"La nube respondió bien, pero con una forma que este script no conoce ({forma}). "
               "No se muestran los datos.", SALIDA_OTRO)
    print("La nube respondió bien (permisos OK).")
    print(f"Horarios en la nube: {len(horarios)}" + (f"   [forma de la respuesta: {forma}]" if forma != "lista" else ""))
    if not horarios:
        print("  (0 horarios: la nube no tiene horarios guardados para esta luz; no es un error)")
    mostrar(horarios)
    sys.exit(SALIDA_OK)


if __name__ == "__main__":
    main()
