import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))  # para importar los módulos de la raíz
import json, time, tinytuya

with open("devices.json") as f:
    dispositivos = json.load(f)

d = next(x for x in dispositivos if x["name"] == "velador")
print("IP:", d.get("ip"), "| version:", d.get("ver"))

luz = tinytuya.BulbDevice(d["id"], d["ip"], d["key"])
luz.set_version(float(d.get("ver") or 3.3))

print("Estado:", luz.status())
print("Apagando:", luz.turn_off())
time.sleep(3)
print("Prendiendo:", luz.turn_on())