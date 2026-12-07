import sys, json, subprocess, tinytuya

MAGIC_IP = "192.168.0.80"

# Luces Tuya: nombre en devices.json y versión del protocolo
TUYA = {
    "velador": ("velador", 3.4),
    "techo": ("Smart Music Strip Light", 3.3),
}

def magic(*args):
    subprocess.run([sys.executable, "-m", "flux_led.fluxled", MAGIC_IP, *args])

def tuya(nombre):
    nombre_json, version = TUYA[nombre]
    with open("devices.json") as f:
        d = next(x for x in json.load(f) if x["name"] == nombre_json)
    luz = tinytuya.BulbDevice(d["id"], d["ip"], d["key"])
    luz.set_version(version)
    return luz

if len(sys.argv) < 3:
    print("Uso: python luces.py <magic|velador|techo> <on|off|color> [R G B]")
    sys.exit()

nombre, accion, *resto = sys.argv[1:]

if nombre == "magic":
    if accion == "on":
        magic("--on")
    elif accion == "off":
        magic("--off")
    elif accion == "color":
        magic("-c", ",".join(resto))
elif nombre in TUYA:
    luz = tuya(nombre)
    if accion == "on":
        print(luz.turn_on())
    elif accion == "off":
        print(luz.turn_off())
    elif accion == "color":
        r, g, b = map(int, resto)
        print(luz.set_colour(r, g, b))
else:
    print("No conozco esa luz:", nombre)