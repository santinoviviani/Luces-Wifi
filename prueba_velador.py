import json, time, tinytuya

with open("devices.json") as f:
    dispositivos = json.load(f)

d = next(x for x in dispositivos if x["name"] == "velador")
luz = tinytuya.BulbDevice(d["id"], d["ip"], d["key"])
luz.set_version(float(d.get("ver", 3.3)))

luz.turn_off()
time.sleep(3)
luz.turn_on()