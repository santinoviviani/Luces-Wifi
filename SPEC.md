# Hi-lights: spec

Resumen al 26/12/2026 (0.34): anda en Windows y en Android, con luces, grupos, moods, horarios, programaciones y el
comedero, en casa y afuera, y con la compu y el celular vinculados.

**Lo que falta probar con aparatos reales:** una luz solo blanca, y «Solo esta vez» en las comidas del comedero.
**Lo que falta averiguar:** si el Techo acepta color en los horarios. **Lo que falta hacer:** el iPhone.

Lo de abajo queda como historia, en el orden en que se hizo: si una versión dice que algo «no se hace» o «falta
probarlo», puede estar hecho y probado después.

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
- La sección "Horarios" está siempre visible. Arriba, "Programación por grupos" (botón "Armar programación", crea un mismo horario en varias luces). Debajo, un bloque por luz con horarios, en orden alfabético, cerrado al abrir la app: encabezado con nombre, resumen ("6 horarios · 5 activos", y en la que tiene planes "· N planes"; antes de leer, "tocá para ver") y una flecha. Cada luz se lee solo al abrir su bloque por primera vez o con su "Leer de nuevo" (con el candado de la luz), nunca sola al abrir la app. Releer o escribir no cierra el bloque.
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
   escribir_sueno_tuya.py (script, todavía fuera de la app): --reenviar-igual manda de vuelta el valor actual de sleep_mode o wakeup_mode (un dato por vez) y --restaurar <captura> manda el de una captura. Antes de enviar: comprueba que el dato esté en «functions», guarda la captura «antes» (recuerda copiarla fuera del repo), muestra dato, largo, hex y planes, y pide escribir ENVIAR. Manda una sola vez (Send Command, Base64); si la nube da error lo muestra sin claves y no reintenta. Después relee hasta 3 veces y dice si coincide o qué bytes difieren, con el comando de --restaurar listo. Primera prueba real: --reenviar-igual con sleep_mode. Cambiar un campo: --plan N con uno solo de --hora, --dias, --transicion, --tono, --saturacion o --brillo (el «valor»); arma el valor completo cambiando solo los bytes de ese campo (comprueba que el resto quede idéntico), muestra antes → después en hex y en lectura con lo que cambia resaltado, y al releer dice cuántos bytes difieren de lo esperado. Protección: el plan 1 de sueño, cualquier plan de despertar y los que coinciden con conocidos.json se niegan sin --es-un-plan-real. El plan de prueba es el 2 de sueño. Cuarto despertar (prueba, sin correr todavía): --dato despertar --agregar-prueba manda los 3 de hoy idénticos más un plan de prueba desactivado (byte de activado 00; domingo, pico 03:33, 5 min, no se apaga, color del plan 1) y la cabecera de 3 a 4; --quitar-prueba lo saca. Antes de mandar, el valor de la nube sin el plan de prueba tiene que coincidir con la captura «actual» (o --referencia) byte a byte, o si no hay, con conocidos.json (cantidad, días, inicio y transición); si no, frena y muestra las diferencias. Al releer comprueba que el plan de prueba siga desactivado; si no, avisa en grande y dice cómo apagarlo. Un despertar activo y un segundo plan de sueño son pruebas aparte, con OK.
5c. Tuya: apagar, prender y editar los planes del Velador en la app (parte 1). Hecho (falta probarlo con el Velador real). Las filas de los planes muestran solo horario (inicio ~ fin), días e interruptor; tocar la fila abre la ventana del plan, con inicio, días, transición (5 a 120 min, de 5 en 5), duración en los despertares (0 = no se apaga sola, hasta 120), saturación y brillo editables. Al cambiar la transición queda fijo el inicio. El tono se ve pero no se edita (TONO_EDITABLE en planes_tuya.py, listo para habilitarlo); en modo blanco el color dice «editar en SmartLife»; los de una sola vez o con estado desconocido se editan todo en SmartLife. Guardar es la confirmación: se validan rangos, al menos un día y que el plan empiece y termine dentro del día. Interruptor: apagar pregunta en la fila «¿Solo esta vez?» (Sí / No); prender es un toque. Apagar o prender cambia solo el byte de activado (01/00). «Solo esta vez» vuelve al final del próximo disparo + 1 minuto (el que esté andando cuenta como próximo); los pendientes van en %APPDATA%\LucesWifi\pausas_tuya.json (sin claves ni IDs: luz, dato, contenido del plan sin el byte de activado y hora de vuelta). Con la app abierta los reactiva el servidor (cada 30 s), buscando el plan por contenido: si no está o hay dos iguales, no toca nada y la fila dice «no vuelve solo, tocá el interruptor»; lo mismo si a esa hora la app estaba cerrada. Resguardos en silencio, con el candado de la luz: releer de la nube, comparar la huella con la de la pantalla (si cambió, no escribe y avisa), cambiar solo los bytes de ese plan y comprobar que el resto quede idéntico, respaldo con la captura «antes» en respaldos_horarios/, mandar una vez (POST commands) y releer hasta 3 veces. Si algo falla se avisa, con «Volver a como estaba» cuando ya se mandó. La parte 2 (los horarios simples de la nube) está en 5d.
5d. Tuya: horarios simples de la nube (Velador y Techo) en la app (parte 2). Hecho (falta probarlo con las luces reales; la prueba real de las llamadas fue con el Velador, con escribir_horarios_tuya.py). Filas: hora, días e interruptor (estilo de los botones de las luces). Apagar uno semanal pregunta en la fila «¿Solo esta vez?» (Sí / No); los de una sola vez se apagan sin pregunta; prender es un toque. «Solo esta vez»: se apaga (PUT .../state) y la app lo prende al minuto siguiente del próximo disparo, si está abierta (cada 30 s); si no, queda apagado y la fila dice «no vuelve solo, tocá el interruptor». Las pausas van en pausas_tuya.json (dato «horario», reconocidas por una huella de hora, días, acción y nombre; sin IDs). Tocar la fila abre la ventana: hora, días (sin días = una sola vez, la próxima vez a esa hora) y Prender o Apagar; Guardar manda el horario completo (PUT) y, como editar lo reactiva, si estaba apagado lo vuelve a apagar. Los que hacen algo más que prender o apagar se editan en SmartLife (desde la app se prenden, apagan o borran). «+ Horario» crea uno con el nombre fijo «LucesApp» y la zona horaria de los demás horarios de la luz (si no hay ninguno, se crea el primero en SmartLife); no hay campo de nombre. Al editar, el nombre va tal como está (vacío si lo está); si la nube lo rechaza (40004001) no cambia nada y se avisa «editalo en SmartLife». Borrar pide confirmación en la ventana («No se puede deshacer») y borra uno solo (DELETE .../batch con su ID); «borrar todos» está bloqueado en nube_tuya. Resguardos en silencio, con el candado de la luz: releer, comparar la huella de la lista con la de la pantalla (si cambió, no escribe y avisa), respaldo con la lista «antes» en respaldos_horarios/, mandar cada pedido una vez, releer hasta 3 veces, y «Volver a como estaba» (o «Apagarlo», «Borrarlo») si algo no quedó. La pantalla nunca recibe IDs: cada fila va por su lugar en la lista, que vale con la huella.
6. Tuya: crear, editar y activar. (Hecho en 5c y 5d.)

### Programación grupal (diseño aprobado; en preparación)
- **Con fade: hecho; probado sin red y con --demo, falta el Velador real.** Al marcar una luz que lo acepta (hoy, el Velador) aparece «Fade»: sin fade (como empieza) o de 5 a 120 minutos, de 5 en 5. Debajo, la ventana dice a qué hora empieza y termina cada luz.
  - Con fade la app agrega un plan (despertar al prender, sueño al apagar) sin tocar los que ya había, y al borrar la programación o sacarle el fade lo quita. El color se copia de otro plan del mismo tipo (el tono no se elige desde la app); si no hay ninguno, avisa. Máximo, 4 planes por tipo. Que la lámpara acepte un cuarto despertar o un segundo sueño no está probado: si no lo acepta, la app lo nota al releer y avisa.
  - El plan se reconoce por días, transición, hora y duración: cambiarle el color no lo desconecta de la programación. El fade tiene que empezar y terminar dentro del mismo día.
  - Si cambia entre fade y sin fade, primero se escribe lo nuevo y después se saca lo anterior; si lo nuevo falla, lo anterior queda.
- **Se guarda en segundo plano: hecho.** La ventana se cierra al tocar Guardar y la fila dice «Revisando…», «Guardando…». Si hay algo para confirmar o elegir, o si falló, lo dicen la fila y un aviso abajo, y se abre al tocarlo. Varias programaciones se guardan de a una. Lo que va por la nube tiene su propio candado, así que la luz se puede manejar mientras tanto; en la Cama, una orden puede esperar unos segundos mientras se escriben sus horarios. Cerrar la app a mitad de un guardado pregunta antes.
- **Primera versión, sin fade: hecha y habilitada; probada por Tino con el Velador y el Techo reales; falta la Cama.** Prender es «como estaba» (sin color). Pide al menos un día.
  - Guardar primero revisa: lee todas las luces a la vez y no escribe. Si algo reemplaza un horario, borra uno vencido, falla o el reloj está corrido más de 1 minuto, lo muestra y pide confirmar; si no, guarda directo. Con los 6 lugares de una Magic Home ocupados se elige cuál reemplazar (nunca uno de otra programación); el reemplazado se pierde (queda en el respaldo).
  - Escribe de a una luz, con los mismos resguardos que un horario suelto. Si una falla, las demás siguen: «Reintentar» escribe solo lo que falta y «Deshacer todo» vuelve cada luz a como estaba (solo si sigue como la dejó la app, y mientras la app esté abierta). La fila dice «Falta en…» o «Falta sacarla de…».
  - A la hora de cada programación, con la app abierta, se releen sus luces (a los 3, 20 y 65 segundos, solo lectura) para que la pantalla principal muestre cómo quedaron.
  - Si una luz ya tenía un horario igual, se usa ese (y se borra con la programación). Guardar deja activos los horarios. Un horario pausado en la app (Magic Home) hay que prenderlo antes de cambiar su programación.
- Una sola celda, arriba de Horarios, para programar varias luces a la vez: hora, días, acción (prender o apagar) y qué luces participan. La app escribe un horario o plan en cada luz, que lo ejecuta sola (con la compu apagada).
- La hora es cuándo las luces quedan prendidas (prender) o cuándo empiezan a bajar (apagar).
- Luces con fade (por ahora, solo el Velador): cada una tiene su propio campo de minutos en la celda (el mismo valor por defecto, cambiable por luz). Velador: plan de despertar al prender (la hora guardada es el pico, la de la programación; empieza hora − minutos) o de sueño al apagar (la hora guardada es el inicio, la de la programación). Se cuentan los planes libres (3 de 4 despertares y 1 de sueño).
- Luces sin fade: la Cama y el Techo. En la celda muestran «sin fade: prende y apaga de golpe», sin campo de minutos, y se programan con horarios simples (la Cama, un lugar de sus 6; el Techo, un horario de la nube). La Cama no usa amanecer ni atardecer: probado en la Cama real (escribir_fade_magic.py, pruebas A y B), el controlador RGB no los ejecuta (no prendió estando apagada ni cambió estando prendida en rojo).
- Cuándo actúan las luces sin fade: prender, a la hora de la programación (cuando las que tienen fade llegan al máximo). Apagar, cuando termina la última luz con fade: la hora de la programación más los minutos de la luz con fade que más tarda entre las que participan (hoy, solo el Velador: Velador 20 min a las 23:00 → la Cama y el Techo apagan a las 23:20). Si no participa ninguna luz con fade, a la hora de la programación. En la celda: «Techo — sin fade: apaga de golpe a las 23:20, cuando termina la última» (y lo mismo para la Cama). Si cambian los minutos de una luz con fade, se recalculan y se reescriben con el resto de la programación. Que la app suba y baje el brillo de a pasos queda afuera por ahora.
- La Cama tiene sus 6 lugares ocupados: cuando falte lugar, la app ofrece primero «reemplazar el horario equivalente» (misma clase de acción, cerca de esa hora; con los mismos días, «Hace lo mismo», si no «Parecido», diciendo qué cambia), siempre con confirmación explícita, y al borrar la programación ofrece devolver el horario reemplazado (sus bytes quedan en programaciones.json). Propuesto, sin implementar.
- Guardar revisa todas las luces antes de escribir en ninguna; si alguna pisaría un horario o plan, muestra cuál y pide confirmación explícita. Después escribe de a una luz, cada una con su candado, respaldo y verificación. Si una falla, muestra el resultado por luz y ofrece reintentar esa luz o deshacer todo (desde los respaldos).
- La app recuerda cada programación en %APPDATA%\LucesWifi\programaciones.json (sin claves, IDs ni IPs): cada pieza se reconoce por su contenido, y la fila avisa si alguna cambió desde afuera («volver a escribirlo» o «sacarlo de la programación»).
- Relojes: Velador y Techo se ponen en hora solos; la Cama tiene su reloj, y si está desfasada más de 1 minuto se avisa con «Poner en hora».
- Amanecer y atardecer de la Magic Home: el código queda guardado pero sin conectar a la app ni a la pantalla (horarios.validar_nuevo con con_fade y armar_timer; leer_amanecer_magic.py; escribir_fade_magic.py), porque este controlador no los ejecuta.
- Orden de trabajo, con OK en cada paso: (1) Cama: hecho (lectura, simulación y prueba real: sin fade); (2) Velador: script para agregar un despertar como cuarto plan (nunca probado), con captura antes y restauración (y ver si cabe un segundo sueño); (3) la celda y programaciones.json con --demo: hecho, con fade; (4) escribir en las tres luces, con reintentar y deshacer: hecho (falta probar la Cama y el fade del Velador); (5) el aviso de «cambió desde afuera».

Orden: edición de la Magic Home, lectura y edición de las Tuya, y recién después la programación grupal.

### Editar horarios: mantener apretado y «Más opciones»
Hecho y probado con la demo; falta probarlo con las luces reales.
- Mantener apretado un horario, un plan o una programación abre la edición. Un toque corto o un clic también. (En los moods no: el toque los aplica.)
- La ventana muestra hora, días y Prender o Apagar. Lo demás está en «Más opciones», cerrado de entrada, con un resumen de lo elegido. Solo aparece lo que la luz acepta con esa acción.
- Magic Home, al prender: «Como estaba» (lo de fábrica en un horario nuevo) o «Elegir color», con brillo. También en la programación por grupos, por cada luz (`colores` en programaciones.json).
- Luces con planes (Velador): fade de 5 a 120 minutos. Es un plan de despertar o de sueño nuevo, con el color de otro del mismo tipo y el brillo elegido. Al prender, la hora es cuando termina de subir; al apagar, cuando empieza a bajar. Si el horario simple ya existía, primero se crea el plan y después se borra el simple; si eso falla, avisa que quedaron los dos.
- Los planes se pueden borrar desde la app, menos el último de cada tipo (los nuevos copian su color). Máximo, 4 por tipo.
- El color se elige con las mismas barras que las luces (tono e intensidad), no con el selector del sistema.
- Con fade de prendido se elige cuánto queda prendida («Siempre» o de 5 a 120 min) y cómo se apaga: «De golpe» usa la duración del mismo plan de despertar; con fade crea además un plan de sueño que empieza cuando termina de estar prendida. Si pasa de medianoche no se puede guardar. En las programaciones por grupo es igual, por luz (`apagados`).
- Color en las Tuya, probado en el Velador el 23/12/2026 con `escribir_color_tuya.py`:
  - Con fade (plan de despertar): anda, salió en el color pedido y de a poco. Habilitado (`TONO_EDITABLE`). En los planes de sueño se usa el mismo formato, pero falta verlo en la luz.
  - Color sin elegir fade (0.19; probado con luces simuladas, falta el Velador real): al elegir un color, la app usa un plan de despertar con la transición más corta (5 minutos), que termina a la hora elegida. Pide al menos un día y cuenta para el máximo de 4 despertares.
  - Horario común, sin fade: no anda. La nube rechaza `colour_data_v2` (40004002); con `colour_data` lo guarda, pero la luz no toma el color. SmartLife tampoco lo ofrece. La opción no se muestra: prende como estaba. En el Techo, probado el mismo día, tampoco anda: `colour_data` se guarda (como objeto, alterado; como texto, igual), pero prende en otro color. Queda sin color. A probar: una automatización de SmartLife con horario.

### App para Android
- **Versión de prueba (0.13): anda en el celular de Tino con sus luces reales.** La 0.14 suma la pantalla de inicio (vista en el celular): la lamparita con los dos ojos abiertos que, al cargar, guiña, sube el brillo y su círculo se abre como una burbuja que deja ver la app (`Carita.java`; esto último, 0.16).
- Barra de moods del botón (0.15; falta probarla en el celular): aparece arriba, abajo, a la izquierda o a la derecha; se elige manteniendo apretado el botón.
- Ambiente (0.15 y compu): el fondo toma los colores de las luces, con la misma regla que el círculo de un mood (las apagadas, en gris; todo apagado, fondo normal). Al tocar un mood, el humo sale de su círculo en 2,4 s; con otro cambio, se funde; después se mueve despacio. Es un dibujo WebGL chico, a 20 cuadros por segundo, en `web/app.js` («ambiente»). Un mood que sale bien no muestra cartel; las fallas, sí.
- Humo en la barra de moods y en el widget (0.17; falta verlo en el celular): sale del círculo que se toca. En la barra se mueve hasta que se cierra; en el widget queda quieto y mate (0.18) con el último mood (o con los colores de las luces al salir de la app). Si otro equipo o un horario cambia las luces, el widget no se entera. `Humo.java` hace la misma cuenta que `web/app.js`.
- La barra de moods se cierra siempre a los 1,5 segundos del último toque, cuando el humo la llenó, contesten o no las luces (0.18; falta verlo en el celular): el mood se aplica en segundo plano. Si falla, lo dicen el widget unos segundos, el botón «Moods» de los ajustes rápidos («Falló el último») y la barra la próxima vez que se abre, con el detalle.
- Videos de cada función con luces simuladas en `docs/videos/`. Los de la barra de moods, el widget y el inicio son montajes con los dibujos reales de la app. Recién instalada muestra luces simuladas, hasta que se traen las de la compu. Está en `android/`.
- Es la misma app adentro del celular: Python (con Chaquopy) prende el servidor en 127.0.0.1 y una ventana propia (WebView) muestra la misma pantalla. No hace falta la compu prendida.
- El código se copia del repo al compilar, con una lista cerrada de archivos en `android/app/build.gradle`: los que tienen claves no entran al APK. Un módulo nuevo que use el servidor hay que sumarlo a esa lista.
- Usa Python 3.12, la versión más nueva con todas las librerías disponibles para Android. Solo celulares de 64 bits con Android 8 o más.
- Widget de moods para la pantalla de inicio (0.2; falta probarlo en el celular): al ponerlo se eligen los moods que lleva, hasta 8, y un toque aplica uno sin abrir la app. Debajo del círculo dice «Aplicando…», «Listo» o «Falló». Si un mood se renombra, lo sigue; si se borra, sale del widget. Se acomoda al tamaño que se le dé (0.7): arma la grilla que deja los círculos más grandes (cuatro en 2x2 van uno por cuadradito) y, si es muy chico, esconde los nombres.
- Botón «Moods» en los ajustes rápidos (0.5): uno solo, elegido por Tino en lugar de un botón por mood. Abre abajo una fila con los círculos de colores; un toque aplica y se cierra. Si no se eligió cuáles muestra, o están todos marcados, aparecen todos, también los nuevos. Un bloque propio en ese panel, como el del brillo, no se puede: Android solo deja poner botones de un color.
- Todo se edita manteniendo apretado (0.6; falta probarlo en el celular de Tino): el botón «Moods» de la barra abre la lista para elegir cuáles muestra; el widget, los suyos (según el celular, con una opción de configuración); y un mood de la app, renombrar o borrar. Al abrir la app por primera vez, el celular pregunta si se agrega el botón (0.7, Android 13 o más; una app no puede agregarse sola). Si se dijo que no, o en un Android anterior, se arrastra a mano desde el editar de los ajustes rápidos.
- En pantallas angostas los moods van abajo de las luces, en círculos grandes con el nombre. No hay tres puntos: mantener apretado (o clic derecho en la compu) edita; con el teclado aparecen al llegar con Tab. En la compu, con ventana ancha, siguen en la columna de la izquierda.
- Los dos funcionan con la app cerrada y no dejan nada corriendo de fondo: usan una copia de los nombres y colores de los moods, que se actualiza al abrir la app y al salir de ella.
- En pantallas angostas cada horario es un bloque sin deslizar, y «¿Solo esta vez?» va a todo el ancho con dos botones grandes, Sí y No.
- Luces reales (0.11, probado en el celular el pase y el manejo de las luces): arranca con las simuladas y pasa a las reales cuando se traen de la compu. `pasar_al_celular.py` muestra un QR; al escanearlo, una página con un botón abre la app, que pregunta, baja los datos cifrados (la clave está solo en el QR; una sola vez, 10 minutos) y los guarda en su carpeta privada. Nunca van adentro del APK.
- Horarios en el celular (0.12): los mismos que en la compu. Pausas, programaciones y respaldos quedan en cada equipo: una programación hecha en la compu se ve en el celular como horarios sueltos, y un horario pausado de la Cama no se ve (la copia está en la compu y su lugar figura libre). Lo apagado «solo esta vez» desde el celular vuelve aunque Android haya cerrado la app (0.13): un aviso la despierta a esa hora, con los mismos resguardos. Lo atrasado también vuelve; sin conexión con la luz se reintenta cada media hora (después de 3 horas, cada 2), y sobrevive a reiniciar el celular. «Forzar detención» lo corta hasta volver a abrir la app. En la compu no cambia: lo vencido con la app cerrada se avisa.
- Compu y celular no se sincronizan: cada uno guarda sus moods y grupos. Volver a pasar las luces reemplaza los del celular.
- La Cama se maneja con flux_led desde adentro de la app, sin abrir otro programa (en Android no se puede). Manda los mismos bytes que antes; falta confirmarlo con la luz.
- iOS: más adelante.

### Repaso con la skill agent-skills (0.34; probado por Tino el 26/12/2026)
- Con las luces de ejemplo no aparece «Vincular» (abría una ventana vacía).
- La flechita del comedero tiene «Ver comidas». La primera vez que se usa un mood, un aviso dice cómo editarlo; queda anotado con un archivo vacío, `pista_moods`, en %APPDATA%\LucesWifi.
- Los botones chicos responden en 44 px sin cambiar el dibujo (los de texto, solo en pantallas táctiles).
- Letras y fondos azules con contraste de 4,5 o más (`--acento-claro` y `--acento-relleno`).
- El servidor manda una Content-Security-Policy: la pantalla solo usa los archivos de la app y ninguna otra página puede mostrarla adentro. Al sumar algo de afuera, hay que permitirlo ahí.
- El `.exe` lleva `cryptography` 51.0.1. En el APK sigue la 42.0.8, la única que hay para Chaquopy.

### La Cama fuera de casa (0.33; probada por Tino con la luz real y datos móviles el 26/12/2026)
- En «Mis luces», «Usar fuera de casa» pide el mail y la contraseña de Magic Home. La contraseña no se guarda; queda el permiso en %APPDATA%\LucesWifi\magic_nube.json, y «Dejar solo en casa» lo borra de ese equipo.
- En casa va por la wifi. La nube se usa si no se llega: prender, apagar, color, brillo, moods, grupos y widget. Los horarios siguen solo en casa.
- La luz se reconoce por su identificador o, si la app no lo tiene, por su dirección en la wifi. Nunca se adivina.
- La nube de Magic Home no es oficial (`nube_magic.py`): puede cambiar o cortarse. Si el permiso vence, la app lo dice y las demás luces siguen.
- El permiso va al celular con «Pasar al celular». Un celular con una versión anterior rechaza ese pase entero: hay que actualizarlo primero.

### Luces solo blancas (0.32; probado con luces simuladas, falta una real)
- La guía de SmartLife las agrega. La tarjeta muestra el brillo y, si la luz lo tiene, la barra de cálido a frío. Sin colores.
- El color de un grupo no las cambia. Si un mood trae un color para una de ellas, toma solo el brillo.
- Tienen horarios simples, sin fade: los planes de la app son de color y no se probó qué harían en una luz blanca. Los planes hechos en SmartLife para esas luces no se ven en la app.

### Pasar al celular desde la app (0.31; probado por Tino con sus luces y su celular el 26/12/2026)
- En la compu, «Vincular» y «Pasar al celular» muestran el QR en una ventana de la app. También sin estar vinculado. Es el mismo pase cifrado de `pasar_al_celular.py` (clase `Pase`), que sigue andando suelto.
- Uno por vez, sirve una vez y vence a los 10 minutos. Al cerrar la ventana o la app se corta. La pantalla dice cuándo el celular terminó de guardar.
- No está en la demo (no lee claves) ni en el celular. El QR no se guarda en ningún lado.

### Guía para agregar las luces de SmartLife (0.30; probada por Tino en el celular el 26/12/2026)
- «+», «Agregar de SmartLife»: siete pantallas (qué hace falta, cuenta, proyecto, servicios, vincular, claves, elegir). En la compu cada una abre la página de Tuya; en el celular dice la dirección, porque hay que escanear un código con ese mismo celular.
- Usa el camino oficial, la cuenta de desarrollador de Tuya. No se usa el QR de Home Assistant: es el identificador de otra app.
- La región no se pregunta: se prueban todos los centros de datos (Tuya cambió el de Argentina a Eastern America el 25/11/2025). Si algo falta, la guía vuelve al paso que hay que revisar, y las claves no se pegan de nuevo.
- Las claves se guardan en tuya_nube.json recién cuando encuentran aparatos. Si ya había otras, antes se copian al lado. Si ya están, el botón va directo a las luces.
- De cada luz mira si tiene color, blanco con temperatura y planes. Las que solo se prenden y se apagan se muestran pero no se agregan. También trae las compartidas.
- La clave de cada una va en luces_tuya.json (`luces_tuya.py`); devices.json no se toca. Si no contesta por la wifi, o es de los modelos viejos, se maneja por la nube. Buscar de nuevo corrige la IP y la clave.
- Todo es de lectura: agregar no prende ni cambia ninguna luz.

### Mis luces (0.29; probado con Magic Home falsas)
- La lista de luces está en luces.json (`lista_luces.py`). Mientras no se cambie nada desde la pantalla, vale la de siempre (`_lista_de_antes` en luces_lib.py) y no se escribe nada.
- «+» al lado de «Luces»: buscar las Magic Home en la wifi (solo las que manejan colores), hacer parpadear una para reconocerla (cambia un momento y vuelve a como estaba), agregarla con un nombre, renombrar cualquiera y quitarla. Una quitada se puede volver a agregar.
- Renombrar cambia el nombre en moods, grupos, orden, programaciones, lo apagado en la app y los respaldos; si algo falla, vuelve todo atrás. Con el vínculo, el cambio de nombre llega al otro equipo, aunque ahí la luz tuviera otro nombre (0.29.2: cada cambio dice de qué luz es y cuándo fue; vale el último). Agregar y quitar, no: es de cada equipo.
- Quitar no borra nada de la luz. No deja si está en una programación o tiene horarios apagados en la app.
- Si una Magic Home cambió de IP, al buscar se corrige sola (la reconoce por su dirección fija).
- La búsqueda le pregunta a cada dirección de la red de casa (0.29.1), además de «a todos»: con una VPN, Windows manda eso último por la VPN. La de config_local.json también se reconoce.
- Sin luces propias se ven las de ejemplo, con «Usar las mías». `--demo` queda fija en las de ejemplo.
- Cuando cambia la lista, `Puerta` (servidor.py) arma la app de nuevo sin cerrar la ventana, y la página se recarga.
- El vínculo escribe la versión 2 solo si hay cambios de nombre: un equipo con la 0.28 avisa que hay que actualizarlo.

### Vínculo entre la compu y el celular (0.27; probado con un GitHub simulado)
- Quedan iguales los moods, los grupos, las programaciones y el orden. Van en una nota secreta de GitHub, cifrados con una clave que GitHub no tiene. No van claves de las luces, IDs ni IPs.
- Se vincula en la compu con un código que se escribe en github.com/login/device; el permiso alcanza solo a las notas. El celular lo recibe con el QR de `pasar_al_celular.py`, que en ese caso no pisa los moods ni los grupos del celular: se juntan.
- Con la app a la vista se sincroniza cada 3 segundos (15 si GitHub no contesta), al volver a abrirla y al hacer un cambio. Se junta de a una cosa (un mood, un grupo, una programación); si los dos cambiaron la misma, queda la del que sincroniza después, y un cambio le gana a un borrado.
- En casa, las luces se releen solas cada 5 segundos por la wifi. Afuera no, para no gastar pedidos de Tuya.
- En la misma wifi, además, se avisan en el momento (`avisos.py`): un paquete UDP al puerto 48771, firmado con una clave que sale de la del vínculo, que solo dice «cambió una luz» o «hay algo nuevo en GitHub». Solo se escucha estando vinculado. Si se pierde, queda lo de arriba.
- El mood resaltado se deduce de las luces cuando cambian desde otro lado (o al abrir la app): el que coincide con cómo están, con un margen por el redondeo. Al tocar una luz en la misma pantalla se suelta, como siempre.
- Lo apagado «solo esta vez» y los horarios pausados de la Magic Home siguen siendo de cada equipo.

### Movimiento (0.30; probado por Tino en el celular el 26/12/2026)
- Al ordenar, las tarjetas y los moods van a su lugar con un resorte (`--resorte` del CSS). También si el orden lo cambió el otro equipo.
- Brillo: pasado el 1 o el 100 la tarjeta se estira un poco y vuelve al soltar; el número grande gira por cifras. Lo que se manda a la luz no cambia.
- Avisos flotantes: una línea muestra cuánto les queda; se descartan arrastrándolos y mientras se los agarra esperan. No agregan un «Deshacer»: sigue siendo la flechita.
- Sin librerías. Con «menos movimiento» en el sistema, nada de esto se anima.

### Orden, red e instaladores (0.26; probado con luces simuladas)
- Mantener apretada una luz, el comedero o un mood lo levanta; arrastrando se acomoda. Si se suelta sin mover, abre lo de siempre (editar el mood, las comidas). El orden de las tarjetas va en orden.json; el de los moods, en su lista.
- Lo que no contesta se prueba de nuevo solo: cada 5 segundos si dice «Solo en casa» (no gasta pedidos), y si no, a los 10, 20, 40… hasta 5 minutos. Al cambiar de red o volver a la app, enseguida.
- La app se llama «Hi-lights» a secas. El applicationId sigue siendo app.hilights.prueba: cambiarlo haría otra app, sin los datos.
- `tools/armar_instaladores.py` arma el .exe (PyInstaller, un archivo) y el APK (release, con la firma de esta compu: si se pierde `~/.android/debug.keystore`, las próximas versiones no se instalan encima). Se publican en Releases.

### Fuera de casa, las Tuya (0.25; probado solo con una nube y una lámpara falsas)
- Prender, apagar, brillo, color, blanco, moods y grupos. En la red de casa va por la wifi, y por la nube si la luz no contesta (después sigue por la nube 1 minuto). En otra red va directo a la nube (`_hacer` en luces_lib.py). La red se compara por los tres primeros números de la IP, sin mandar nada.
- Leer es un pedido (GET /v1.0/devices/{id}, que además dice si está conectada) y mandar, otro (POST /v1.0/iot-03/devices/{id}/commands). Después de mandar no se relee: por 4 segundos vale lo mandado, porque la nube puede contestar con lo de antes.
- La Cama se maneja desde afuera desde la 0.33 (ver «La Cama fuera de casa»); sin entrar a la cuenta, su tarjeta dice «Solo en casa». Al volver a la app se prueban de nuevo las que no contestaban.
- Falta confirmar con las luces reales: que la nube tome el color (va como texto y, si lo rechaza, como objeto) y que deje mandarle al Living, que es de otra cuenta.
- El vínculo entre la compu y el celular se hizo en la 0.27, con una nota secreta de GitHub en vez de un repositorio; la Cama desde afuera, en la 0.33.

### Living (0.24; anda con el foco real en la compu y en el celular, 26/12/2026)
- Foco Tuya (dj) de otra cuenta de SmartLife, compartido con la de Tino. No figura en la lista de aparatos propios: sale de GET /v1.0/users/{uid}/devices?from=sharing, que también trae la clave local (`leer_compartidos.py`, 26/12/2026). Mismos datos que el Velador: color, blanco, brillo y planes.
- `agregar_living.py` (lo corre Tino) lo busca en la wifi, comprueba que conteste y lo anota en devices.json con su versión. Si no está ahí, la app arranca sin él.
- Sin horarios propios, usa la zona horaria de las otras Tuya para crear el primero. El fade necesita al menos un plan de sueño o despertar creado en SmartLife, para copiarle el color.

### Comedero (0.20: estado y dar de comer, probado con el real)
- Tuya, categoría cwwsq, a batería, solo por la nube. La app lo encuentra en la cuenta por su categoría (`comedero.py`); sin claves de la nube o sin comedero, la tarjeta no aparece.
- Funciones reales (26/12/2026, `leer_comedero.py`): `manual_feed` (1 a 12 porciones), `feed_state` (standby, feeding, done), `feed_report`, `battery_percentage`, `fault` (trabada, poca comida, sin comida, desecante, batería) y `switch`, que no se sabe qué hace y no se toca. No tiene `meal_plan`: las comidas son horarios de la nube (Device Timer) con `manual_feed`.
- Dar de comer: porciones (arranca en 1) y confirmación. Antes de mandar mira que esté conectado y no esté sirviendo; una orden cada 20 segundos como mucho y nunca se reintenta. Si la nube no contesta, avisa que mire el plato. Después lee hasta 30 segundos para confirmar.
- Fuera de grupos, moods, «apagar todas» y Deshacer.
- Comidas programadas (0.21; crear y borrar, probado con el real; «solo esta vez», solo con el simulado): hora, días (al menos uno) y porciones; crear, editar, apagar y borrar, con los resguardos de los horarios de las Tuya (huella, respaldo, sin reintentar, relectura, volver). No deja dos comidas activas a la misma hora el mismo día, porque serviría doble. Avisa si no queda ninguna activa. Las de SmartLife llevan `category: timer`; desde la 0.23 la app la manda al crear y al editar, y aparecen ahí; también se borran (confirmado el 26/12/2026 con el real).
- Cajita (0.23): una más al lado de las luces, solo con el nombre; dice algo más únicamente si está sirviendo o hay un problema. Tocarla pregunta cuántas porciones y «Servir» confirma; la flechita muestra la última comida, la batería y los avisos; mantenerla apretada (o clic derecho) abre las comidas programadas en una ventana.
- «Solo esta vez» en las comidas (0.22): se apaga y la app la prende un minuto después de esa hora (pausas_tuya.json, dato «comida», anotado antes de apagar). A diferencia de las luces, lo atrasado se prende apenas se abre la app y lo que falla se reintenta cada 5 minutos; si se salteó alguna comida de más, lo avisa hasta que se toca «Entendido».
