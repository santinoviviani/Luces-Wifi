import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import json, time, tinytuya

with open("devices.json") as f:
    dispositivos = json.load(f)

d = next(x for x in dispositivos if x["name"] == "velador")
luz = tinytuya.BulbDevice(d["id"], d["ip"], d["key"])
luz.set_version(float(d.get("ver", 3.3)))

luz.turn_off()
time.sleep(3)
luz.turn_on()