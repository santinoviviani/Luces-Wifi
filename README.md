# Luces WiFi

![Ventana de Luces WiFi con tarjetas de luces en naranja, blanco cálido y turquesa, una con las barras de tono y saturación abiertas, una luz apagada, otra que no responde, un grupo abajo y los moods como círculos a la izquierda](docs/captura.png)

*Captura del modo demo (`python app.py --demo`), con luces simuladas.*

Una sola app para manejar las luces de mi casa, aunque sean de marcas distintas.
Sin anuncios, sin cuentas para usarla y por la red local: las órdenes van directo
de la compu a cada luz, sin pasar por la nube. (La cuenta de Tuya se usa una sola
vez, para conseguir las claves de las luces.)

## Por qué existe

Cada marca trae su app (Magic Home, SmartLife/Tuya), con publicidad y sin forma de
manejar todas juntas. Luces WiFi las junta en una sola ventana.

## Qué hace hoy

- **Control local** de luces Magic Home (con `flux_led`) y Tuya/SmartLife (con
  `tinytuya`, protocolos 3.3 y 3.4): prender, apagar, brillo, color y, en las que
  lo tienen, blanco cálido/frío.
- **Brillo arrastrando la tarjeta** hacia los costados: la tarjeta se llena de
  color como un nivel. También con el teclado (flechas).
- **Grupos**: varias luces con un nombre, que se prenden, apagan y cambian juntas.
  Si una no responde, las demás siguen y la tarjeta avisa cuál falló.
- **Moods**: guardan cómo están algunas luces (prendida o apagada, color o blanco,
  brillo) y las vuelven a dejar así con un clic.
- **Deshacer**: botón con la flechita o Ctrl+Z. Vuelve atrás hasta 10 pasos
  (prender, apagar, brillo, color, moods, grupos).
- **Interfaz web en una ventana de escritorio**: se abre en Edge en modo app (sin
  barra de direcciones). Al cerrar la ventana, la app termina.

## Requisitos

- Windows con Microsoft Edge (probado en Windows 10; la ventana y algunos detalles
  usan Windows).
- Python 3 (probado con 3.15).
- La compu y las luces en la misma red WiFi.

## Instalación

```powershell
pip install flask tinytuya flux_led
```

Son los únicos paquetes externos que usa el código: `flask` para el servidor local,
`tinytuya` para las luces Tuya y `flux_led` para la Magic Home.

### 1. Claves locales de las luces Tuya

Las luces Tuya solo aceptan órdenes locales con su clave (`local_key`). Se consigue
una vez con el asistente de tinytuya. Los pasos de la web de Tuya pueden cambiar;
esta es la idea general:

1. Crear una cuenta en la plataforma de desarrolladores de Tuya (iot.tuya.com) y un
   proyecto de nube. Al crearlo, elegir el centro de datos de tu región (para
   Argentina: **Western America**).
2. Autorizar en el proyecto los servicios de API **IoT Core** y
   **Authorization Token Management**.
3. Vincular la cuenta de la app SmartLife al proyecto (escaneando el QR desde la app).
4. Correr el asistente en la carpeta del proyecto y pegar lo que pide: Access ID,
   Access Secret y región (para Western America, `us`):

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

### 4. Qué luces usa la app

La lista está al final de `luces_lib.py` (`LUCES`). Cada luz Tuya lleva el nombre
que se ve en la app, el `name` de `devices.json`, la versión de protocolo (3.3 o
3.4) y si tiene modo blanco.

Conviene reservar en el router una IP fija para cada luz: si cambia, hay que
actualizar `devices.json` o `config_local.json`.

## Uso

```powershell
python app.py
```

Abre la ventana con las luces reales. Solo puede haber una abierta: si ya hay una,
la trae al frente.

```powershell
python app.py --demo
```

Luces simuladas: no lee `devices.json` ni `config_local.json`, ni manda nada a la
red. Sirve para probar la interfaz. Sus grupos y moods se guardan aparte, en la
carpeta temporal.

Para un acceso directo sin consola: `pythonw app.py`, con el ícono `luces.ico`.
Si la app no abre, el motivo queda en `%LOCALAPPDATA%\LucesWifi\errores.log`
(sin claves ni IPs).

### Archivos del proyecto

- `app.py`: abre la ventana.
- `servidor.py`: servidor local que sirve la interfaz y habla con las luces.
- `web/`: la interfaz (`index.html`, `app.js`, `estilos.css`).
- `luces_lib.py`: control de las luces reales. `luces_demo.py`: luces simuladas.
- `grupos.py`, `moods.py`: grupos y moods.
- `config_local.example.json`: modelo de `config_local.json`, con valores falsos.
- `app_luces.py`: la interfaz anterior, de escritorio (tkinter).
- `diagnostico*.py`, `prueba_velador.py`: scripts sueltos de prueba que hablan con
  las luces reales.

## Seguridad

- **Lo que nunca se sube** (está en el `.gitignore`):
  - `devices.json`, `tinytuya.json`, `tuya-raw.json` y `snapshot.json`: claves, IDs
    e IPs de las luces.
  - `config_local.json`: la IP de la Magic Home.
  - `estado_luces.json`, `grupos.json` y `moods.json` (y sus `.bak`): no tienen
    claves, pero describen la casa.
  - `.env`.
- **Claves del proyecto de Tuya**: el Access ID y el Access Secret se escriben solo
  en la terminal, cuando los pide el asistente. Nunca en chats ni en el repo. Si se
  filtran, se regeneran en la web de Tuya con **Reset Key**, en
  Authorization > Cloud Authorization.
- **Solo esta compu**: el servidor escucha en `127.0.0.1` (localhost), en un
  puerto que cambia cada vez. Otra compu de la red no puede conectarse.
- **Solo la ventana de la app**: cada vez que abre, la app genera un código que solo
  conoce su ventana. Sin ese código el servidor no acepta órdenes, así que otra
  página abierta en el navegador no puede manejar las luces.
- La interfaz nunca muestra claves, IDs ni IPs, y el log de errores las tapa.

## Limitaciones conocidas

- Solo Windows, y solo funciona con la app abierta.
- Si cambiás una luz desde otra app (SmartLife, Magic Home), Luces WiFi no se entera
  hasta volver a leerla. Deshacer vuelve al último estado que la app conocía.
- Si una luz está en un efecto (por ejemplo, la Magic Home), no informa su color ni
  su brillo: se puede prender y apagar, pero no se puede guardar en un mood, y
  Deshacer solo la vuelve a prendida o apagada.
- Si una luz está apagada y le cambiás el brillo o el color, Deshacer no recupera
  esos valores: solo la deja apagada.

## Lo que viene

- **Foco del living**: sumarlo a la app.
- **Comedero**: funciona a batería y va por la nube de Tuya, no por la red local,
  así que necesita otro camino.
- **Horarios de las apps originales**: ver en una sola pantalla los horarios de cada
  luz (Magic Home por `flux_led`, Tuya por su API de nube) y crear o editar los
  simples. Los ejecutan las luces, así que andan con la compu apagada.
