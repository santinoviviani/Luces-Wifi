# Luces WiFi: spec

## Qué es
Una sola app para controlar todos mis controladores de luces wifi, sin anuncios y sin nube si se puede.

## Por qué
Hoy uso varias apps y cada una maneja solo algunos controladores.

## Mis controladores
- Controlador 1: Magic Home (control local por red)
- Controlador 2: SmartLife / Tuya (control local con clave)

## Qué tiene que poder hacer (versión 1)
- Prender y apagar cada luz
- Cambiar brillo
- Cambiar color (si la luz lo permite)
- Ver todas las luces en una sola lista

## Qué NO va a hacer (por ahora)
- Rutinas ni horarios
- Control desde afuera de mi casa
- Cuentas de usuario

## Cómo sé que está terminada
Puedo prender, apagar y cambiar el color de todas mis luces desde una sola pantalla.

## Estado actual (lo que ya funciona)

- Magic Home: control local con flux_led (prender, apagar, color).
- Velador (SmartLife/Tuya): control local con tinytuya, protocolo 3.4.
- Luz del techo, "Smart Music Strip Light" (SmartLife/Tuya): control local, protocolo 3.3.
- Las claves de Tuya están en devices.json, que nunca se sube a GitHub.

## Versión 2: ventana con botones

Una ventana de escritorio (tkinter) que reemplaza los comandos de luces.py.

Qué tiene que tener:
- Una fila por cada luz: Magic Home, velador y techo.
- Botones Prender y Apagar en cada fila.
- Un botón para elegir color en cada luz (selector de color de Windows).
- Botón "Apagar todas": guarda el estado de cada luz (prendida o apagada, color, brillo) y las apaga.
- Botón "Prender todas": devuelve cada luz al estado que se guardó. Si una luz ya estaba apagada antes, sigue apagada.
- El estado guardado se escribe en un archivo (estado_luces.json), así sigue ahí aunque cierre la ventana o apague la compu. Al abrir la app, lo lee.
- Si una luz no responde (por ejemplo, apagada desde la pared), mostrar "No responde" y no trabarse.

## Mejoras para después
- Rueda de colores tipo arcoíris, dibujada en la propia ventana.

## Qué NO tiene que hacer todavía
- Comedero (funciona a batería, va por la nube de Tuya).
- La luz de la pieza de mi hermano (está en su cuenta de SmartLife).
- Horarios ni automatizaciones.

## Cómo sé que está terminada
Puedo prender, apagar y cambiar el color de las tres luces desde la ventana, y apagar y prender todas recuperando cómo estaban.

## Versión 3: grupos y rediseño

Estado al abrir:
- Al abrir la app, cada luz muestra si está Prendida, Apagada o No responde, y los controles de brillo y modo arrancan con el valor real.

Grupos:
- Un grupo es un conjunto de luces con un nombre. Una luz puede estar en más de un grupo.
- Grupo inicial: Pieza (Velador, Techo y Cama).
- Cada grupo tiene Prender, Apagar, Color y Brillo, que actúan sobre todas sus luces. Si una luz no responde, el grupo sigue con las demás y avisa cuál falló.
- Se pueden crear, renombrar y borrar grupos desde la app, eligiendo las luces con casillas.
- Los grupos se guardan en grupos.json (solo nombres de luces, sin claves) y siguen ahí al cerrar la app. grupos.json va en el .gitignore.

Diseño:
- Tema oscuro, con una tarjeta por grupo y una por luz, botones grandes y un indicador de color de prendida, apagada o no responde.
- El código de las luces (luces_lib.py) no cambia de comportamiento.

Fuera de la versión 3: el foco y el comedero del living, la rueda de colores, escenas y música, horarios.

## Cómo sé que está terminada (versión 3)
Puedo crear un grupo, prenderlo, apagarlo y cambiarle color y brillo de una sola vez, cerrar y abrir la app y que el grupo siga ahí, y ver de un vistazo qué luces están prendidas.

## Versión 4: moods, temporizadores y programación

- Moods: un mood es un nombre más el estado de varias luces (prendida o apagada, color o blanco, brillo). Se crean guardando el estado actual de las luces y se aplican de un toque. Se guardan en moods.json (sin claves, en el .gitignore).
- Temporizadores: "apagar o prender esta luz o grupo en X minutos". Los cuenta la app, así que tiene que estar abierta.
- Programación: acciones que se repiten (todos los días, o días elegidos) a una hora: prender, apagar o aplicar un mood, sobre una luz o un grupo. Se guardan en programacion.json. Corren mientras la app esté abierta.
- Limitación conocida: si la compu o la app están apagadas, nada se ejecuta. Una solución con un aparato siempre prendido queda como mejora futura.

Orden de trabajo: estado al abrir, grupos, moods, temporizadores y programación, y recién después la interfaz nueva (la tecnología de la interfaz se decide al llegar ahí).

## Versión 5 (idea): ver y editar horarios de las apps originales

- Ver en una sola pantalla los horarios de todas las luces. La Magic Home se lee con flux_led (-t). Las luces Tuya, por la API de horarios de la nube de Tuya (hay que probar permisos y plan).
- Crear o editar horarios simples (prender o apagar a una hora, ciertos días). Las rutinas complejas (como el apagado gradual de SmartLife) siguen en la app original.
- La Magic Home admite 6 horarios y hoy están todos ocupados: la app nunca pisa uno sin mostrarlo y pedir confirmación.
- La app no ejecuta los horarios, solo los manda: los ejecutan las luces y Tuya, así que siguen andando con la compu apagada.

Decisiones tomadas (versión 5):
- Magic Home: los horarios y el reloj se leen con la API de Python de flux_led (WifiLedBulb: getClock y la lectura de horarios), no con la línea de comandos (-t). El resto del control de la Magic Home sigue igual.
- La sección "Horarios" está siempre visible. Arriba, "Programación por grupos" (botón "Armar programación", todavía deshabilitado: "Próximamente"). Debajo, un bloque por luz con horarios, en orden alfabético, cerrado al abrir la app: encabezado con nombre, resumen ("6 horarios · 5 activos", y en la que tiene planes "· N planes"; antes de leer, "tocá para ver") y una flecha. Cada luz se lee solo al abrir su bloque por primera vez o con su "Leer de nuevo" (con el candado de la luz), nunca sola al abrir la app. Releer o escribir no cierra el bloque.
- Se muestran 6 lugares fijos por Magic Home, con hora (24 horas), días (de lunes a domingo, o "Una vez" con la fecha), acción y si está activo, más el reloj de la luz comparado con el de la compu.
- Lo que no se entienda se muestra como "no se pudo interpretar", sin adivinar.
- Claves de la nube de Tuya: en %APPDATA%\LucesWifi\tuya_nube.json, fuera del repo (todavía sin implementar).

Etapas:
1. Magic Home, solo lectura (horarios y reloj). Hecha: sin botones para escribir ni para poner en hora.
2. Magic Home: poner en hora, con confirmación. Hecha (probada con la demo): botón "Poner en hora" junto al reloj; la confirmación muestra la diferencia de la última lectura y avisa que los horarios guardados se disparan según la hora nueva. Usa setClock() de flux_led y vuelve a leer el reloj.
3a. Magic Home: editor y "Revisar". Hecha (probada con la demo): botón "Editar" en cada lugar (hora en 24 horas, días, prender con color y brillo, prender como estaba (modo "default" de flux_led, sin color), blanco cálido si el controlador informa canal blanco, apagar). "Revisar" relee la luz, cancela si los horarios cambiaron desde la lectura, simula el envío con la misma función de flux_led que usa sendTimers (sobre copias, sin mandar nada) y muestra "Antes → Después", qué se corre de lugar y qué se borra. Bloquea si un horario que no se toca no quedaría idéntico byte a byte (dice cuál y qué bytes cambian) o si se borraría sin estar vencido. Un lugar marcado como inactivo pero con datos guardados (por ejemplo, pausado desde la app original) se muestra como "Desactivado (con datos)" y también bloquea si se perdería: flux_led no conserva los horarios inactivos, los manda vacíos. Todavía no escribe.
3b. Magic Home: escribir horarios, con respaldo, aviso de qué se pisa y confirmación. Escribir: hecho (probado con la demo). Con el candado de la luz: relee y cancela si cambió, vuelve a simular y cancela si hay bloqueos o si el resultado no es el confirmado, guarda el respaldo en respaldos_horarios/ (si no se puede, no escribe), manda una copia de la lista con sendTimers y relee para verificar ("Listo", "no recibió el cambio", "quedó distinta en los lugares…" o "no se pudo verificar"). Restaurar desde el respaldo: hecho (probado con la demo). Lista los 20 respaldos más recientes de la luz (y cuántos hay), con los mismos controles que escribir; antes de restaurar guarda un respaldo de cómo está ahora. La app nunca borra respaldos. Pantalla quitada por ahora: el botón y el diálogo de Restaurar no se muestran (el código queda guardado y desactivado en app.js e index.html, ver conectarRestaurar); va a ir en un menú de configuración. La lógica sigue igual: respaldos.py, las rutas /respaldos y el respaldo automático antes de cada escritura. Incluye "Restaurar desde el respaldo" con los mismos controles (puede ir en una etapa 3b, pero antes de escribir nada real). respaldos_horarios/ va al .gitignore antes de crear el primer respaldo. Si la comparación byte a byte bloquea las ediciones, no se usan funciones internas de flux_led: se muestra qué horario y por qué, y se decide antes de seguir.
3c. Magic Home: pausa normal (hecho, probado con la demo). Interruptor Activo/Pausado en cada horario. Pausar guarda una copia exacta en %APPDATA%\LucesWifi\horarios_pausados.json (antes de escribir) y quita el horario de la luz con los controles de escribir; se muestra en "Pausados (guardados en la app, no están en la luz)". Reactivar lo escribe en el primer lugar libre (puede quedar en otro lugar: flux_led corre los horarios) y recién verificado lo saca del archivo; sin lugar libre avisa y no hace nada. No se pausan los no interpretados, los desactivados por la app original, los de una vez vencidos ni los que flux_led no podría reescribir idénticos. Si el archivo está dañado avisa y no pausa ni reactiva (no lo pisa); si falta y hay pausas en los respaldos, avisa que se pueden recuperar desde Restaurar. "Solo esta vez": hecho (probado con la demo). Al pausar se elige "Solo esta vez" o "Hasta que lo reactive" (los de una sola vez, solo lo segundo). Próximo disparo según el reloj de la luz, con día y fecha, y aviso de que el día de la semana del controlador no se puede leer. Forma B (varios días): LedTimer(crudo) + setRepeatMask sin ese día; si toBytes no da el original con solo el byte 7 cambiado, se detiene y muestra los bytes (no cae a la forma A). Forma A (un día): se quita como la pausa normal. Vuelve solo, con respaldo, si la app está abierta pasada esa hora (hora de la compu, un minuto después) y se cumplen las tres: la luz sigue como quedó al pausar (huella), la simulación no tiene bloqueos y (A) hay lugar libre. Si no, lo muestra con el motivo y queda "Reactivar ahora". Lo que venció con la app cerrada no vuelve solo: al abrir la app se avisa (solo leyendo el archivo de pausados) y se pide el OK.
Flujo rediseñado (hecho, probado con la demo): apagar el interruptor muestra en la misma fila "Solo esta vez" y "Hasta que lo reactive"; tocar una lo hace, sin "Antes → Después" ni botón de confirmar (Esc o un toque afuera lo deja activo). Los resguardos corren igual en el servidor (releer y comparar la huella, simular, comparar byte a byte, respaldo antes de escribir, verificar); solo se abre un diálogo si hay un bloqueo, la luz cambió, no hay lugar o la luz quedó distinta. Si salió bien no aparece ningún mensaje: la fila pasa a verse apagada (gris, como una luz apagada) y dice "Apagado", o "Apagado solo esta vez · vuelve jue 10/12 19:35 (reloj de la luz)" (la fecha es la del próximo disparo según el reloj de la luz; al pasar el mouse explica que el día de la semana del controlador no se puede leer). Si no va a volver solo: "Apagado solo esta vez · no vuelve solo: tocá el interruptor para reactivarlo", con el motivo en chico. Si flux_led borraría un horario de una sola vez ya vencido, antes pregunta ("¿Seguir?"); la confirmación vale solo para esos lugares. Reactivar es un toque en el interruptor, sin confirmación; vuelve a su lugar original si está libre, si no al primero libre. La tabla va ordenada por hora (los apagados entre los demás, también los que no están en la luz); la columna Lugar es discreta, y los lugares vacíos son una sola línea ("2 lugares libres", con "Agregar").

Edición de la Cama igual que las Tuya (hecho, probado con la demo y pruebas sin red): cada fila muestra solo hora, días e interruptor (sin columna Lugar ni botón "Editar"); tocar la fila (o Enter) abre la misma ventana que las Tuya, con hora, días (al menos uno) y acción: Prender con color (color y brillo), Prender como estaba o Apagar (sin Blanco cálido: la Cama es RGB), y los botones Borrar, Cerrar y Guardar. Guardar es la confirmación: sin "Revisar". Los resguardos corren igual, en silencio (releer y comparar la huella, simular con flux_led, comparar byte a byte los demás, respaldo antes de escribir, copia de la lista, verificación). Solo interrumpe si hay un bloqueo, una huella distinta o la luz quedó distinta (lo dice en la ventana y no escribe, o muestra qué difiere), o si la escritura corre lugares, borra un vencido de una sola vez o pisa un horario: entonces muestra un "Antes → Después" corto, con solo lo que cambia, y pide «Confirmar». Arriba de la tabla, "Poner en hora" y "+ Horario": con lugar libre usa el primero; con los 6 ocupados dice "(sin lugar libre)", hace elegir cuál reemplazar y siempre pide confirmar ("Se pisa el lugar N: … → …", botón "Reemplazar el de las HH:MM"). Borrar pregunta "¿Borrar el horario de las 19:30? Se puede recuperar desde el respaldo, pero no desde acá" (con la tabla si corre otros lugares) y deja ese lugar vacío: rutas /horarios/borrar/revisar y /horarios/borrar, con los mismos resguardos que editar (horarios.simular_borrar). Apagar pregunta "¿Solo esta vez?" Sí / No, como en las Tuya (Sí = solo esta vez, No = hasta que lo reactive). Restaurar desde un respaldo sigue oculto.
Arreglo (pausa de más en la Cama): la verificación después de escribir relee hasta dos veces más (cada 1,5 s) si la luz todavía no muestra lo esperado, antes de decir "no recibió" o "quedó distinta". Al leer los horarios (con el candado de la luz y una lectura recién hecha), se borran del archivo las pausas que quedaron de más: la luz ya tiene el original idéntico (más copias que las que quedaron al pausar, campo copias_en_luz) y, en la forma B, ya no tiene el horario sin el día. Solo toca el archivo, nunca la luz. Si la luz quedó bien pero falló algo del archivo de pausados, se muestra igual.
4. Tuya: permisos en la plataforma y archivo de claves. Preparado (falta que lo confirme corriendo el script): tuya_nube.example.json en el repo con valores falsos (region, access_id, access_secret); el real va en %APPDATA%\LucesWifi\tuya_nube.json, fuera del repo, y está en las reglas (AGENTS.md, .claude/settings.json, .gitignore). leer_horarios_tuya.py lee (solo lee) los horarios de una luz por la nube con GET /v2.0/cloud/timer/device/{id} (servicio Device Timer de la plataforma de Tuya), pasando las claves explícitamente a tinytuya.Cloud; se frena si falta el archivo (no usa tinytuya.json), dice cuántos horarios devolvió y distingue "0 horarios" de un error de permisos. No muestra claves, IDs ni la respuesta cruda. La lectura dentro de la app es la etapa 5.
5. Tuya: lectura. Hecho (falta probarlo con la nube real): en Horarios, una tarjeta por luz Tuya, de solo lectura, con hora, días, acción (Prender/Apagar; cualquier otra función, "Otro (editar en SmartLife)") y activo (el mismo interruptor de la Cama, deshabilitado: muestra el estado y todavía no cambia nada); los de una sola vez ya pasados, "Vencido" (comparado con la hora de la compu: se asume la misma zona horaria). nube_tuya.py lee la nube (claves de tuya_nube.json, tiempo límite de 10 s, conexión guardada mientras la app está abierta) y horarios_tuya.py interpreta la respuesta, sin IDs hacia la pantalla. Se lee solo al desplegar Horarios o con "Leer de nuevo", con el candado de la luz. Editar, pausar, respaldos y reloj responden "solo lectura" para las Tuya. Demo: Escritorio con horarios de nube simulados y Balcón con error de permisos.
   Investigación aparte (planes de sueño y despertar de SmartLife): leer_sueno_tuya.py lee los datos 30 rhythm_mode, 31 sleep_mode y 32 wakeup_mode (Raw) del Velador, solo lectura (en el Velador llegan por la nube; la red local no los informa). Formato confirmado con la primera lectura: cabecera 00 + cantidad; sueño con planes de 11 bytes y despertar con planes de 12 (activado, días con bit 0 = domingo, transición ×5 min, hora, minuto, tono en centenas y resto, saturación, valor, brillo, temperatura y, en el despertar, duración ×5 min). En el despertar la hora guardada es el pico: inicio = hora − transición y fin = hora + duración (0 = OFF, no se apaga sola); en el sueño la hora es el inicio y fin = hora + transición. En color el brillo es el «valor». Sin confirmar todavía: tono por encima de 0°, brillo B y temperatura (¿modo blanco?), byte de activado, una sola vez, Customize apagado y más de un plan de sueño. Se confirman con --prueba (guarda la captura «antes», recuerda copiar la de los planes reales fuera del repo y usa un plan de prueba que se crea y borra en SmartLife). rhythm_mode (biorritmo) queda afuera.
5b. Tuya: planes de sueño y despertar en Horarios, solo lectura. Hecho (falta probarlo con el Velador real): en la tarjeta del Velador, debajo de sus horarios, tablas «Despertar» y «Sueño» con horario inicio ~ fin, chips de días, transición («Sube en 10 min · queda 1 h», «no se apaga sola», «Se apaga en 30 min»), color (muestra y brillo) e interruptor de activo deshabilitado. Los planes en modo blanco, de una sola vez o con un estado desconocido muestran «Editar en SmartLife» en vez del color. planes_tuya.py tiene el formato confirmado (lo usan la app y los scripts); el servidor lee el estado por la nube (GET /v1.0/devices/{id}/status, con el candado de la luz) solo para las luces marcadas con planes (el Velador, en luces_lib.py) y manda a la pantalla solo las filas y una huella de cada valor (nunca los bytes). Si los planes fallan, el error queda en su bloque y los horarios se ven igual. Demo: Escritorio con un sueño y tres despertares (uno en modo blanco).
   Escritura de los planes (más adelante, sin implementar): por la nube, POST /v1.0/iot-03/devices/{id}/commands (IoT Core, Device Control). El primer intento manda de vuelta exactamente el valor que ya tiene la lámpara y se comprueba que SmartLife muestra los mismos planes; recién después, un cambio mínimo en un plan de prueba. Siempre con la captura «antes» y un botón para volver a ella.
   escribir_sueno_tuya.py (script, todavía fuera de la app): --reenviar-igual manda de vuelta el valor actual de sleep_mode o wakeup_mode (un dato por vez) y --restaurar <captura> manda el de una captura. Antes de enviar: comprueba que el dato esté en «functions», guarda la captura «antes» (recuerda copiarla fuera del repo), muestra dato, largo, hex y planes, y pide escribir ENVIAR. Manda una sola vez (Send Command, Base64); si la nube da error lo muestra sin claves y no reintenta. Después relee hasta 3 veces y dice si coincide o qué bytes difieren, con el comando de --restaurar listo. Primera prueba real: --reenviar-igual con sleep_mode. Cambiar un campo: --plan N con uno solo de --hora, --dias, --transicion, --tono, --saturacion o --brillo (el «valor»); arma el valor completo cambiando solo los bytes de ese campo (comprueba que el resto quede idéntico), muestra antes → después en hex y en lectura con lo que cambia resaltado, y al releer dice cuántos bytes difieren de lo esperado. Protección: el plan 1 de sueño, cualquier plan de despertar y los que coinciden con conocidos.json se niegan sin --es-un-plan-real. El plan de prueba es el 2 de sueño.
5c. Tuya: apagar, prender y editar los planes del Velador en la app (parte 1). Hecho (falta probarlo con el Velador real). Las filas de los planes muestran solo horario (inicio ~ fin), días e interruptor; tocar la fila abre la ventana del plan, con inicio, días, transición (5 a 120 min, de 5 en 5), duración en los despertares (0 = no se apaga sola, hasta 120), saturación y brillo editables. Al cambiar la transición queda fijo el inicio. El tono se ve pero no se edita (TONO_EDITABLE en planes_tuya.py, listo para habilitarlo); en modo blanco el color dice «editar en SmartLife»; los de una sola vez o con estado desconocido se editan todo en SmartLife. Guardar es la confirmación: se validan rangos, al menos un día y que el plan empiece y termine dentro del día. Interruptor: apagar pregunta en la fila «¿Solo esta vez?» (Sí / No); prender es un toque. Apagar o prender cambia solo el byte de activado (01/00). «Solo esta vez» vuelve al final del próximo disparo + 1 minuto (el que esté andando cuenta como próximo); los pendientes van en %APPDATA%\LucesWifi\pausas_tuya.json (sin claves ni IDs: luz, dato, contenido del plan sin el byte de activado y hora de vuelta). Con la app abierta los reactiva el servidor (cada 30 s), buscando el plan por contenido: si no está o hay dos iguales, no toca nada y la fila dice «no vuelve solo, tocá el interruptor»; lo mismo si a esa hora la app estaba cerrada. Resguardos en silencio, con el candado de la luz: releer de la nube, comparar la huella con la de la pantalla (si cambió, no escribe y avisa), cambiar solo los bytes de ese plan y comprobar que el resto quede idéntico, respaldo con la captura «antes» en respaldos_horarios/, mandar una vez (POST commands) y releer hasta 3 veces. Si algo falla se avisa, con «Volver a como estaba» cuando ya se mandó. La parte 2 (los horarios simples de la nube) está en 5d.
5d. Tuya: horarios simples de la nube (Velador y Techo) en la app (parte 2). Hecho (falta probarlo con las luces reales; la prueba real de las llamadas fue con el Velador, con escribir_horarios_tuya.py). Filas: hora, días e interruptor (estilo de los botones de las luces). Apagar uno semanal pregunta en la fila «¿Solo esta vez?» (Sí / No); los de una sola vez se apagan sin pregunta; prender es un toque. «Solo esta vez»: se apaga (PUT .../state) y la app lo prende al minuto siguiente del próximo disparo, si está abierta (cada 30 s); si no, queda apagado y la fila dice «no vuelve solo, tocá el interruptor». Las pausas van en pausas_tuya.json (dato «horario», reconocidas por una huella de hora, días, acción y nombre; sin IDs). Tocar la fila abre la ventana: hora, días (sin días = una sola vez, la próxima vez a esa hora) y Prender o Apagar; Guardar manda el horario completo (PUT) y, como editar lo reactiva, si estaba apagado lo vuelve a apagar. Los que hacen algo más que prender o apagar se editan en SmartLife (desde la app se prenden, apagan o borran). «+ Horario» crea uno con el nombre fijo «LucesApp» y la zona horaria de los demás horarios de la luz (si no hay ninguno, se crea el primero en SmartLife); no hay campo de nombre. Al editar, el nombre va tal como está (vacío si lo está); si la nube lo rechaza (40004001) no cambia nada y se avisa «editalo en SmartLife». Borrar pide confirmación en la ventana («No se puede deshacer») y borra uno solo (DELETE .../batch con su ID); «borrar todos» está bloqueado en nube_tuya. Resguardos en silencio, con el candado de la luz: releer, comparar la huella de la lista con la de la pantalla (si cambió, no escribe y avisa), respaldo con la lista «antes» en respaldos_horarios/, mandar cada pedido una vez, releer hasta 3 veces, y «Volver a como estaba» (o «Apagarlo», «Borrarlo») si algo no quedó. La pantalla nunca recibe IDs: cada fila va por su lugar en la lista, que vale con la huella.
6. Tuya: crear, editar y activar. (Hecho en 5c y 5d.)

### Programación grupal
- Una programación grupal tiene un nombre, un grupo, hora, días y una acción: prender, apagar o aplicar un mood.
- La app la guarda y la convierte en un horario individual en cada luz del grupo (en la Magic Home, un lugar de sus 6; en las Tuya, un horario en la nube). Las luces los ejecutan solas, con la compu apagada.
- Antes de guardar, la app muestra cuántos lugares consume y cuáles pisaría, y pide confirmación. Si una luz falla, avisa cuáles quedaron escritas y ofrece reintentar o deshacer.
- La app recuerda qué horarios forman cada programación (en un archivo local, sin claves, ignorado por git) y avisa si alguno fue cambiado desde afuera.
- Cada luz usa su propio reloj, así que puede haber unos segundos de diferencia entre ellas.

Orden: edición de la Magic Home, lectura y edición de las Tuya, y recién después la programación grupal.
