# Reglas del proyecto

- Lenguaje: Python 3
- Es una app personal para controlar luces wifi en mi red local
- Librerías previstas: flux_led (Magic Home) y tinytuya (SmartLife)
- La spec de la versión actual está en SPEC.md

## Reglas fijas (siempre)

- Nunca abrir, leer, editar ni mostrar devices.json, snapshot.json, estado_luces.json, grupos.json, moods.json, config_local.json, horarios_pausados.json ni tuya_nube.json (estos dos en %APPDATA%\LucesWifi\): tienen claves o datos privados. Si hace falta saber su formato, preguntarme.
- Nunca hacer commit ni push: los hago yo con GitHub Desktop.
- No ejecutar comandos que manden órdenes a las luces reales: las pruebo yo. Para probar, usar --demo (luces simuladas).
- Nunca escribir claves, IDs ni IPs en el código ni en la salida.
- Antes de modificar código, explicar el plan en pocas líneas y esperar mi OK.
- Cambios chicos, uno por vez. Decirme qué probaste y qué no.
- Si algo no cuadra entre el pedido, la spec y el código, preguntar en vez de suponer.
- Pedir permiso antes de instalar cualquier paquete y decirme cuál es.

## Estructura de archivos

- `app.py`: punto de entrada. Abre la interfaz web en una ventana propia de Edge (modo app).
- `servidor.py`: servidor local (solo 127.0.0.1) que sirve la carpeta `web/` y habla con las luces.
- `web/`: la interfaz (`index.html`, `app.js`, `estilos.css`).
- `luces_lib.py`: control de las luces reales (lee devices.json).
- `luces_demo.py`: luces simuladas; no lee devices.json ni manda nada a la red.
- `respaldos.py`: guarda los respaldos de horarios en `respaldos_horarios/` (en el .gitignore) antes de cada escritura.
- `pausados.py`: guarda los horarios pausados de la Magic Home en %APPDATA%\LucesWifi\horarios_pausados.json (no abrir).
- `horarios.py`: interpreta los horarios de la Magic Home (bytes del controlador → pantalla). No se conecta a nada.
- `grupos.py`, `moods.py`: grupos de luces y moods (se guardan en grupos.json y moods.json).
- `app_luces.py`: interfaz anterior de escritorio (tkinter).
- `diagnostico*.py`, `prueba_velador.py`: scripts sueltos de prueba que hablan con luces reales. No ejecutarlos.
- Archivos con datos privados (en .gitignore, no abrir): devices.json, snapshot.json, estado_luces.json, grupos.json, moods.json, config_local.json. Fuera del repo: %APPDATA%\LucesWifi\horarios_pausados.json y %APPDATA%\LucesWifi\tuya_nube.json (claves de la nube de Tuya); tampoco abrir.
- `config_local.example.json`: modelo de config_local.json con valores falsos (este sí se sube).
- `tuya_nube.example.json`: modelo de tuya_nube.json con valores falsos (este sí se sube).
- `leer_horarios_tuya.py`: script que solo lee los horarios de una luz Tuya por la nube, para confirmar permisos. Habla con la nube: no ejecutarlo, lo corro yo.
- `leer_sueno_tuya.py`: script que solo lee los planes de sueño y despertar (datos 30, 31 y 32) de una luz Tuya, por la red local y si no por la nube, y guarda capturas en `capturas_sueno/` (en el .gitignore). Habla con la lámpara y la nube: no ejecutarlo, lo corro yo. `--pedir-reporte` solo con mi aprobación.
- `escribir_sueno_tuya.py`: script que ESCRIBE sleep_mode o wakeup_mode de una luz Tuya por la nube (--reenviar-igual, --restaurar <captura> o --plan N con un solo campo; los planes reales piden --es-un-plan-real), con captura «antes», confirmación escribiendo ENVIAR y relectura. Manda a la lámpara: no ejecutarlo nunca, lo corro yo.

## Cómo se prueba

- `python app.py --demo`: luces simuladas. Es lo único que puede ejecutar el agente.
- `python app.py`: luces reales. Lo ejecuto yo.
