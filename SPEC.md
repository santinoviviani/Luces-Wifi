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
- La sección "Horarios" está cerrada al abrir la app. Los horarios se leen al desplegarla y con el botón "Leer de nuevo", nunca solos al abrir.
- Se muestran 6 lugares fijos por Magic Home, con hora (24 horas), días (de lunes a domingo, o "Una vez" con la fecha), acción y si está activo, más el reloj de la luz comparado con el de la compu.
- Lo que no se entienda se muestra como "no se pudo interpretar", sin adivinar.
- Claves de la nube de Tuya: en %APPDATA%\LucesWifi\tuya_nube.json, fuera del repo (todavía sin implementar).

Etapas:
1. Magic Home, solo lectura (horarios y reloj). Hecha: sin botones para escribir ni para poner en hora.
2. Magic Home: poner en hora, con confirmación. Hecha (probada con la demo): botón "Poner en hora" junto al reloj; la confirmación muestra la diferencia de la última lectura y avisa que los horarios guardados se disparan según la hora nueva. Usa setClock() de flux_led y vuelve a leer el reloj.
3. Magic Home: escribir horarios, con respaldo, aviso de qué se pisa y confirmación. Incluye "Restaurar desde el respaldo" con los mismos controles (puede ir en una etapa 3b, pero antes de escribir nada real). respaldos_horarios/ va al .gitignore antes de crear el primer respaldo. Si la comparación byte a byte bloquea las ediciones, no se usan funciones internas de flux_led: se muestra qué horario y por qué, y se decide antes de seguir.
4. Tuya: permisos en la plataforma y archivo de claves.
5. Tuya: lectura.
6. Tuya: crear, editar y activar.

### Programación grupal
- Una programación grupal tiene un nombre, un grupo, hora, días y una acción: prender, apagar o aplicar un mood.
- La app la guarda y la convierte en un horario individual en cada luz del grupo (en la Magic Home, un lugar de sus 6; en las Tuya, un horario en la nube). Las luces los ejecutan solas, con la compu apagada.
- Antes de guardar, la app muestra cuántos lugares consume y cuáles pisaría, y pide confirmación. Si una luz falla, avisa cuáles quedaron escritas y ofrece reintentar o deshacer.
- La app recuerda qué horarios forman cada programación (en un archivo local, sin claves, ignorado por git) y avisa si alguno fue cambiado desde afuera.
- Cada luz usa su propio reloj, así que puede haber unos segundos de diferencia entre ellas.

Orden: edición de la Magic Home, lectura y edición de las Tuya, y recién después la programación grupal.
