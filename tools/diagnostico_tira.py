import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import json, time, tinytuya

with open("devices.json") as f:
    dispositivos = json.load(f)

d = next(x for x in dispositivos if x["name"] == "Smart Music Strip Light")
print("IP:", d.get("ip"))

for v in (3.3, 3.4, 3.5, 3.2, 3.1):
    luz = tinytuya.BulbDevice(d["id"], d["ip"], d["key"])
    luz.set_version(v)
    estado = luz.status()
    print("Version", v, "->", estado)
    if "Error" not in estado:
        print(">>> Funciona con la version", v)
        luz.turn_off()
        time.sleep(3)
        luz.turn_on()
        break