import sys, json, subprocess, tinytuya

MAGIC_IP = "192.168.0.80"

def magic(*args):
    subprocess.run([sys.executable, "-m", "flux_led.fluxled", MAGIC_IP, *args])

def velador():
    with open("devices.json") as f:
        d = next(x for x in json.load(f) if x["name"] == "velador")
    luz = tinytuya.BulbDevice(d["id"], d["ip"], d["key"])
    luz.set_version(3.4)
    return luz

if len(sys.argv) < 3:
    print("Uso: python luces.py <magic|velador> <on|off|color> [R G B]")
    sys.exit()

nombre, accion, *resto = sys.argv[1:]

if nombre == "magic":
    if accion == "on":
        magic("--on")
    elif accion == "off":
        magic("--off")
    elif accion == "color":
        magic("-c", ",".join(resto))
elif nombre == "velador":
    luz = velador()
    if accion == "on":
        luz.turn_on()
    elif accion == "off":
        luz.turn_off()
    elif accion == "color":
        r, g, b = map(int, resto)
        luz.set_colour(r, g, b)
else:
    print("No conozco esa luz:", nombre)