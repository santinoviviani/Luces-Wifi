# tools

Scripts sueltos, que la app no usa. Se corren desde la raíz del repo y cada uno explica arriba qué hace:

```
python tools/leer_comedero.py
```

**Hablan con luces reales o con la nube.** Los `escribir_*` muestran qué van a hacer y piden escribir
ENVIAR antes de cada paso. Buscan las luces por el nombre que tienen en mi casa (Velador, Techo, Living, Cama).

## Para usar

- `armar_instaladores.py`: arma `Hi-lights.exe` y `Hi-lights.apk`. Es el único que no habla con nada.
- `agregar_living.py`: suma a `devices.json` una luz que te compartió otra cuenta de SmartLife (antes pide
  escribir AGREGAR). La guía de la app también las trae.

## Solo leen

- `leer_horarios_tuya.py`: los horarios de una luz Tuya, para confirmar los permisos de la nube.
- `leer_sueno_tuya.py`: los planes de sueño y despertar de una luz Tuya, byte por byte.
- `leer_compartidos.py`: los aparatos que te compartió otra cuenta de SmartLife.
- `leer_comedero.py`: qué acepta el comedero.
- `leer_cama_nube.py`: si la nube de Magic Home ve la luz.
- `leer_amanecer_magic.py`: los horarios de amanecer y atardecer de la Magic Home.

## Cambian cosas

- `escribir_horarios_tuya.py`: crea, cambia y borra un horario de prueba.
- `escribir_color_tuya.py`: prueba si una luz Tuya acepta color en los horarios. Prende la luz.
- `escribir_sueno_tuya.py`: cambia los planes de sueño y despertar.
- `escribir_cama_nube.py`: maneja la Magic Home por su nube y la deja como estaba.
- `escribir_fade_magic.py`: prueba amanecer y atardecer en la Magic Home. En la mía no andan.
