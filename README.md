<h1><img src="web/logo.svg" width="56" align="center" alt=""> Hi-lights</h1>

Una sola app para manejar las luces de mi casa, aunque sean de marcas distintas (Magic Home y
SmartLife/Tuya), y el comedero de la mascota. Anda en Windows y en Android, sin anuncios.

### Probala: [Windows (.exe)](https://github.com/santinoviviani/Luces-Wifi/releases/latest/download/Hi-lights.exe) · [Android (.apk)](https://github.com/santinoviviani/Luces-Wifi/releases/latest/download/Hi-lights.apk)

Es un solo archivo: se baja y se abre, sin instalar nada más. Arranca con luces simuladas; para usar
las tuyas, tocá «Usar las mías»: las Magic Home se buscan solas en la WiFi, y para las de
SmartLife hay una guía paso a paso adentro de la app. Windows y Android avisan que es de
origen desconocido: en Windows, «Más información» y «Ejecutar de todas formas»; en Android,
permitir instalar desde el navegador. Hace falta Windows con Edge, o Android 8 o más de 64 bits.

![Ventana de Hi-lights con las tarjetas de las luces y el comedero, los grupos, los horarios y los moods como círculos a la izquierda](docs/captura.png)

<p align="center"><img src="docs/celular.png" width="560" alt="Hi-lights en el celular: a la izquierda las luces, el comedero y los moods; a la derecha, los horarios de una luz"></p>

<p align="center">
  <img src="docs/videos/inicio.gif" width="230" alt="Al abrir la app, la lamparita guiña, brilla y su círculo se abre mostrando las luces">
  <img src="docs/videos/moods.gif" width="230" alt="Al tocar un mood, sale humo de colores de su círculo y llena el fondo">
  <img src="docs/videos/widget.gif" width="230" alt="El widget de moods, que se llena de humo con los colores del que se toca">
</p>

*Todo con luces simuladas (`python app.py --demo`). El inicio y el widget son montajes con
los dibujos reales de la app.*

**Videos cortos:** [inicio](docs/videos/01-inicio.mp4) ·
[logo](docs/videos/02-logo.mp4) ·
[luces](docs/videos/03-luces.mp4) ·
[moods](docs/videos/04-moods.mp4) ·
[moods en el celular](docs/videos/05-moods-celular.mp4) ·
[crear un mood](docs/videos/06-crear-mood.mp4) ·
[grupos](docs/videos/07-grupos.mp4) ·
[horarios](docs/videos/08-horarios.mp4) ·
[programación](docs/videos/09-programacion.mp4) ·
[barra de moods](docs/videos/10-barra-moods.mp4) ·
[widget](docs/videos/11-widget.mp4) ·
[comedero](docs/videos/12-comedero.mp4)

## Por qué existe

Cada marca trae su app (Magic Home, SmartLife/Tuya), con publicidad y sin forma de
manejar todas juntas. Hi-lights las junta en una sola pantalla, sin crear una cuenta nueva.

## Por dónde van las órdenes

| | En casa | Fuera de casa |
|---|---|---|
| Luces Tuya | Por la WiFi, directo a la luz | Por la nube de Tuya, con las claves de la guía |
| Magic Home | Por la WiFi, directo a la luz | Por la nube de Magic Home, si entraste a tu cuenta |
| Horarios de las Tuya y comedero | Por la nube de Tuya | Por la nube de Tuya |
| Horarios de la Magic Home | Por la WiFi, directo a la luz | No se puede |

En casa, si una luz no contesta por la WiFi, la app prueba por la nube. Para usar una Magic Home
afuera: el «+» al lado de «Luces» y «Usar fuera de casa». La contraseña no se guarda.

## Qué hace hoy

- **Luces** Magic Home (con `flux_led`) y Tuya/SmartLife (con `tinytuya`, protocolos
  3.3 y 3.4): prender, apagar, brillo, color y, en las que lo tienen, blanco
  cálido/frío. El brillo se cambia arrastrando la tarjeta hacia los costados.
- **Grupos**: varias luces con un nombre, que se manejan juntas. Si una no responde,
  las demás siguen y la tarjeta avisa cuál falló.
- **Moods**: guardan cómo están algunas luces y las vuelven a dejar así con un toque. Para
  editar uno, mantenelo apretado (en la compu, también con el clic derecho).
- **Fondo con los colores de tus luces**: un humo que sale del mood que tocás y acompaña
  cada cambio. Con todo apagado, queda el fondo oscuro.
- **Horarios**: muestra, crea, edita y borra los horarios que tiene cada luz. Los
  ejecutan las luces (o la nube de Tuya), así que andan con la app cerrada y la compu
  apagada. Un horario se puede apagar **solo esta vez** y vuelve solo.
- **Fade**: en las luces Tuya con planes de sueño y despertar, prender o apagar de a
  poco, de 5 a 120 minutos.
- **Horarios de varias luces** («Grupos»): un mismo horario en varias luces a la vez, con fade y
  color en las que lo aceptan.
- **Comedero** de Tuya: una tarjeta al lado de las luces. Un toque pregunta cuántas porciones
  servir. La flechita muestra la última comida, la batería y «Ver comidas», donde se crean,
  cambian, borran y apagan las programadas, también solo esta vez.
- **Vinculadas**: los moods, los grupos, los horarios de varias luces y el orden quedan iguales en la
  compu y el celular.
- **A tu orden**: las luces y los moods se acomodan manteniéndolos apretados y arrastrando.
- **Deshacer** (la flechita o Ctrl+Z): hasta 10 pasos de prender, apagar, brillo,
  color, moods y grupos.

### En cada equipo

| | Windows | Android |
|---|---|---|
| Luces, grupos, moods, horarios y programaciones | Sí | Sí |
| Cómo se ve | Ventana propia de Edge | App, no necesita la compu prendida |
| Moods sin abrir la app | No | Widget y botón en los ajustes rápidos (la barra aparece arriba, abajo o a los costados) |
| «Solo esta vez» vuelve con la app cerrada | No: avisa al abrirla | Sí |

Vinculados, los dos tienen los mismos moods, grupos, horarios de varias luces y orden. Sin
vincular, cada uno guarda los suyos.

## Requisitos

- **Para la compu**: Windows con Microsoft Edge (probado en Windows 10). Python 3 (probado
  con 3.15) solo para correrla desde el código; el `.exe` no lo necesita.
- **Para el celular**: Android 8 o más, de 64 bits. Las luces se agregan desde el celular o
  se pasan desde la compu.
- Las luces y el equipo desde donde se manejan, en la misma red WiFi. Fuera de casa,
  ver [por dónde van las órdenes](#por-dónde-van-las-órdenes).

## Instalación en la compu

Con el `.exe` no hace falta nada de esto. Para correrla desde el código, con Python 3 y Git:

```powershell
git clone https://github.com/santinoviviani/Luces-Wifi.git
cd Luces-Wifi
pip install -r requirements.txt
python app.py --demo
```

El último comando la abre con luces simuladas, para ver que anda. `flask` es para el servidor local,
`tinytuya` para las luces Tuya, `flux_led` para la Magic Home, `cryptography` para cifrar el vínculo
con el celular y `segno` para dibujar el QR.

Lo más simple es agregar las luces desde la app: el «+» al lado de «Luces», y «Buscar Magic Home» o
«Agregar de SmartLife», que guía paso a paso. Los puntos 1 a 4 son la forma a mano; con la guía no hacen falta.

### 1. Claves locales de las luces Tuya

Las luces Tuya solo aceptan órdenes locales con su clave (`local_key`). Se consigue
una vez con el asistente de tinytuya. Los pasos de la web de Tuya pueden cambiar;
esta es la idea general:

1. Crear una cuenta en la plataforma de desarrolladores de Tuya (iot.tuya.com) y un
   proyecto de nube. Al crearlo, elegir el centro de datos de tu región (para
   Argentina, desde fines de 2025, **Eastern America**; antes era **Western America**).
2. Autorizar en el proyecto los servicios de API **IoT Core** y
   **Authorization Token Management**.
3. Vincular la cuenta de la app SmartLife al proyecto (escaneando el QR desde la app).
4. Correr el asistente en la carpeta del proyecto y pegar lo que pide: Access ID,
   Access Secret y región (`us` para Western America, `us-e` para Eastern America):

   ```powershell
   python -m tinytuya wizard
   ```

El asistente crea `devices.json` (con la clave de cada luz), `tinytuya.json`,
`tuya-raw.json` y `snapshot.json`. Todos tienen datos privados y están en el
`.gitignore`.

Si volvés a emparejar una luz en SmartLife, su clave cambia: hay que correr el
asistente de nuevo.

### 2. `devices.json`

La app lee de `devices.json` el `name`, `id`, `ip` y `key` de cada luz Tuya. El
asistente deja más campos, que no molestan. Ejemplo del formato (valores falsos):

```json
[
  {
    "name": "Velador",
    "id": "ID_DEL_DISPOSITIVO",
    "key": "CLAVE_LOCAL",
    "ip": "IP_EN_TU_RED"
  }
]
```

Si a alguna luz le falta `ip`, se puede copiar de `snapshot.json` o buscar con
`python -m tinytuya scan`.

### 3. `config_local.json` (Magic Home)

La IP de la Magic Home va en `config_local.json`, que no se sube al repo. Copiá el
modelo y poné la IP real:

```powershell
Copy-Item config_local.example.json config_local.json
```

```json
{
  "magic_ip": "192.168.0.XX"
}
```

Para encontrar la IP: `python -m flux_led.fluxled -s`. Si falta el archivo o la
clave, la tarjeta de la Magic Home dice qué crear y las luces Tuya andan igual.

### 4. `tuya_nube.json` (opcional: horarios, comedero y fuera de casa)

Los horarios y los planes de sueño y despertar de las Tuya están en la nube de Tuya.
Para manejarlos, y para el comedero, la app usa las claves del mismo proyecto del paso 1. Sin este archivo
todo lo demás anda igual.

1. Autorizar en el proyecto de Tuya, además de **IoT Core**, el servicio **Device Timer**.
2. Copiar el modelo fuera del repo y completarlo con la región, el Access ID y el
   Access Secret:

   ```powershell
   New-Item -ItemType Directory -Force "$env:APPDATA\LucesWifi"
   Copy-Item tuya_nube.example.json "$env:APPDATA\LucesWifi\tuya_nube.json"
   ```

### 5. Qué luces usa la app

Las Magic Home con color se agregan desde la app: el «+» al lado de «Luces» las busca en la WiFi. Ahí
también se cambia el nombre de cualquier luz o se quita. La lista queda en `luces.json` (no se sube).

Las de SmartLife también, con color o solo blancas: la app trae las de la cuenta (y las que te compartieron), detecta qué
puede hacer cada una y guarda sus claves en `luces_tuya.json` (no se sube). Las que no aparecen en la WiFi
se manejan por internet.

Si preferís hacerlo a mano: una luz que otra persona te compartió en SmartLife no aparece en el
asistente de tinytuya. `python tools/agregar_living.py "Nombre en SmartLife"` la suma a `devices.json`.

Conviene reservar en el router una IP fija para cada luz. Si cambia la de una Magic Home, buscar de nuevo
desde la app la corrige, igual que las de SmartLife que agregaste con la guía. Las que están en
`devices.json` se actualizan ahí.

### Con el `.exe`

Los mismos archivos van en `%APPDATA%\LucesWifi\datos` (`devices.json` y `config_local.json`). Si
agregaste las luces desde la app, ya están ahí. Sin ninguna luz propia, abre con luces simuladas.

## Uso en la compu

```powershell
python app.py
```

Abre la ventana con las luces reales. Solo puede haber una abierta: si ya hay una,
la trae al frente.

```powershell
python app.py --demo
```

Luces simuladas: no lee los archivos con claves ni manda nada a la red. Sirve para probar la interfaz. Sus grupos y moods se guardan aparte, en la
carpeta temporal.

Para un acceso directo sin consola: `pythonw app.py`, con el ícono `luces.ico`.
Si la app no abre, el motivo queda en `%LOCALAPPDATA%\LucesWifi\errores.log`
(sin claves ni IPs).

## App para Android

Es la misma app: adentro del celular corre el mismo servidor en Python (con
[Chaquopy](https://chaquo.com/chaquopy/)) y una ventana muestra la misma pantalla.
El instalador está arriba, para bajar. También se puede armar:

### Armar el instalador

Hace falta Java 21, Gradle 9.6, el SDK de Android (plataforma 36) y Python 3.12.

1. Crear `android/local.properties` (no se sube) con las rutas de tu compu:

   ```properties
   sdk.dir=C:/ruta/al/sdk
   python312=C:/ruta/a/python312/python.exe
   ```

2. Desde la carpeta `android/`:

   ```powershell
   gradle :app:assembleDebug
   ```

El APK queda en `android/app/build/outputs/apk/debug/`. `tools/armar_instaladores.py` arma los dos
archivos que se publican (el `.exe` necesita además `pyinstaller`). Las pruebas del widget y de los
avisos corren en la compu, sin celular: `gradle :app:testDebugUnitTest`.

### Pasar tus luces al celular

Recién instalada, la app muestra luces simuladas: las claves nunca van adentro del APK.
Para traer las tuyas, con la compu ya configurada y el celular en la misma WiFi, tocá en la compu
el botón «Vincular» de arriba y después «Pasar al celular».

Aparece un QR. Al escanearlo, el celular ofrece «Traer mis luces» y la app
pregunta antes de guardar nada. Es una copia: si después cambia una clave o una IP, hay
que repetirlo, y eso reemplaza los moods y grupos del celular (si está vinculado, se juntan).

### Vincular la compu y el celular

1. En la compu, tocá el botón «Vincular» de arriba y escribí en GitHub el código que aparece.
2. Ahí mismo, tocá «Pasar al celular»: el QR lleva también el vínculo.

Los datos van a una nota secreta de tu cuenta de GitHub, cifrados con una clave que GitHub no tiene.
El permiso alcanza a tus notas («gists»), no a tus repositorios.

En la misma WiFi los dos se avisan los cambios en el momento. La primera vez, Windows puede preguntar
si deja que Python (o Hi-lights) reciba conexiones: alcanza con permitir las redes privadas.

Para actualizar la app hay que instalar la nueva encima. Desinstalarla borra las luces,
los moods y las programaciones del celular.

## Archivos del proyecto

- `app.py`: abre la ventana en la compu.
- `servidor.py`: servidor local que sirve la interfaz y habla con las luces.
- `web/`: la interfaz (`index.html`, `app.js`, `estilos.css`), la misma en los dos equipos.
- `luces_lib.py`: control de las luces reales. `luces_demo.py`: luces simuladas.
- `grupos.py`, `moods.py`, `orden.py`: grupos, moods y en qué orden se ven.
- `nube_magic.py`: la nube de Magic Home, para usar esas luces fuera de casa. No es oficial.
- `luces_tuya.py`: la búsqueda de las luces de SmartLife para la guía.
- `lista_luces.py`: qué luces hay, y la búsqueda de las Magic Home.
- `vinculo.py`: mantiene todo eso igual en la compu y el celular, cifrado en una nota de GitHub.
- `avisos.py`: en la misma WiFi, le avisa al otro equipo en el momento que algo cambió.
- `horarios.py`, `pausados.py`: horarios de la Magic Home y los que están pausados.
- `horarios_tuya.py`, `planes_tuya.py`, `pausas_tuya.py`, `nube_tuya.py`: horarios y
  planes de las Tuya, y la conexión con su nube.
- `comedero.py`: el comedero y sus comidas programadas.
- `programaciones.py`: horarios de varias luces a la vez.
- `respaldos.py`: guarda una copia de los horarios antes de cada cambio.
- `android/`: la app para Android. `pasar_al_celular.py`: el pase de las luces con el QR.
- `config_local.example.json`, `tuya_nube.example.json`: modelos con valores falsos.
- `requirements.txt`: lo que hay que instalar para correrla desde el código.
- `docs/`: las imágenes y los videos de esta página.
- `SPEC.md`: qué hace cada parte, qué se decidió y qué falta probar.
- `tools/`: `armar_instaladores.py` y los scripts sueltos con los que se investigó cada aparato, que la
  app no usa. Su [README](tools/README.md) dice qué hace cada uno. **Hablan con luces reales o con la nube.**

## Seguridad

- **Lo que nunca se sube** (está en el `.gitignore`):
  - `devices.json`, `tinytuya.json`, `tuya-raw.json` y `snapshot.json`: claves, IDs
    e IPs de las luces.
  - `config_local.json`: la IP de la Magic Home. `luces.json` y `luces_tuya.json`: las luces
    agregadas desde la app, con sus direcciones y claves.
  - `estado_luces.json`, `grupos.json`, `moods.json` (y sus `.bak`) y `orden.json`: no tienen
    claves, pero describen la casa.
  - `respaldos_horarios/` y las carpetas `capturas_*`: horarios de las luces.
  - `.env`, `android/local.properties` y los APK.
- **Fuera del repo**, en `%APPDATA%\LucesWifi`: `tuya_nube.json` (las claves de la nube),
  `magic_nube.json` (el permiso de Magic Home, no la contraseña), `vinculo.json` (el del celular) y
  los horarios pausados y programados.
- **Claves del proyecto de Tuya**: el Access ID y el Access Secret se escriben solo
  en la terminal, cuando los pide el asistente, y en `tuya_nube.json`. Nunca en chats
  ni en el repo. Si se
  filtran, se regeneran en la web de Tuya con **Reset Key**, en
  Authorization > Cloud Authorization.
- **Solo el propio equipo**: el servidor escucha en `127.0.0.1` (localhost), en un
  puerto que cambia cada vez. Otro equipo de la red no puede conectarse. Hay dos excepciones: mientras
  se ve el QR de «Pasar al celular», y los avisos entre equipos vinculados, que van firmados.
- **Solo la ventana de la app**: cada vez que abre, la app genera un código que solo
  conoce su ventana. Sin ese código el servidor no acepta órdenes, así que otra
  página abierta en el navegador no puede manejar las luces. La ventana usa solo archivos de la app y
  ninguna otra página puede mostrarla adentro.
- **El pase al celular** va cifrado, con una clave nueva cada vez que está solo en el QR.
  Sirve una vez y vence a los 10 minutos. Ese QR da acceso a las luces: no hay que
  compartirlo ni sacarle fotos. En el celular, los datos quedan en la carpeta privada de
  la app.
- **Antes de cambiar un horario**, la app relee la luz, guarda un respaldo y después
  verifica cómo quedó. Si algo cambió en el medio, no escribe.
- La interfaz nunca muestra claves, IDs ni IPs, y el log de errores las tapa.

## Limitaciones conocidas

- Fuera de casa, las luces Tuya, sus horarios y el comedero andan por la nube de Tuya, si está
  `tuya_nube.json`. Las Magic Home, por su nube, si entraste a la cuenta; sus horarios, solo en la
  WiFi de casa. Esa nube no es oficial y puede dejar de andar.
- El plan gratis de Tuya tiene un cupo de pedidos por mes y hay que renovarlo cada tanto en su
  web. Por eso, en casa las luces van por la WiFi, y por la nube solo si no contestan.
- No hay versión para iPhone, Mac ni Linux.
- La Magic Home tiene 6 lugares para horarios, y la mía no hace fade.
- Los horarios comunes de las Tuya prenden la luz como estaba: el color solo se puede
  elegir con fade.
- Las rutinas de SmartLife no aparecen: solo los horarios y planes de cada luz.
- Si cambiás una luz desde otra app (SmartLife, Magic Home), en casa Hi-lights lo ve en unos
  segundos; afuera, al volver a abrirla. Deshacer vuelve al último estado que la app conocía.
- Si una luz está en un efecto (por ejemplo, la Magic Home), no informa su color ni
  su brillo: se puede prender y apagar, pero no se puede guardar en un mood, y
  Deshacer solo la vuelve a prendida o apagada.
- Si una luz está apagada y le cambiás el brillo o el color, Deshacer no recupera
  esos valores: solo la deja apagada.

## Lo que viene

- **iPhone**: una versión para iOS.

