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
- `horarios.py`: interpreta los horarios de la Magic Home (bytes del controlador → pantalla) y simula con flux_led editar, borrar, pausar, reactivar y restaurar (sin mandar nada). Amanecer y atardecer (con_fade) quedan guardados sin conectar a la app: la Cama no los ejecuta. No se conecta a nada.
- `horarios_tuya.py`, `planes_tuya.py`: interpretan los horarios y los planes de sueño y despertar de las Tuya (respuesta de la nube → pantalla) y arman lo que se escribe (cuerpos de crear y editar horarios; bytes de los planes). No se conectan a nada.
- `nube_tuya.py`: habla con la nube de Tuya con las claves de tuya_nube.json: lee horarios y estado, y escribe: `mandar_dato` (planes) y `crear_horario`, `editar_horario`, `estado_horario` y `borrar_horario` (uno por vez); los usa el servidor después de sus resguardos. `controlar_pedido` bloquea siempre el «borrar todos los horarios» (DELETE /v2.0/cloud/timer/device/{id} sin /batch) y un borrado sin timer_ids; todo pedido de la app pasa por ahí.
- `pausas_tuya.py`: los planes de sueño y despertar y los horarios simples de las Tuya apagados «solo esta vez», en %APPDATA%\LucesWifi\pausas_tuya.json (sin claves ni IDs).
- `grupos.py`, `moods.py`: grupos de luces y moods (se guardan en grupos.json y moods.json).
- `app_luces.py`: interfaz anterior de escritorio (tkinter).
- `diagnostico*.py`, `prueba_velador.py`: scripts sueltos de prueba que hablan con luces reales. No ejecutarlos.
- Archivos con datos privados (en .gitignore, no abrir): devices.json, snapshot.json, estado_luces.json, grupos.json, moods.json, config_local.json. Fuera del repo: %APPDATA%\LucesWifi\horarios_pausados.json y %APPDATA%\LucesWifi\tuya_nube.json (claves de la nube de Tuya); tampoco abrir.
- `config_local.example.json`: modelo de config_local.json con valores falsos (este sí se sube).
- `tuya_nube.example.json`: modelo de tuya_nube.json con valores falsos (este sí se sube).
- `leer_horarios_tuya.py`: script que solo lee los horarios de una luz Tuya por la nube, para confirmar permisos. Habla con la nube: no ejecutarlo, lo corro yo.
- `leer_sueno_tuya.py`: script que solo lee los planes de sueño y despertar (datos 30, 31 y 32) de una luz Tuya, por la red local y si no por la nube, y guarda capturas en `capturas_sueno/` (en el .gitignore). Habla con la lámpara y la nube: no ejecutarlo, lo corro yo. `--pedir-reporte` solo con mi aprobación.
- `escribir_sueno_tuya.py`: script que ESCRIBE sleep_mode o wakeup_mode de una luz Tuya por la nube (--reenviar-igual, --restaurar <captura> o --plan N con un solo campo; los planes reales piden --es-un-plan-real; --agregar-prueba y --quitar-prueba con --dato despertar suman o sacan un cuarto despertar DE PRUEBA, desactivado (domingo 03:33), después de comparar con la captura «actual» o conocidos.json), con captura «antes», confirmación escribiendo ENVIAR y relectura. Manda a la lámpara: no ejecutarlo nunca, lo corro yo.
- `leer_amanecer_magic.py` (guardado: la Cama no ejecuta amanecer ni atardecer): script que solo lee los 6 horarios de la Magic Home (la misma lectura que hace la app) y muestra byte por byte los de amanecer y atardecer, cómo los entiende flux_led y si los rearmaría idénticos. No escribe nada, pero habla con la luz: no ejecutarlo, lo corro yo. `--simular` no usa la red.
- `escribir_fade_magic.py` (guardado: la Cama no ejecuta amanecer ni atardecer, probado con las pruebas A y B): script que ESCRIBE en la Cama horarios DE PRUEBA de atardecer y amanecer (pruebas A a D: con la luz apagada y prendida), de una sola vez y en el único lugar libre (tiene que ser el último; nunca pisa uno), con el reloj a menos de 1 minuto, captura «antes» en `capturas_fade_magic/` (en el .gitignore; no abrir), ENVIAR antes de cada escritura, relectura comparando byte a byte los otros 5, limpieza entre pruebas, lecturas del estado de la luz, preguntas que se pueden saltear y resumen final. `--prueba B` corre solo esa (o varias: `--prueba BD`). `--limpiar` borra solo los horarios que escribió (según sus capturas), y al arrancar, si quedó uno, ofrece limpiarlo antes de seguir. El resumen dice cuántas lecturas llegaron, qué mostró cada una y cuándo cambió la luz. Escribe en la luz: no ejecutarlo nunca, lo corro yo.
- `escribir_horarios_tuya.py`: script que ESCRIBE en la nube un horario simple DE PRUEBA de una luz Tuya (nombre «PruebaAppLuces»: Apagar, una sola vez, dentro de 7 días): lo crea, desactiva, activa, desactiva, le cambia la hora y lo borra, con captura «antes» en `capturas_horarios_tuya/` (en el .gitignore; no abrir), confirmación ENVIAR en cada paso, relectura y comparación final. Nunca toca los horarios que ya existían. `--limpiar` desactiva y borra el de prueba si quedó. Escribe en la nube: no ejecutarlo nunca, lo corro yo.

## Cómo se prueba

- `python app.py --demo`: luces simuladas. Es lo único que puede ejecutar el agente.
- `python app.py`: luces reales. Lo ejecuto yo.
