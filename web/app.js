"use strict";

// ---------- conexión con el servidor local ----------

// El código secreto llega una vez en la dirección (?t=...) y se guarda en la pestaña
const parametros = new URLSearchParams(location.search);
if (parametros.get("t")) {
  sessionStorage.setItem("token", parametros.get("t"));
  history.replaceState(null, "", "/");
}
const TOKEN = sessionStorage.getItem("token") || "";

class ErrorApi extends Error {
  constructor(mensaje, estado) {
    super(mensaje);
    this.estado = estado;
  }
}

async function api(ruta, datos) {
  const opciones = { method: datos === undefined ? "GET" : "POST", headers: { "X-Token": TOKEN } };
  if (datos !== undefined) {
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(datos);
  }
  let resp;
  try {
    resp = await fetch(ruta, opciones);
  } catch {
    mostrarConexion(false);
    throw new ErrorApi("Sin conexión con la app", 0);
  }
  mostrarConexion(true);
  const cuerpo = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = new ErrorApi(cuerpo.error || "Error", resp.status);
    err.datos = cuerpo;
    throw err;
  }
  return cuerpo;
}

function mostrarConexion(ok) {
  document.getElementById("conexion").hidden = ok;
}

// ---------- estado de la pantalla ----------

const quieto = matchMedia("(prefers-reduced-motion: reduce)");
// El mismo resorte del CSS; los navegadores viejos no conocen linear()
const RESORTE = CSS.supports("transition-timing-function", "linear(0, 1)")
  ? getComputedStyle(document.documentElement).getPropertyValue("--resorte").trim() : "cubic-bezier(0.34, 1.3, 0.64, 1)";

const luces = []; // {id, nombre, blanco, tieneColor, tieneTemperatura, controles, pedido, elegido, estado, aviso, version}
let grupos = [];
const avisoGrupo = {}; // nombre del grupo -> texto
const pedidoGrupo = {}; // nombre del grupo -> valores puestos mientras la orden está en camino
const elegidoGrupo = {}; // nombre del grupo -> último {tono, sat, color} elegido con las barras
const abiertas = new Set(); // tarjetas con la sección de más controles abierta ("luz:Techo", "grupo:Pieza")
let moods = [];
let moodAplicando = null; // nombre del mood que se está aplicando
let moodActivo = null; // el mood que se resalta: el último aplicado sin fallas, o el que se deduce de las luces
let leyendoParaMood = false;
let arrastrando = null; // deslizante que se está moviendo: no redibujamos su tarjeta
const pendientes = new Set();

// ---------- íconos de las luces ----------
// Un dibujo por tipo de luz, elegido por el nombre que ya muestra la app
// (no se lee ningún archivo). Trazo fino, como los símbolos de iOS.
const svgIcono = (trazos) => `<svg class="icono-luz" viewBox="0 0 24 24" aria-hidden="true">${trazos}</svg>`;
const ICONOS = {
  velador: svgIcono('<path d="M7.6 4h8.8l2.6 7.2H5z"/><path d="M12 11.2v6.3"/><path d="M8.2 20.3h7.6"/>' +
                    '<path class="destello" d="M9.2 14.2l-1 1.4M14.8 14.2l1 1.4"/>'),
  plafon: svgIcono('<path d="M3.5 4.5h17"/><path d="M12 4.5v2.6"/><path d="M5 14.2a7 7 0 0 1 14 0z"/>' +
                   '<path class="destello" d="M8.4 17.6l-1 1.9M12 18.3v2.3M15.6 17.6l1 1.9"/>'),
  tira: svgIcono('<rect x="2.5" y="9.3" width="19" height="5.4" rx="2.7"/>' +
                 '<g class="puntos"><circle cx="6.6" cy="12" r="1"/><circle cx="10.2" cy="12" r="1"/>' +
                 '<circle cx="13.8" cy="12" r="1"/><circle cx="17.4" cy="12" r="1"/></g>'),
  pie: svgIcono('<path d="M8.6 3.2h6.8l2.1 5.6h-11z"/><path d="M12 8.8v11.4"/><path d="M8.4 20.6h7.2"/>'),
  escritorio: svgIcono('<path d="M5.5 20.5h8"/><path d="M9.5 20.5l-2-6.6 5.4-4.4"/>' +
                       '<path d="M12.6 9.6l2.8-3.8 5 3.6-2.8 3.8z"/><path class="destello" d="M17.6 15.2l.9 1.8"/>'),
  bombita: svgIcono('<path d="M9.6 18h4.8M10.6 21h2.8"/>' +
                    '<path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>'),
  grupo: svgIcono('<path d="M4 10.6l8-6.4 8 6.4v8.6a1.3 1.3 0 0 1-1.3 1.3H5.3A1.3 1.3 0 0 1 4 19.2z"/>' +
                  '<path d="M12 11.4a2.6 2.6 0 0 0-1.5 4.7v1.4h3v-1.4a2.6 2.6 0 0 0-1.5-4.7z"/>'),
};
const TIPOS_DE_LUZ = [
  [/velador|mesa|mesita|noche|lampara/, "velador"],
  [/techo|plafon|comedor|cocina|central|pasillo/, "plafon"],
  [/tira|led|cama|strip|tele|tv|repisa|estante/, "tira"],
  [/\bpie\b/, "pie"],
  [/escritorio|desk|estudio/, "escritorio"],
];
function iconoDe(nombre) {
  const n = nombre.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const tipo = TIPOS_DE_LUZ.find(([patron]) => patron.test(n));
  return ICONOS[tipo ? tipo[1] : "bombita"];
}
const ICONO_FLECHA = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>';
const ICONO_MAS = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/></svg>';

function esc(texto) {
  return String(texto).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// ---------- colores ----------

const ORO = [233, 214, 160];

function mezclar(a, b, t) {
  return a.map((x, i) => Math.round(x + (b[i] - x) * t));
}

function colorDeLuz(c) {
  if (!c) return null;
  if (c.modo === "white" && c.temperatura != null) {
    // 0 = cálida (ámbar), 100 = fría (azulada)
    return mezclar([255, 186, 104], [214, 228, 255], c.temperatura / 100);
  }
  return c.color || null;
}

function esClaro(rgb) {
  const [r, g, b] = rgb.map((v) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.28;
}

function estiloPrendida(rgb) {
  rgb = rgb || ORO;
  // Un poco suavizado hacia el dorado para que no sea un color plano
  const base = mezclar(rgb, ORO, 0.18);
  const claro = mezclar(base, [255, 255, 255], 0.42);
  const oscuro = mezclar(base, [36, 32, 28], 0.32);
  const texto = esClaro(base) ? "#2a2419" : "#fbfaf7";
  // Tres colores sueltos (y no el degradé armado) para que el CSS pueda animar el cambio
  return `--luz-claro: rgb(${claro}); --luz-base: rgb(${base}); --luz-oscuro: rgb(${oscuro}); --texto-luz: ${texto};`;
}

function estiloIcono(rgb) {
  return `--color-icono: rgb(${rgb}); --texto-icono: ${esClaro(rgb) ? "#2a2419" : "#fff"};`;
}

// Cómo se nombra donde corre la app (su reloj es el que se compara con el de la luz)
const EN_CELULAR = /Android/.test(navigator.userAgent);
const EQUIPO = EN_CELULAR ? "celular" : "compu", EL_EQUIPO = EN_CELULAR ? "el celular" : "la compu";
for (const x of document.querySelectorAll("[data-del-equipo]")) x.textContent = EN_CELULAR ? "del celular" : "de la compu";
const aHex = (rgb) => "#" + rgb.map((v) => v.toString(16).padStart(2, "0")).join("");

function deHex(hex) {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
}

// Las luces informan el color a intensidad máxima (el brillo va aparte)
function aIntensidadMaxima(rgb) {
  const mayor = Math.max(...rgb);
  return mayor ? rgb.map((v) => Math.round((v * 255) / mayor)) : [255, 255, 255];
}

// ---------- tono y saturación ----------
// Las luces informan el color a intensidad máxima (el brillo va aparte), así
// que alcanza con tono (0-360) y saturación (0-100) para describirlo.

function aTonoSat(rgb) {
  const [r, g, b] = rgb.map((v) => v / 255);
  const mayor = Math.max(r, g, b);
  const menor = Math.min(r, g, b);
  const d = mayor - menor;
  if (!mayor) return null; // negro: no dice nada del color
  let tono = null; // en un blanco puro el tono no existe
  if (d) {
    const h = mayor === r ? ((g - b) / d) % 6 : mayor === g ? (b - r) / d + 2 : (r - g) / d + 4;
    tono = Math.round(h * 60 + 360) % 360;
  }
  return { tono, sat: Math.round((d / mayor) * 100) };
}

function deTonoSat(tono, sat) {
  // El canal más fuerte a 255, el más débil a 255 × (1 − saturación), el del medio según el tono
  const s = sat / 100;
  const canal = (n) => {
    const k = (n + tono / 60) % 6;
    return Math.round(255 * (1 - s * Math.max(0, Math.min(k, 4 - k, 1))));
  };
  return [canal(5), canal(3), canal(1)];
}

// Qué muestran las barras para un color. Si es (casi) el que elegiste, se
// quedan donde las soltaste: la ida y vuelta por la luz redondea un poco.
function tonoSatDe(color, elegido) {
  if (!color) return { tono: null, sat: null };
  if (elegido && elegido.color.every((v, k) => Math.abs(v - color[k]) <= 3)) {
    return { tono: elegido.tono, sat: elegido.sat };
  }
  const ts = aTonoSat(color);
  if (!ts) return { tono: null, sat: null };
  return { tono: ts.tono ?? (elegido ? elegido.tono : 0), sat: ts.sat };
}

function htmlTonoSat(accion, ts, deshabilitada, nombre) {
  const sinDato = ts.tono == null;
  const puro = deTonoSat(ts.tono ?? 0, 100);
  const dis = deshabilitada ? "disabled" : "";
  return `
    <label class="control">
      <input type="range" class="tono ${sinDato ? "sin-dato" : ""}" data-accion="${accion}" data-barra="tono"
             min="0" max="360" value="${ts.tono ?? 0}" aria-label="Tono de ${esc(nombre)}" ${dis}>
    </label>
    <label class="control">
      <input type="range" class="saturacion ${sinDato ? "sin-dato" : ""}" data-accion="${accion}" data-barra="sat"
             min="0" max="100" value="${ts.sat ?? 100}" style="--tono-puro: rgb(${puro})"
             aria-label="Saturación de ${esc(nombre)}" ${dis}>
    </label>`;
}

// Las mismas dos barras, en las ventanas de horarios: guardan el color en un campo oculto
function ponerColor(barras, hex) {
  const ts = aTonoSat(deHex(hex)) || { tono: 0, sat: 100 };
  barras.querySelector('[type="hidden"]').value = hex;
  barras.querySelector('[data-parte="tono"]').value = ts.tono ?? 0;
  const sat = barras.querySelector('[data-parte="sat"]');
  sat.value = ts.sat;
  sat.style.setProperty("--tono-puro", `rgb(${deTonoSat(ts.tono ?? 0, 100)})`);
}
document.addEventListener("input", (e) => {
  const barras = e.target.dataset.parte && e.target.closest(".barras-color");
  if (!barras) return;
  const tono = Number(barras.querySelector('[data-parte="tono"]').value), sat = barras.querySelector('[data-parte="sat"]');
  sat.style.setProperty("--tono-puro", `rgb(${deTonoSat(tono, 100)})`);
  barras.querySelector('[type="hidden"]').value = aHex(deTonoSat(tono, Number(sat.value)));
}, true); // antes que la ventana, que lee el campo oculto
const htmlResumenColor = (rgb, brillo) =>
  `<span class="muestra" style="background: rgb(${rgb.map(Number).join(",")})" aria-hidden="true"></span>${Number(brillo)} %`;

// El color que marcan las dos barras de una tarjeta. La que no tiene dato
// (y no tocaste) usa un valor por defecto: tono 0, saturación 100.
function colorDeBarras(tarjeta, accion) {
  const barra = (cual) => tarjeta.querySelector(`[data-accion="${accion}"][data-barra="${cual}"]`);
  const tonoEl = barra("tono");
  const satEl = barra("sat");
  const tono = tonoEl.classList.contains("sin-dato") ? 0 : Number(tonoEl.value);
  const sat = satEl.classList.contains("sin-dato") ? 100 : Number(satEl.value);
  return { tono, sat, color: deTonoSat(tono, sat) };
}

// ---------- sección desplegable ----------
// Los controles de color (y el modo del Velador) van en una sección que se abre
// con una flechita. Si está abierta lo recuerda "abiertas", así que volver a
// dibujar la tarjeta no la cierra.

function htmlFlecha(clave, id, nombre) {
  const abierta = abiertas.has(clave);
  return `<button class="flecha" data-accion="desplegar" data-clave="${esc(clave)}" aria-expanded="${abierta}"
                  aria-controls="${id}" aria-label="Más controles de ${esc(nombre)}">${ICONO_FLECHA}</button>`;
}

function htmlDesplegable(clave, id, contenido) {
  const abierta = abiertas.has(clave);
  // Cerrada queda "inert": sus controles no se alcanzan con Tab
  return `
    <div class="desplegable ${abierta ? "abierta" : ""}" id="${id}" ${abierta ? "" : "inert"}>
      <div class="desplegable-dentro">${contenido}</div>
    </div>`;
}

// ---------- valores pedidos ----------
// Mientras una orden está en camino, la tarjeta muestra el valor que pusiste
// (luz.pedido) por encima del último valor leído (luz.controles). Al terminar
// se usa lo que devuelve la luz: si la orden salió bien coincide, y si falló
// vuelve al valor real.

function pedidoDe(accion, datos) {
  switch (accion) {
    case "encender": return { encendida: true };
    case "apagar": return { encendida: false };
    case "brillo": return { brillo: datos.valor };
    case "color": return { modo: "colour", color: aIntensidadMaxima(deHex(datos.color)) };
    case "modo": return { modo: datos.valor };
    case "temperatura": return { modo: "white", temperatura: datos.valor };
    default: return {};
  }
}

function vista(luz) {
  if (!luz.controles) return null;
  return { ...luz.controles, ...luz.pedido };
}

// ---------- luces ----------

function estadoVisual(luz) {
  if (luz.estado === "consultando") return { clase: "consultando", texto: "Consultando…" };
  if (luz.estado === "no-responde") return { clase: "no-responde", texto: luz.lejos ? "Solo en casa" : "Sin respuesta" };
  if (luz.estado === "error") return { clase: "error", texto: "Error" };
  if (!luz.controles) return { clase: "consultando", texto: "Consultando…" };
  const c = vista(luz);
  // Prendida: alcanza con el brillo (el color de la tarjeta ya dice que está prendida)
  if (c.encendida) return { clase: "prendida", texto: c.brillo != null ? `${c.brillo}%` : "Prendida" };
  return { clase: "apagada", texto: "Apagada" };
}

function htmlLuz(luz) {
  const c = vista(luz);
  const vis = estadoVisual(luz);
  const prendida = !!(c && c.encendida) && luz.estado !== "no-responde";
  const sinRespuesta = luz.estado === "no-responde" || luz.estado === "error" || !c;
  const bloqueada = sinRespuesta;
  const enBlanco = c && c.modo === "white";
  const rgb = colorDeLuz(c);
  const clases = ["tarjeta", "luz", prendida ? "prendida" : "", sinRespuesta ? "sin-respuesta" : ""].join(" ");
  const brillo = c && c.brillo != null ? c.brillo : null;
  // --intensidad (0 a 1): cuánto "ilumina" la tarjeta alrededor
  const estilo = (prendida ? estiloPrendida(rgb) : "") + ` --intensidad: ${(brillo ?? 100) / 100};`;
  // Sin respuesta, el ícono queda gris y deshabilitado
  const icono = rgb && !sinRespuesta ? estiloIcono(rgb) : "";
  const barrasColor = luz.tieneColor && !enBlanco
    ? htmlTonoSat("color", tonoSatDe(c && c.color, luz.elegido), bloqueada, luz.nombre)
    : "";

  let modo = "";
  if (luz.blanco) {
    const t = c && c.temperatura != null ? c.temperatura : 50;
    modo = `${luz.tieneColor ? `
      <div class="segmento" role="group" aria-label="Modo">
        <button data-accion="modo" data-valor="white" aria-pressed="${c && c.modo === "white"}" ${bloqueada ? "disabled" : ""}>Blanco</button>
        <button data-accion="modo" data-valor="colour" aria-pressed="${c && c.modo === "colour"}" ${bloqueada ? "disabled" : ""}>Color</button>
      </div>` : ""}
      ${luz.tieneTemperatura && (enBlanco || !luz.tieneColor) ? `
      <label class="control">
        <input type="range" class="temperatura" data-accion="temperatura" min="0" max="100" value="${t}"
               aria-label="Temperatura del blanco" ${bloqueada ? "disabled" : ""}>
      </label>` : ""}`;
  }

  // Lo que va escondido: modo y temperatura (Velador) y tono y saturación
  const extra = modo + barrasColor;
  const clave = "luz:" + luz.nombre;
  const idExtra = "mas-luz-" + luz.id;

  return `
    <article class="${clases}" data-luz="${luz.id}" style="${estilo}">
      ${htmlNivel(brillo, luz.nombre, bloqueada)}
      <div class="luz-cuerpo">
        <div class="luz-cabeza">
          <button class="icono" style="${icono}" data-accion="interruptor"
                  aria-label="${prendida ? "Apagar" : "Prender"} ${esc(luz.nombre)}" ${bloqueada ? "disabled" : ""}>${iconoDe(luz.nombre)}</button>
          ${extra.trim() ? htmlFlecha(clave, idExtra, luz.nombre) : ""}
        </div>
        <div class="luz-texto">
          <h3>${esc(luz.nombre)}</h3>
          <p class="luz-estado est-${vis.clase}">${esc(vis.texto)}</p>
        </div>
        ${extra.trim() ? htmlDesplegable(clave, idExtra, extra) : ""}
        <p class="aviso">${esc(luz.aviso || "")}</p>
      </div>
    </article>`;
}

// ---------- brillo: nivel de la tarjeta ----------
// La tarjeta se llena de color hasta el % de brillo. Esa capa (detrás del
// contenido) es además el control de brillo para el teclado (role="slider").
// Sin dato de brillo arranca en 100, como la barra que había antes.

function htmlNivel(brillo, nombre, bloqueado) {
  const v = brillo ?? 100;
  return `
    <div class="nivel" role="slider" ${bloqueado ? 'aria-disabled="true"' : 'tabindex="0"'}
         aria-label="Brillo de ${esc(nombre)}" aria-valuemin="1" aria-valuemax="100" aria-valuenow="${v}"
         aria-valuetext="${brillo != null ? brillo + "%" : "sin dato"}" style="--nivel: ${v}%"
         ${brillo == null ? "data-sin-dato" : ""}>
      <span class="nivel-numero" aria-hidden="true">${v}%</span>
    </div>`;
}

// ---------- redibujo ----------
// Al volver a dibujar no se reemplaza la tarjeta: se le cambian solo los
// atributos y textos que cambiaron. Así los elementos siguen siendo los mismos,
// el CSS anima el cambio (color, sección desplegable), no hay parpadeo y el foco no se pierde.

function parcharAtributos(viejo, nuevo) {
  for (const { name } of [...viejo.attributes]) {
    if (!nuevo.hasAttribute(name)) viejo.removeAttribute(name);
  }
  for (const { name, value } of [...nuevo.attributes]) {
    if (viejo.getAttribute(name) !== value) viejo.setAttribute(name, value);
  }
  // En un deslizante ya movido, el atributo "value" no mueve la barra: va la propiedad
  if (viejo.tagName === "INPUT" && viejo.value !== nuevo.value) viejo.value = nuevo.value;
}

function parcharHijos(viejo, nuevo) {
  const antes = [...viejo.childNodes];
  const despues = [...nuevo.childNodes];
  despues.forEach((n, i) => {
    const v = antes[i];
    if (!v) {
      viejo.append(n);
    } else if (v.nodeType !== n.nodeType || v.nodeName !== n.nodeName) {
      v.replaceWith(n);
    } else if (n.nodeType === Node.ELEMENT_NODE) {
      parcharAtributos(v, n);
      parcharHijos(v, n);
    } else if (v.nodeValue !== n.nodeValue) {
      v.nodeValue = n.nodeValue;
    }
  });
  antes.slice(despues.length).forEach((v) => v.remove());
}

function desdeHtml(html) {
  const plantilla = document.createElement("template");
  plantilla.innerHTML = html.trim();
  return plantilla.content;
}

function dibujarLuz(luz) {
  pedirAmbiente();
  const viejo = document.querySelector(`[data-luz="${luz.id}"]`);
  if (viejo && arrastrando && viejo.contains(arrastrando)) {
    pendientes.add("luz:" + luz.id);
    return;
  }
  const nuevo = desdeHtml(htmlLuz(luz)).firstElementChild;
  if (viejo) {
    parcharAtributos(viejo, nuevo);
    parcharHijos(viejo, nuevo);
  } else {
    document.getElementById("luces").insertBefore(nuevo, document.getElementById("comedero-caja"));
  }
}

async function leerLuz(luz) {
  const version = luz.version;
  luz.estado = "consultando";
  dibujarLuz(luz);
  try {
    const r = await api(`/api/luces/${luz.id}`);
    if (luz.version !== version) return; // tocaste algo mientras leíamos: gana lo tuyo
    if (!luz.controles) deducirMood(); // recién se abre la app
    luz.controles = r.controles;
    luz.pedido = {};
    luz.estado = "ok";
    luz.aviso = "";
  } catch (e) {
    if (luz.version !== version) return;
    luz.pedido = {}; // vuelve al último valor real
    luz.estado = e.estado === 503 ? "no-responde" : luz.controles && e.estado === 409 ? "ok" : "error";
    luz.aviso = e.estado === 503 ? "" : e.message;
    luz.lejos = e.message === "Solo en casa";
  }
  actualizar(luz);
}

// Guarda el paso para Deshacer (con lo que se veía antes) y manda la orden
async function ordenLuz(luz, accion, datos = {}) {
  const paso = guardarPaso(textoOrdenLuz(luz, accion, datos), [luz]);
  let salio = false;
  try {
    salio = await mandarOrdenLuz(luz, accion, datos);
  } finally {
    terminarPaso(paso, salio);
  }
}

// Devuelve true si la luz recibió la orden
async function mandarOrdenLuz(luz, accion, datos) {
  soltarMoodActivo();
  luz.version++;
  const version = luz.version;
  luz.pedido = { ...luz.pedido, ...pedidoDe(accion, datos) }; // el control queda donde lo pusiste
  luz.estado = "consultando";
  luz.aviso = "";
  dibujarLuz(luz);
  let salio = false;
  try {
    const r = await api(`/api/luces/${luz.id}/${accion}`, datos);
    salio = true;
    if (luz.version !== version) return salio; // hay una orden más nueva: ella decide
    luz.estado = "ok";
    if (r.controles) {
      luz.controles = r.controles; // el valor real: si coincide con el tuyo, no cambia nada
    } else {
      luz.controles = { ...luz.controles, ...luz.pedido }; // la orden salió, pero no se pudo releer
      luz.aviso = "Hecho, pero no se pudo volver a leer la luz";
    }
    luz.pedido = {};
  } catch (e) {
    if (luz.version !== version) return salio;
    luz.pedido = {}; // falló: vuelve al valor real
    if (e.estado === 503) {
      luz.estado = "no-responde";
      luz.lejos = e.message === "Solo en casa";
    } else {
      luz.estado = luz.controles ? "ok" : "error";
      luz.aviso = e.message;
    }
  }
  actualizar(luz);
  return salio;
}

function actualizar(luz) {
  dibujarLuz(luz);
  dibujarGrupos();
}

// ---------- grupos ----------

function lucesDeGrupo(g) {
  return luces.filter((l) => g.luces.includes(l.nombre));
}

function htmlGrupo(g, i) {
  const suyas = lucesDeGrupo(g);
  const pedido = pedidoGrupo[g.nombre] || {};
  const prendidas = suyas.filter((l) => l.controles && vista(l).encendida && l.estado !== "no-responde");
  const prendido = pedido.encendido ?? prendidas.length > 0;
  const colores = prendidas.map((l) => colorDeLuz(vista(l))).filter(Boolean);
  const promedio = pedido.color ?? (colores.length
    ? [0, 1, 2].map((k) => Math.round(colores.reduce((s, c) => s + c[k], 0) / colores.length))
    : null);
  const brillos = prendidas.map((l) => vista(l).brillo).filter((b) => b != null);
  const brillo = pedido.brillo ?? (brillos.length ? Math.round(brillos.reduce((a, b) => a + b, 0) / brillos.length) : 100);
  const resumen = prendido ? `${prendidas.length} de ${g.luces.length} prendidas` : "Apagado";
  const clave = "grupo:" + g.nombre;
  const idExtra = "mas-grupo-" + i;
  const extra = suyas.some((l) => l.tieneColor)
    ? htmlTonoSat("grupo-color", tonoSatDe(promedio, elegidoGrupo[g.nombre]), false, g.nombre)
    : "";
  return `
    <article class="tarjeta grupo ${prendido ? "prendida" : ""}" data-grupo="${i}" data-prendido="${prendido}"
             style="${prendido ? estiloPrendida(promedio) : ""} --intensidad: ${brillo / 100};">
      ${htmlNivel(brillo, g.nombre, false)}
      <div class="grupo-fila">
        <button class="icono" style="${prendido && promedio ? estiloIcono(promedio) : ""}" data-accion="grupo-interruptor"
                aria-label="${prendido ? "Apagar" : "Prender"} ${esc(g.nombre)}">${ICONOS.grupo}</button>
        <div class="grupo-nombre">
          <h3>${esc(g.nombre)}</h3>
          <p class="grupo-luces" title="${esc(g.luces.join(" · "))}">${esc(resumen)}</p>
        </div>
        ${extra ? htmlFlecha(clave, idExtra, g.nombre) : ""}
        <button class="redondo" data-accion="grupo-editar" title="Editar grupo" aria-label="Editar ${esc(g.nombre)}">${ICONO_MAS}</button>
      </div>
      ${extra ? htmlDesplegable(clave, idExtra, extra) : ""}
      <p class="aviso">${esc(avisoGrupo[g.nombre] || "")}</p>
    </article>`;
}

function dibujarGrupos() {
  const caja = document.getElementById("grupos");
  if (arrastrando && caja.contains(arrastrando)) {
    pendientes.add("grupos");
    return;
  }
  const html = grupos.length
    ? grupos.map(htmlGrupo).join("")
    : '<p class="grupo-vacio">Todavía no hay grupos. Creá uno con el botón +.</p>';
  parcharHijos(caja, desdeHtml(html));
}

async function cargarGrupos() {
  try {
    const r = await api("/api/grupos");
    grupos = r.grupos;
    const aviso = document.getElementById("aviso-grupos");
    aviso.hidden = !r.aviso;
    aviso.textContent = r.aviso || "";
  } catch (e) {
    const aviso = document.getElementById("aviso-grupos");
    aviso.hidden = false;
    aviso.textContent = "No se pudieron cargar los grupos: " + e.message;
  }
  dibujarGrupos();
}

async function ordenGrupo(g, accion, datos = {}) {
  const suyas = lucesDeGrupo(g);
  const paso = guardarPaso(textoOrdenGrupo(g, accion, datos), suyas);
  let salio = false;
  soltarMoodActivo();
  avisoGrupo[g.nombre] = "…";
  // El grupo y sus luces muestran el valor que pusiste mientras la orden está en camino
  const pedidoLuz = pedidoDe(accion, datos);
  pedidoGrupo[g.nombre] = {
    encendido: "encendida" in pedidoLuz ? pedidoLuz.encendida : undefined,
    brillo: pedidoLuz.brillo,
    color: pedidoLuz.color,
  };
  // Las luces del grupo pasan a "consultando" y una lectura vieja no las pisa
  suyas.forEach((l) => {
    l.version++;
    if (l.controles && (accion !== "color" || l.tieneColor)) l.pedido = { ...l.pedido, ...pedidoLuz };
    l.estado = "consultando";
    dibujarLuz(l);
  });
  dibujarGrupos();
  try {
    const r = await api("/api/grupos/accion", { nombre: g.nombre, accion, ...datos });
    const partes = [];
    if (r.fallas.length) partes.push("Falló: " + r.fallas.join(", "));
    if (r.salteadas.length) partes.push("Salteada: " + r.salteadas.join(", "));
    if (r.desconocidas.length) partes.push("No existe: " + r.desconocidas.join(", "));
    avisoGrupo[g.nombre] = partes.join(" · ");
    salio = r.fallas.length < suyas.length; // con que una luz la haya recibido, hay algo que deshacer
  } catch (e) {
    avisoGrupo[g.nombre] = e.message;
  }
  terminarPaso(paso, salio);
  delete pedidoGrupo[g.nombre];
  dibujarGrupos();
  // Cómo quedó cada luz: la lectura reemplaza lo pedido (si una falló, vuelve a su valor real)
  suyas.forEach(leerLuz);
}

// ---------- moods ----------

const ICONO_SUMAR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';

// Color con el que se ve una luz dentro de un mood (formato común de moods.json)
function colorDeEstado(e) {
  if (!e || !e.encendida) return [74, 74, 79];
  if (e.modo === "blanco") return colorDeLuz({ modo: "white", temperatura: e.temperatura });
  return e.color;
}

function fondoCirculo(m) {
  const colores = [...new Set(Object.values(m.luces).map((e) => String(colorDeEstado(e))))].map((c) => c.split(",").map(Number));
  if (colores.length === 1) {
    const c = colores[0];
    return `radial-gradient(circle at 35% 30%, rgb(${mezclar(c, [255, 255, 255], 0.45)}), rgb(${c}) 70%)`;
  }
  const paradas = colores.map((c) => `rgb(${c})`);
  return `conic-gradient(from 210deg, ${paradas.join(", ")}, ${paradas[0]})`;
}

// Lo que se ve en la tarjeta de una luz mientras se aplica el mood
function pedidoDeEstado(e) {
  if (!e.encendida) return { encendida: false };
  if (e.modo === "blanco") return { encendida: true, modo: "white", temperatura: e.temperatura, brillo: e.brillo };
  return { encendida: true, modo: "colour", color: e.color, brillo: e.brillo };
}

function resumenEstado(e) {
  if (!e.encendida) return "apagada";
  if (e.modo === "blanco") return `blanco, ${e.brillo}%`;
  return `color, ${e.brillo}%`;
}

// Cada mood es un círculo; el nombre va en la etiqueta flotante (y en aria-label), o abajo en el celular
function htmlMood(m, i) {
  const aplicando = moodAplicando === m.nombre;
  const clases = ["mood", moodActivo === m.nombre ? "activo" : "", aplicando ? "aplicando" : ""].join(" ");
  let etiqueta = m.nombre;
  if (m.faltan.length) etiqueta += " · falta " + m.faltan.join(", ");
  if (aplicando) etiqueta += " · aplicando…";
  return `
    <div class="${clases}" data-mood="${i}" data-etiqueta="${esc(etiqueta)}">
      <button class="mood-boton" data-accion="mood-aplicar" ${moodAplicando ? "disabled" : ""}
              aria-label="${esc(etiqueta)}" ${aplicando ? 'aria-busy="true"' : ""}>
        <span class="mood-circulo" style="background: ${fondoCirculo(m)}" aria-hidden="true"></span>
        <span class="mood-nombre" aria-hidden="true">${esc(m.nombre)}</span>
      </button>
      <button class="mood-mas" data-accion="mood-editar"
              aria-label="Renombrar o borrar ${esc(m.nombre)}">${ICONO_MAS}</button>
    </div>`;
}

function dibujarMoods() {
  if (orden && orden.mood) {
    pendientes.add("moods"); // se está moviendo uno: se redibuja al soltarlo
    return;
  }
  const texto = leyendoParaMood ? "Leyendo luces…" : "Guardar mood";
  const nuevo = `
    <div class="mood nuevo" data-etiqueta="${texto}">
      <button class="mood-boton" data-accion="mood-nuevo" aria-label="${texto}" ${leyendoParaMood ? "disabled" : ""}>
        <span class="mood-circulo" aria-hidden="true">${ICONO_SUMAR}</span>
        <span class="mood-nombre" aria-hidden="true">${leyendoParaMood ? "Leyendo…" : "Nuevo"}</span>
      </button>
    </div>`;
  document.getElementById("moods").innerHTML = moods.map(htmlMood).join("") + nuevo;
  refrescarEtiquetaMood();
}

// ---------- etiqueta flotante con el nombre del mood ----------
// Una sola etiqueta con position: fixed, así no la corta la columna ni la tapan las tarjetas.

const etiquetaMood = document.getElementById("etiqueta-mood");
let anclaEtiqueta = null; // índice del mood (o "nuevo") que la está mostrando

function claveChip(chip) {
  return chip.dataset.mood !== undefined ? chip.dataset.mood : "nuevo";
}

function chipDeClave(clave) {
  const lista = document.getElementById("moods");
  return clave === "nuevo" ? lista.querySelector(".mood.nuevo") : lista.querySelector(`[data-mood="${clave}"]`);
}

function mostrarEtiquetaMood(chip) {
  anclaEtiqueta = claveChip(chip);
  etiquetaMood.textContent = chip.dataset.etiqueta;
  etiquetaMood.hidden = false;
  const r = chip.getBoundingClientRect();
  const e = etiquetaMood.getBoundingClientRect();
  const margen = 8;
  let x, y;
  if (matchMedia("(max-width: 820px)").matches) {
    // fila arriba: la etiqueta va debajo del círculo
    x = r.left + r.width / 2 - e.width / 2;
    y = r.bottom + margen;
  } else {
    x = r.right + 10;
    y = r.top + r.height / 2 - e.height / 2;
  }
  x = Math.max(margen, Math.min(x, innerWidth - e.width - margen));
  y = Math.max(margen, Math.min(y, innerHeight - e.height - margen));
  etiquetaMood.style.left = x + "px";
  etiquetaMood.style.top = y + "px";
}

function ocultarEtiquetaMood() {
  anclaEtiqueta = null;
  etiquetaMood.hidden = true;
}

// Después de redibujar (por ejemplo al empezar o terminar de aplicar), actualiza el texto
function refrescarEtiquetaMood() {
  if (anclaEtiqueta === null) return;
  const chip = chipDeClave(anclaEtiqueta);
  if (chip && (chip.matches(":hover") || chip.contains(document.activeElement))) mostrarEtiquetaMood(chip);
  else ocultarEtiquetaMood();
}

const listaMoods = document.getElementById("moods");
listaMoods.addEventListener("mouseover", (e) => {
  const chip = e.target.closest(".mood");
  if (chip) mostrarEtiquetaMood(chip);
});
listaMoods.addEventListener("mouseleave", () => {
  // si quedó un círculo enfocado con el teclado, la etiqueta vuelve a él
  const foco = listaMoods.querySelector(":focus-visible");
  if (foco) mostrarEtiquetaMood(foco.closest(".mood"));
  else ocultarEtiquetaMood();
});
listaMoods.addEventListener("focusin", (e) => {
  const chip = e.target.closest(".mood");
  if (chip) mostrarEtiquetaMood(chip);
});
listaMoods.addEventListener("focusout", (e) => {
  if (!listaMoods.contains(e.relatedTarget) && !listaMoods.matches(":hover")) ocultarEtiquetaMood();
});
listaMoods.addEventListener("scroll", ocultarEtiquetaMood);
addEventListener("scroll", ocultarEtiquetaMood, { passive: true });
addEventListener("resize", ocultarEtiquetaMood);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && anclaEtiqueta !== null) ocultarEtiquetaMood();
});

// ---------- aviso flotante (resultado de aplicar, errores) ----------
// Se muestra al lado de la columna y se va solo a los 6 segundos: la línea de abajo dice cuánto le
// queda. Arrastrándolo hacia un costado se va antes; mientras se lo tiene agarrado, espera.

const AVISO_SEGUNDOS = 6;
const AVISO_SALIDA = 220; // ms, lo que tarda en irse
const avisosVivos = new Map(); // elemento -> {quitar, reloj, fin, resta, linea, salida}

function cortarAviso(el) {
  const a = avisosVivos.get(el);
  if (!a) return;
  clearTimeout(a.reloj);
  a.linea?.cancel();
  a.salida?.cancel();
  el.style.translate = "";
  avisosVivos.delete(el);
}

function quitarLuego(el, quitar, segundos = AVISO_SEGUNDOS) {
  cortarAviso(el);
  const a = { quitar, resta: segundos * 1000 };
  avisosVivos.set(el, a);
  if (!quieto.matches) {
    a.linea = el.animate([{ transform: "scaleX(1)" }, { transform: "scaleX(0)" }], { duration: a.resta, fill: "forwards", pseudoElement: "::after" });
  }
  correrAviso(el, a);
}

function correrAviso(el, a) {
  a.fin = Date.now() + a.resta;
  a.linea?.play();
  a.reloj = setTimeout(() => irseAviso(el, a), a.resta);
}

// lado: hacia dónde se va si se lo arrastró (-1 o 1); solo, baja un poco
function irseAviso(el, a, lado = 0) {
  clearTimeout(a.reloj);
  const listo = () => { cortarAviso(el); a.quitar(); };
  if (quieto.matches) return listo();
  a.salida = el.animate([{ translate: el.style.translate || "0px", opacity: 1 }, { translate: lado ? `${lado * 320}px` : "0px 12px", opacity: 0 }],
                        { duration: AVISO_SALIDA, easing: "ease-in", fill: "forwards" });
  a.reloj = setTimeout(listo, AVISO_SALIDA);
}

let avisoAgarrado = null; // {el, a, id, x0, dx}
document.addEventListener("pointerdown", (e) => {
  const el = e.target.closest(".aviso-flotante, .aviso-abajo"), a = avisosVivos.get(el);
  if (e.button !== 0 || avisoAgarrado || !a || a.salida || e.target.closest("button")) return;
  avisoAgarrado = { el, a, id: e.pointerId, x0: e.clientX, dx: 0 };
  clearTimeout(a.reloj);
  a.resta = Math.max(0, a.fin - Date.now());
  a.linea?.pause();
  try { el.setPointerCapture(e.pointerId); } catch { /* ya soltaste */ }
});
document.addEventListener("pointermove", (e) => {
  const g = avisoAgarrado;
  if (!g || e.pointerId !== g.id || avisosVivos.get(g.el) !== g.a) return;
  g.dx = e.clientX - g.x0;
  g.el.style.translate = `${g.dx}px`;
});
for (const fin of ["pointerup", "pointercancel"]) {
  document.addEventListener(fin, (e) => {
    const g = avisoAgarrado;
    if (!g || e.pointerId !== g.id) return;
    avisoAgarrado = null;
    if (avisosVivos.get(g.el) !== g.a) return; // mientras tanto llegó otro aviso
    if (fin === "pointerup" && Math.abs(g.dx) > 70) return irseAviso(g.el, g.a, Math.sign(g.dx));
    g.el.style.translate = "";
    if (g.dx && !quieto.matches) g.el.animate([{ translate: `${g.dx}px` }, { translate: "0px" }], { duration: 420, easing: RESORTE });
    correrAviso(g.el, g.a);
  });
}

function resultadoMoods(texto) {
  const el = document.getElementById("resultado-moods");
  el.textContent = texto;
  if (!texto) return cortarAviso(el);
  quitarLuego(el, () => { el.textContent = ""; });
  el.scrollIntoView({ block: "nearest", behavior: quieto.matches ? "auto" : "smooth" }); // en el celular puede quedar abajo del borde
}

function soltarMoodActivo() {
  if (moodActivo === null) return;
  moodActivo = null;
  dibujarMoods();
}

// ¿La luz está como dice el mood? Con margen: lo que devuelve la luz viene redondeado, y con poco
// brillo el color pierde precisión.
function comoEnMood(c, e) {
  if (c.encendida !== e.encendida) return false;
  if (!e.encendida) return true;
  const cerca = (a, b, margen) => typeof a === "number" && Math.abs(a - b) <= margen;
  if (!cerca(c.brillo, e.brillo, 5)) return false;
  if (e.modo === "blanco") return c.modo === "white" && cerca(c.temperatura, e.temperatura, 5);
  if (c.modo !== "colour" || !c.color) return false;
  const a = aIntensidadMaxima(c.color), b = aIntensidadMaxima(e.color), margen = Math.max(20, 300 / e.brillo);
  return a.every((x, i) => cerca(x, b[i], margen));
}

// Las luces cambiaron sin tocar esta pantalla (el otro equipo, el widget, un horario): se resalta el
// mood que coincide con cómo quedaron. Si coinciden varios, el que ya estaba o el que abarca más luces.
let esperaMood = null;
function deducirMood() {
  clearTimeout(esperaMood);
  esperaMood = setTimeout(() => {
    if (moodAplicando) return;
    if (luces.some((l) => l.estado === "consultando" || Object.keys(l.pedido).length)) return deducirMood();
    const coincide = (m) => {
      const suyas = luces.filter((l) => m.luces[l.nombre]);
      return suyas.length > 0 && suyas.every((l) => l.estado === "ok" && l.controles && comoEnMood(l.controles, m.luces[l.nombre]));
    };
    const posibles = moods.filter(coincide), cuantas = (m) => Object.keys(m.luces).length;
    const elegido = posibles.find((m) => m.nombre === moodActivo)
      || posibles.reduce((a, b) => (a && cuantas(a) >= cuantas(b) ? a : b), null);
    if ((elegido?.nombre ?? null) === moodActivo) return;
    moodActivo = elegido?.nombre ?? null;
    dibujarMoods();
  }, 400);
}

async function cargarMoods() {
  const aviso = document.getElementById("aviso-moods");
  try {
    const r = await api("/api/moods");
    moods = r.moods;
    aviso.hidden = !r.aviso;
    aviso.textContent = r.aviso || "";
  } catch (e) {
    aviso.hidden = false;
    aviso.textContent = "No se pudieron cargar los moods: " + e.message;
  }
  if (!aviso.hidden) quitarLuego(aviso, () => { aviso.hidden = true; });
  dibujarMoods();
}

// La primera vez que se usa un mood, cuenta cómo se edita: el gesto no se ve en la pantalla
async function contarComoEditar() {
  try {
    if (!(await api("/api/moods/pista", {})).primera) return;
    resultadoMoods(matchMedia("(pointer: coarse)").matches ? "Para editar un mood, mantenelo apretado."
      : "Para editar un mood, mantenelo apretado o usá el clic derecho.");
  } catch { /* será la próxima */ }
}

async function aplicarMood(m) {
  moodAplicando = m.nombre;
  moodActivo = null;
  resultadoMoods("");
  dibujarMoods();
  // Las tarjetas de sus luces muestran enseguida los valores del mood
  const afectadas = luces.filter((l) => m.luces[l.nombre]);
  const paso = guardarPaso(`Mood ${m.nombre}`, afectadas);
  let salio = false;
  afectadas.forEach((l) => {
    l.version++;
    if (l.controles) l.pedido = { ...l.pedido, ...pedidoDeEstado(m.luces[l.nombre]) };
    l.estado = "consultando";
    l.aviso = "";
    dibujarLuz(l);
  });
  dibujarGrupos();
  ambientar(document.querySelector(`[data-mood="${moods.indexOf(m)}"] .mood-circulo`));
  try {
    const r = await api("/api/moods/aplicar", { nombre: m.nombre });
    const partes = [];
    if (r.fallas.length) partes.push("Falló: " + r.fallas.join(", "));
    if (r.faltan.length) partes.push("Falta: " + r.faltan.join(", ") + " (se aplicó con las demás)");
    if (partes.length) resultadoMoods(`${m.nombre}: ${partes.join(" · ")}`); // si salió bien, ya se ve
    else contarComoEditar();
    if (!r.fallas.length) moodActivo = m.nombre;
    salio = r.fallas.length < afectadas.length;
  } catch (e) {
    resultadoMoods(`${m.nombre}: ${e.message}`);
  }
  terminarPaso(paso, salio);
  moodAplicando = null;
  dibujarMoods();
  afectadas.forEach(leerLuz); // cómo quedó cada luz (si una falló, vuelve a su valor real)
}

// ---------- ambiente: el fondo toma los colores de las luces ----------
// Misma regla que el círculo de un mood: los colores de las luces en ronda, con las apagadas en
// gris. Con todo apagado queda el fondo normal. Al tocar un mood sale como una burbuja de humo
// de su círculo; con cualquier otro cambio, se funde.

const ambiente = document.getElementById("ambiente");
let coloresAmbiente = []; // los que se están viendo
let esperaAmbiente = null;

// Varias luces cambian casi juntas: se espera un momento para no cambiar el fondo por cada una
function pedirAmbiente() {
  clearTimeout(esperaAmbiente);
  esperaAmbiente = setTimeout(ambientar, 250);
}

function coloresDeLasLuces() {
  const vistas = luces.filter((l) => l.controles && l.estado !== "no-responde").map(vista);
  if (!vistas.some((c) => c.encendida)) return [];
  const colores = vistas.map((c) => (c.encendida ? colorDeLuz(c) || ORO : [74, 74, 79]));
  return [...new Set(colores.map(String))].map((c) => c.split(",").map(Number));
}

// Al releer, una luz puede devolver casi el mismo color: eso no cuenta como cambio
function mismosColores(a, b) {
  return a.length === b.length && a.every((c, i) => c.every((x, j) => Math.abs(x - b[i][j]) <= 12));
}

// Más oscuro, para que se lean los textos: los colores muy claros bajan más que los otros
function paraFondo(rgb) {
  const [r, g, b] = rgb.map((v) => (v / 255) ** 2.2);
  const luz = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const baja = Math.min(0.75, (0.05 / Math.max(luz, 0.001)) ** (1 / 2.2));
  return rgb.map((v) => Math.round(v * baja));
}

// El humo: ruido suave que se deforma a sí mismo, pintado con los colores en ronda. Los colores
// nuevos avanzan sobre «antes», una foto de lo que se veía, así un cambio puede pisar a otro.
const HUMO = `
precision highp float;
uniform vec2 tam, centro;
uniform float t, avance, burbuja, cuantos, r0, r1;
uniform vec3 colores[8];
uniform sampler2D antes;
float azar(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float ruido(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(mix(azar(i), azar(i + vec2(1, 0)), f.x), mix(azar(i + vec2(0, 1)), azar(i + vec2(1, 1)), f.x), f.y);
}
float nube(vec2 p) {
  float s = 0.0, a = 0.5;
  for (int i = 0; i < 4; i++) { s += a * ruido(p); p = mat2(1.6, 1.2, -1.2, 1.6) * p + 7.3; a *= 0.5; }
  return s / 0.9375;
}
void main() {
  vec2 uv = gl_FragCoord.xy / tam;
  vec2 p = (gl_FragCoord.xy - 0.5 * tam) / min(tam.x, tam.y);
  vec2 q = vec2(nube(p * 1.3 + vec2(0.0, t)), nube(p * 1.3 + vec2(5.2, 1.3 - t)));
  vec2 r = vec2(nube(p * 1.3 + 2.6 * q + vec2(1.7 + 0.8 * t, 9.2)), nube(p * 1.3 + 2.6 * q + vec2(8.3, 2.8 - 0.7 * t)));
  float humo = nube(p * 1.2 + 2.8 * r);
  // Los colores en ronda desde los 210 grados, como el círculo, pero arrastrados por el humo
  vec2 d = p + (q - 0.5) * 0.9 + (r - 0.5) * 0.9;
  float u = fract((atan(d.x, d.y) - 3.665191) / 6.283185);
  vec3 color = vec3(0), todos = vec3(0);
  float peso = 0.0;
  for (int i = 0; i < 8; i++) {
    if (float(i) >= cuantos) break;
    float lejos = abs(u - float(i) / cuantos);
    float w = smoothstep(0.0, 1.0, max(0.0, 1.0 - min(lejos, 1.0 - lejos) * cuantos));
    color += colores[i] * w; peso += w; todos += colores[i] / cuantos;
  }
  color = mix(todos, color / max(peso, 0.001), smoothstep(0.0, 0.3, length(d)));
  color *= mix(0.45, 1.25, smoothstep(0.25, 0.7, humo));
  color += color * 0.35 * smoothstep(0.55, 0.8, r.x);
  color += (azar(gl_FragCoord.xy) - 0.5) / 255.0;
  vec4 nuevo = cuantos > 0.0 ? vec4(clamp(color, 0.0, 1.0), 1.0) : vec4(0);
  // La burbuja crece con el borde ondulado, como tinta en el agua
  float lejos = distance(gl_FragCoord.xy, centro) / min(tam.x, tam.y);
  float radio = mix(r0, r1, avance);
  float borde = min(0.16, radio * 0.35);
  float onda = (humo - 0.5) * min(0.75, radio * 1.1) + (q.x - 0.5) * min(0.5, radio * 0.7);
  float llego = burbuja > 0.5 ? smoothstep(-borde, borde, radio - lejos + onda) : avance;
  gl_FragColor = mix(texture2D(antes, uv), nuevo, avance >= 1.0 ? 1.0 : llego);
}`;

let gl = null;
let lugarHumo = null; // las variables del programa
let cambioHumo = null; // {desde, dura, burbuja}: el cambio de colores en camino
let cuadroHumo = 0;
let ultimoHumo = 0;

function prepararHumo() {
  gl = ambiente.getContext("webgl", { premultipliedAlpha: true, antialias: false, powerPreference: "low-power" });
  if (!gl) return;
  const programa = gl.createProgram();
  for (const [tipo, texto] of [[gl.VERTEX_SHADER, "attribute vec2 a; void main() { gl_Position = vec4(a, 0, 1); }"], [gl.FRAGMENT_SHADER, HUMO]]) {
    const parte = gl.createShader(tipo);
    gl.shaderSource(parte, texto);
    gl.compileShader(parte);
    gl.attachShader(programa, parte);
  }
  gl.bindAttribLocation(programa, 0, "a");
  gl.linkProgram(programa);
  if (!gl.getProgramParameter(programa, gl.LINK_STATUS)) {
    console.warn("El humo no se pudo preparar:", gl.getProgramInfoLog(programa));
    gl = null;
    return;
  }
  gl.useProgram(programa);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  for (const [q, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
                        [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, q, v);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
  lugarHumo = Object.fromEntries(["tam", "centro", "t", "avance", "burbuja", "cuantos", "r0", "r1", "colores"]
    .map((n) => [n, gl.getUniformLocation(programa, n)]));
  medirHumo();
}

function medirHumo() {
  if (!gl) return;
  const escala = 300 / Math.max(innerWidth, innerHeight, 1);
  ambiente.width = Math.max(1, Math.round(innerWidth * escala));
  ambiente.height = Math.max(1, Math.round(innerHeight * escala));
  gl.viewport(0, 0, ambiente.width, ambiente.height);
  gl.uniform2f(lugarHumo.tam, ambiente.width, ambiente.height);
}

function pintarHumo(ahora) {
  const c = cambioHumo;
  const k = c ? Math.min(1, (ahora - c.desde) / c.dura) : 1;
  // La burbuja arranca con los colores vivos del mood y después baja a los del fondo
  const vivo = c && c.burbuja ? 0.8 * (1 - Math.min(1, Math.max(0, (ahora - c.desde) / c.dura - 0.4) / 0.9)) : 0;
  const lista = coloresAmbiente.slice(0, 8);
  const todos = new Float32Array(24);
  lista.forEach((color, i) => mezclar(paraFondo(color), color, vivo).forEach((v, j) => { todos[i * 3 + j] = v / 255; }));
  gl.uniform3fv(lugarHumo.colores, todos);
  gl.uniform1f(lugarHumo.cuantos, lista.length);
  gl.uniform1f(lugarHumo.t, (ahora / 1000 % 36000) * 0.035);
  gl.uniform1f(lugarHumo.avance, k < 0.5 ? 2 * k * k : 1 - 2 * (1 - k) ** 2);
  gl.uniform1f(lugarHumo.burbuja, c && c.burbuja ? 1 : 0);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  ultimoHumo = ahora;
  if (c && ahora - c.desde >= c.dura * (c.burbuja ? 1.3 : 1)) cambioHumo = null;
}

// En un cambio va fluido; después, 20 cuadros por segundo alcanzan para algo tan lento.
// Con la app tapada o minimizada el navegador lo frena solo.
function moverHumo(ahora) {
  cuadroHumo = 0;
  if (!gl) return;
  if (cambioHumo || ahora - ultimoHumo > 48) pintarHumo(ahora);
  if (cambioHumo || (coloresAmbiente.length && !quieto.matches)) cuadroHumo = requestAnimationFrame(moverHumo);
}

function seguirHumo() {
  if (!cuadroHumo) cuadroHumo = requestAnimationFrame(moverHumo);
}

function ambientar(circulo) {
  clearTimeout(esperaAmbiente);
  const colores = coloresDeLasLuces();
  if (!circulo && mismosColores(colores, coloresAmbiente)) return;
  document.body.classList.toggle("con-ambiente", colores.length > 0);
  if (!gl) { // sin placa de video: los colores quietos
    coloresAmbiente = colores;
    const p = colores.map((c) => `rgb(${paraFondo(c)})`);
    ambiente.style.background = p.length ? `conic-gradient(from 210deg, ${[...p, p[0]].join(", ")})` : "";
    return;
  }
  const ahora = performance.now();
  pintarHumo(ahora);
  gl.copyTexImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 0, 0, ambiente.width, ambiente.height, 0);
  coloresAmbiente = colores;
  const burbuja = Boolean(circulo && colores.length);
  cambioHumo = { desde: ahora, dura: quieto.matches ? 1 : burbuja ? 2400 : 1300, burbuja };
  if (burbuja) {
    const r = circulo.getBoundingClientRect();
    const menor = Math.min(innerWidth, innerHeight);
    const x = r.left + r.width / 2;
    const y = r.top + r.height / 2;
    gl.uniform2f(lugarHumo.centro, (x / innerWidth) * ambiente.width, (1 - y / innerHeight) * ambiente.height);
    gl.uniform1f(lugarHumo.r0, r.width / 2 / menor);
    gl.uniform1f(lugarHumo.r1, Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)) / menor + 0.5);
  }
  seguirHumo();
}

prepararHumo();
addEventListener("resize", () => {
  medirHumo();
  if (gl && coloresAmbiente.length) pintarHumo(performance.now()); // cambiar el tamaño borra el lienzo
});
// El celular puede sacarle la placa de video a una app que quedó atrás
ambiente.addEventListener("webglcontextlost", (e) => { e.preventDefault(); gl = null; });
ambiente.addEventListener("webglcontextrestored", () => { prepararHumo(); seguirHumo(); });
quieto.addEventListener("change", seguirHumo);

// Guardar mood: primero se leen las luces, después se elige cuáles entran

const dialogoMood = document.getElementById("dialogo-mood");
let lecturasMood = [];

async function empezarGuardarMood() {
  leyendoParaMood = true;
  resultadoMoods("");
  dibujarMoods();
  try {
    lecturasMood = await api("/api/moods/lectura");
    abrirDialogoMood();
  } catch (e) {
    resultadoMoods("No se pudieron leer las luces: " + e.message);
  }
  leyendoParaMood = false;
  dibujarMoods();
}

function abrirDialogoMood() {
  document.getElementById("mood-nombre").value = "";
  document.getElementById("mood-error").textContent = "";
  document.getElementById("mood-casillas").innerHTML = lecturasMood
    .map((l, i) => {
      const puede = !!l.estado;
      const punto = puede ? `background: rgb(${colorDeEstado(l.estado)})` : "background: transparent";
      return `
        <label class="casilla ${puede ? "" : "deshabilitada"}">
          <input type="checkbox" data-lectura="${i}" ${puede ? "checked" : "disabled"}>
          <span class="punto" style="${punto}"></span>
          <span>${esc(l.nombre)}<small>${esc(l.texto)}</small></span>
        </label>`;
    })
    .join("");
  dialogoMood.showModal();
  document.getElementById("mood-nombre").focus();
}

document.getElementById("form-mood").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const elegidas = {};
  document.querySelectorAll("#mood-casillas input:checked").forEach((c) => {
    const l = lecturasMood[Number(c.dataset.lectura)];
    elegidas[l.nombre] = l.estado;
  });
  try {
    const r = await api("/api/moods/crear", { nombre: document.getElementById("mood-nombre").value, luces: elegidas });
    moods = r.moods;
    dialogoMood.close();
    dibujarMoods();
  } catch (e) {
    document.getElementById("mood-error").textContent = e.message;
  }
});
document.getElementById("mood-cancelar").addEventListener("click", () => dialogoMood.close());

// Renombrar y borrar

const dialogoMoodEditar = document.getElementById("dialogo-mood-editar");
let moodEditado = null;

function abrirEditarMood(m) {
  moodEditado = m;
  document.getElementById("mood-editar-nombre").value = m.nombre;
  document.getElementById("mood-editar-error").textContent = "";
  const partes = Object.entries(m.luces).map(([n, e]) => `${n} (${resumenEstado(e)})`);
  document.getElementById("mood-editar-luces").textContent =
    "Luces: " + partes.join(", ") + (m.faltan.length ? `. Ya no existe: ${m.faltan.join(", ")}.` : ".");
  dialogoMoodEditar.showModal();
  document.getElementById("mood-editar-nombre").focus();
}

document.getElementById("form-mood-editar").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const nombre = document.getElementById("mood-editar-nombre").value;
  if (nombre.trim() === moodEditado.nombre) {
    dialogoMoodEditar.close();
    return;
  }
  try {
    const r = await api("/api/moods/renombrar", { actual: moodEditado.nombre, nombre });
    if (moodActivo === moodEditado.nombre) moodActivo = nombre.trim();
    moods = r.moods;
    dialogoMoodEditar.close();
    dibujarMoods();
  } catch (e) {
    document.getElementById("mood-editar-error").textContent = e.message;
  }
});
document.getElementById("mood-editar-cancelar").addEventListener("click", () => dialogoMoodEditar.close());
document.getElementById("mood-borrar").addEventListener("click", async () => {
  if (!moodEditado || !confirm(`¿Borrar el mood "${moodEditado.nombre}"?`)) return;
  try {
    const r = await api("/api/moods/borrar", { nombre: moodEditado.nombre });
    if (moodActivo === moodEditado.nombre) moodActivo = null;
    moods = r.moods;
    dialogoMoodEditar.close();
    dibujarMoods();
  } catch (e) {
    document.getElementById("mood-editar-error").textContent = e.message;
  }
});

// ---------- diálogo de grupo ----------

const dialogo = document.getElementById("dialogo-grupo");
let grupoEditado = null;

function abrirDialogo(g) {
  grupoEditado = g;
  document.getElementById("dialogo-titulo").textContent = g ? "Editar grupo" : "Nuevo grupo";
  document.getElementById("grupo-nombre").value = g ? g.nombre : "";
  document.getElementById("grupo-error").textContent = "";
  document.getElementById("grupo-borrar").hidden = !g;
  document.getElementById("grupo-casillas").innerHTML = luces
    .map((l) => `
      <label class="casilla">
        <input type="checkbox" value="${esc(l.nombre)}" ${g && g.luces.includes(l.nombre) ? "checked" : ""}>
        ${esc(l.nombre)}
      </label>`)
    .join("");
  dialogo.showModal();
  document.getElementById("grupo-nombre").focus();
}

async function guardarGrupo(evento) {
  evento.preventDefault();
  const nombre = document.getElementById("grupo-nombre").value;
  const elegidas = [...document.querySelectorAll("#grupo-casillas input:checked")].map((c) => c.value);
  const datos = grupoEditado ? { actual: grupoEditado.nombre, nombre, luces: elegidas } : { nombre, luces: elegidas };
  try {
    const r = await api(grupoEditado ? "/api/grupos/editar" : "/api/grupos/crear", datos);
    grupos = r.grupos;
    dialogo.close();
    dibujarGrupos();
  } catch (e) {
    document.getElementById("grupo-error").textContent = e.message;
  }
}

async function borrarGrupo() {
  if (!grupoEditado || !confirm(`¿Borrar el grupo "${grupoEditado.nombre}"?`)) return;
  try {
    const r = await api("/api/grupos/borrar", { nombre: grupoEditado.nombre });
    grupos = r.grupos;
    dialogo.close();
    dibujarGrupos();
  } catch (e) {
    document.getElementById("grupo-error").textContent = e.message;
  }
}

document.getElementById("form-grupo").addEventListener("submit", guardarGrupo);
document.getElementById("grupo-cancelar").addEventListener("click", () => dialogo.close());
document.getElementById("grupo-borrar").addEventListener("click", borrarGrupo);
document.getElementById("nuevo-grupo").addEventListener("click", () => abrirDialogo(null));

// ---------- deshacer ----------
// Antes de cada orden se guarda cómo se veían las luces que toca (lo ya leído,
// o lo pedido si había otra orden en camino: así cada Deshacer vuelve un paso).
// Hasta 10 pasos, solo en memoria. Deshacer manda ese estado a cada luz por
// /api/deshacer, que lo aplica como un mood (si una luz falla, las demás siguen).

const MAX_PASOS = 10;
const pasos = []; // {texto, luces: {nombre: {estado} | {soloPrendida: true}}, sinDatos: [nombres], terminado}
let deshaciendo = false;

// Lo que se ve de una luz, en el formato común de los moods (misma regla que
// estado_desde_controles en moods.py). Sin datos completos, solo prendida/apagada.
function estadoParaDeshacer(luz) {
  const c = vista(luz);
  if (!c || luz.estado === "no-responde" || luz.estado === "error") return null; // no sabemos cómo estaba
  if (!c.encendida) return { estado: { encendida: false } };
  if (c.modo === "colour" && c.color && c.brillo) {
    return { estado: { encendida: true, modo: "color", color: [...c.color], brillo: c.brillo } };
  }
  if (c.modo === "white" && luz.blanco && c.brillo && c.temperatura != null) {
    return { estado: { encendida: true, modo: "blanco", temperatura: c.temperatura, brillo: c.brillo } };
  }
  return { soloPrendida: true }; // por ejemplo, la Cama en un efecto
}

function textoOrdenLuz(luz, accion, datos) {
  const n = luz.nombre;
  switch (accion) {
    case "encender": return `${n} prendida`;
    case "apagar": return `${n} apagada`;
    case "brillo": return `Brillo de ${n} al ${datos.valor}%`;
    case "color": return `Color de ${n}`;
    case "modo": return `${n} en ${datos.valor === "white" ? "blanco" : "color"}`;
    case "temperatura": return `Temperatura de ${n}`;
    default: return n;
  }
}

function textoOrdenGrupo(g, accion, datos) {
  const n = g.nombre;
  if (accion === "encender") return `${n} prendida`;
  if (accion === "apagar") return `${n} apagada`;
  if (accion === "brillo") return `Brillo de ${n} al ${datos.valor}%`;
  return `Color de ${n}`;
}

function guardarPaso(texto, afectadas) {
  const guardadas = {};
  const sinDatos = [];
  for (const l of afectadas) {
    const e = estadoParaDeshacer(l);
    if (e) guardadas[l.nombre] = e;
    else sinDatos.push(l.nombre);
  }
  if (!Object.keys(guardadas).length) return null; // de ninguna sabíamos cómo estaba
  let fin;
  const paso = { texto, luces: guardadas, sinDatos, terminado: new Promise((r) => { fin = r; }) };
  paso.fin = fin;
  pasos.push(paso);
  if (pasos.length > MAX_PASOS) pasos.shift();
  dibujarDeshacer();
  return paso;
}

// Cuando la orden terminó: si no llegó a ninguna luz, el paso no sirve
function terminarPaso(paso, salio) {
  if (!paso) return;
  paso.fin();
  if (!salio) {
    const i = pasos.indexOf(paso);
    if (i >= 0) pasos.splice(i, 1);
  }
  dibujarDeshacer();
}

function dibujarDeshacer() {
  const boton = document.getElementById("boton-deshacer");
  const ultimo = pasos[pasos.length - 1];
  boton.disabled = deshaciendo || !ultimo;
  boton.title = ultimo ? `Deshacer: ${ultimo.texto} (Ctrl+Z)` : "Nada para deshacer";
  boton.setAttribute("aria-label", ultimo ? `Deshacer: ${ultimo.texto}` : "Deshacer");
}

async function deshacer() {
  if (deshaciendo || !pasos.length) return;
  const paso = pasos[pasos.length - 1];
  deshaciendo = true;
  dibujarDeshacer();
  // Si la acción todavía está en camino, esperamos: la orden de deshacer tiene que llegar después
  await paso.terminado;
  const i = pasos.indexOf(paso);
  if (i < 0) {
    // la acción falló en todas sus luces: no quedó nada que deshacer
    deshaciendo = false;
    dibujarDeshacer();
    return;
  }
  pasos.splice(i, 1);
  soltarMoodActivo();

  const completos = {};
  const soloPrendida = [];
  const tocadas = [];
  for (const [nombre, guardado] of Object.entries(paso.luces)) {
    const luz = luces.find((l) => l.nombre === nombre);
    if (!luz) continue;
    tocadas.push(luz);
    if (guardado.estado) completos[nombre] = guardado.estado;
    else soloPrendida.push(luz);
    // La tarjeta muestra enseguida cómo va a quedar (como al aplicar un mood)
    luz.version++;
    if (luz.controles) luz.pedido = guardado.estado ? pedidoDeEstado(guardado.estado) : { encendida: true };
    luz.estado = "consultando";
    luz.aviso = "";
    dibujarLuz(luz);
  }
  dibujarGrupos();

  // Cada luz por separado: si una falla, las demás siguen. Cómo quedó cada una
  // lo muestra su tarjeta con la lectura de después ("No responde", etc.)
  const pedidos = [];
  if (Object.keys(completos).length) pedidos.push(api("/api/deshacer", { luces: completos }).catch(() => {}));
  for (const luz of soloPrendida) pedidos.push(api(`/api/luces/${luz.id}/encender`, {}).catch(() => {}));
  await Promise.all(pedidos);

  deshaciendo = false;
  dibujarDeshacer();
  tocadas.forEach(leerLuz); // cómo quedó cada una de verdad
}

document.getElementById("boton-deshacer").addEventListener("click", deshacer);
document.addEventListener("keydown", (e) => {
  if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "z") return;
  // Escribiendo un nombre o con un diálogo abierto, queda el Ctrl+Z normal
  if (document.querySelector("dialog[open]")) return;
  const t = e.target;
  if (t.isContentEditable || t.tagName === "TEXTAREA" || (t.tagName === "INPUT" && t.type !== "range")) return;
  e.preventDefault();
  deshacer();
});

// ---------- eventos de las tarjetas ----------

function deTarjeta(el) {
  const tarjetaLuz = el.closest("[data-luz]");
  if (tarjetaLuz) return { luz: luces.find((l) => l.id === Number(tarjetaLuz.dataset.luz)), tarjeta: tarjetaLuz };
  const tarjetaGrupo = el.closest("[data-grupo]");
  if (tarjetaGrupo) return { grupo: grupos[Number(tarjetaGrupo.dataset.grupo)], tarjeta: tarjetaGrupo };
  const tarjetaMood = el.closest("[data-mood]");
  if (tarjetaMood) return { mood: moods[Number(tarjetaMood.dataset.mood)], tarjeta: tarjetaMood };
  return {};
}

// Mantener apretado (medio segundo, sin moverse) o clic derecho: edita el mood o el horario.
// El botón "…" queda solo para el teclado y el lector de pantalla.
const APRETADO_MS = 500;
let apretado = null;
let soltarSinAplicar = false;

// Qué abre mantener apretado ahí: un mood, las comidas del comedero, o la fila de un horario, plan o programación (o null)
function edicionDe(el) {
  const chip = el.closest("[data-mood]");
  if (chip) {
    const mood = moods[Number(chip.dataset.mood)];
    return () => { if (moods.includes(mood)) abrirEditarMood(mood); };
  }
  if (el.closest("#comedero-caja") && !el.closest(".flecha, .desplegable")) return abrirComidas;
  const fila = el.closest(FILAS_EDITABLES);
  if (!fila || el.closest("[data-accion], .interruptor-fila, .opciones-pausa")) return null;
  return () => { if (fila.isConnected) abrirFila(fila); };
}
const FILAS_EDITABLES = "tr[data-horario-magic], tr[data-horario-nube], tr[data-plan], tr[data-prog], tr[data-trabajo]";

function abrirFila(fila) {
  if (fila.matches("tr[data-prog], tr[data-trabajo]")) {
    abrirFilaProg(fila);
    return;
  }
  const l = luzDeElemento(fila);
  if (!l) return;
  if (fila.matches("[data-horario-magic]")) abrirHorarioMagic(l, Number(fila.dataset.lugar));
  else if (fila.matches("[data-horario-nube]")) abrirHorarioNube(l, Number(fila.dataset.n));
  else abrirPlan(l, fila.dataset.dato, Number(fila.dataset.n));
}

function soltarApretado() {
  if (apretado) clearTimeout(apretado.reloj);
  apretado = null;
}

document.addEventListener("pointerdown", (e) => {
  soltarApretado();
  soltarSinAplicar = false;
  if (e.button !== 0 || orden) return;
  const editar = edicionDe(e.target), movible = movibleDe(e.target);
  if (!editar && !movible) return;
  const cumplir = () => {
    if (gesto && gesto.activo) return; // está cambiando el brillo
    soltarSinAplicar = true; // al levantar el dedo no se aplica
    if (document.querySelector("dialog[open]")) return;
    if (movible) levantar(movible, e, editar);
    else editar();
  };
  apretado = { x: e.clientX, y: e.clientY, cumplir, reloj: setTimeout(() => { apretado = null; cumplir(); }, APRETADO_MS) };
});
document.addEventListener("pointermove", (e) => {
  if (apretado && Math.hypot(e.clientX - apretado.x, e.clientY - apretado.y) > 10) soltarApretado();
});
for (const fin of ["pointerup", "pointercancel"]) document.addEventListener(fin, soltarApretado);
document.addEventListener("click", (e) => {
  if (!soltarSinAplicar || !e.detail) return; // detail 0: teclado
  soltarSinAplicar = false;
  e.preventDefault();
  e.stopPropagation();
}, true);

document.addEventListener("contextmenu", (e) => {
  const editar = edicionDe(e.target);
  if (e.pointerType === "touch" && (orden || movibleDe(e.target))) {
    // El celular avisa así que se mantuvo apretado: puede llegar antes o después que nuestro reloj
    e.preventDefault();
    const antes = apretado;
    soltarApretado();
    if (antes) antes.cumplir();
    return;
  }
  if (!editar) return;
  e.preventDefault();
  soltarApretado();
  if (document.querySelector("dialog[open]")) return;
  if (e.pointerType === "touch") soltarSinAplicar = true;
  editar();
});

// ---------- ordenar las luces y los moods ----------
// Al mantener apretado, la tarjeta o el círculo se levanta y sigue al dedo; los demás le hacen
// lugar. Si se suelta sin moverlo, abre lo de siempre (editar el mood, las comidas).

const COMEDERO = "*comedero"; // como en orden.py
let orden = null; // {el, caja, mood, id, x0, y0, dx, dy, x, y, movido, antes, editar}
let ordenLuces = []; // nombres, como se guardó

function movibleDe(el) {
  if (el.closest("input, .flecha, .desplegable, .segmento")) return null;
  return el.closest("#luces > .luz, #moods > [data-mood]");
}

// Dónde está el elemento sin contar su movimiento
function lugarDe(el) {
  const p = (el.offsetParent || document.body).getBoundingClientRect();
  return { x: p.left + el.offsetLeft, y: p.top + el.offsetTop, w: el.offsetWidth, h: el.offsetHeight };
}

const movibles = (o) => [...o.caja.children].filter((h) => !h.hidden && !h.matches(".nuevo"));

function levantar(el, e, editar) {
  const l = lugarDe(el);
  gesto = null;
  orden = { el, caja: el.parentElement, mood: el.dataset.mood !== undefined, id: e.pointerId, x0: e.clientX, y0: e.clientY,
            x: e.clientX, y: e.clientY, dx: e.clientX - l.x, dy: e.clientY - l.y, movido: false, editar };
  orden.antes = movibles(orden);
  if (!orden.mood) arrastrando = el; // mientras tanto no se redibuja
  ocultarEtiquetaMood();
  el.classList.add("levantada");
  try { el.setPointerCapture(e.pointerId); } catch { /* ya soltaste */ }
  if (navigator.vibrate) navigator.vibrate(12);
  requestAnimationFrame(seguirDedo);
}

// Los que cambian de lugar van con un resorte desde donde se los ve (aunque estén a mitad de camino)
const dondeSeVen = (els) => els.map((h) => h.getBoundingClientRect());

function deslizar(els, antes) {
  if (quieto.matches) return;
  els.forEach((h, i) => {
    const l = lugarDe(h), x = antes[i].x - l.x, y = antes[i].y - l.y;
    if (Math.abs(x) > 0.5 || Math.abs(y) > 0.5) {
      h.animate([{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }], { duration: 520, easing: RESORTE });
    }
  });
}

function acomodar(o, mover) {
  const otros = movibles(o).filter((h) => h !== o.el), antes = dondeSeVen(otros);
  mover();
  deslizar(otros, antes);
}

function seguirDedo() {
  const o = orden;
  if (!o) return;
  if (o.movido) {
    const borde = 70; // cerca del borde, la página acompaña
    if (o.y < 56 + borde) scrollBy(0, -9);
    else if (o.y > innerHeight - borde) scrollBy(0, 9);
    const { w, h } = lugarDe(o.el), cx = o.x - o.dx + w / 2, cy = o.y - o.dy + h / 2;
    const todos = movibles(o);
    const otro = todos.find((t) => {
      if (t === o.el) return false;
      const l = lugarDe(t);
      return cx > l.x && cx < l.x + l.w && cy > l.y && cy < l.y + l.h;
    });
    if (otro) acomodar(o, () => otro[todos.indexOf(o.el) < todos.indexOf(otro) ? "after" : "before"](o.el));
    const l = lugarDe(o.el);
    o.el.style.transform = `translate(${o.x - o.dx - l.x}px, ${o.y - o.dy - l.y}px) scale(1.05)`;
  }
  requestAnimationFrame(seguirDedo);
}

function soltarOrden(e, vale) {
  if (!orden || e.pointerId !== orden.id) return;
  const o = orden, desde = o.el.style.transform, veian = new Map(o.antes.map((h) => [h, h.getBoundingClientRect()]));
  orden = null;
  if (!vale) o.antes.forEach((h) => o.caja.insertBefore(h, o.caja.querySelector(":scope > .nuevo")));
  o.el.classList.remove("levantada");
  o.el.style.transform = "";
  if (arrastrando === o.el) arrastrando = null;
  const ahora = movibles(o), lugar = ahora.indexOf(o.el), llega = lugarDe(o.el);
  if (vale && ahora.some((h, i) => h !== o.antes[i])) {
    if (o.mood) {
      moods = ahora.map((h) => moods[Number(h.dataset.mood)]);
      dibujarMoods();
      guardarOrden("/api/moods/ordenar", { nombres: moods.map((m) => m.nombre) });
    } else {
      ordenLuces = ahora.map(nombreTarjeta);
      ordenarLuces();
      guardarOrden("/api/orden", { luces: ordenLuces });
    }
  }
  redibujarPendientes();
  if (o.movido && !quieto.matches) {
    // Al dibujar de nuevo los moods, cada lugar es otro círculo: se anima el que quedó ahí
    const quedaron = movibles(o), otros = quedaron.filter((h, i) => i !== lugar && veian.has(ahora[i]));
    deslizar(otros, otros.map((h) => veian.get(ahora[quedaron.indexOf(h)])));
    const el = quedaron[lugar], r = veian.get(o.el);
    if (el && r) {
      const x = r.x + r.width / 2 - llega.x - llega.w / 2, y = r.y + r.height / 2 - llega.y - llega.h / 2;
      el.animate([{ transform: `translate(${x}px, ${y}px) scale(1.05)`, zIndex: 20 }, { transform: "none", zIndex: 20 }], { duration: 520, easing: RESORTE });
    }
  }
  if (vale && !o.movido && o.editar) o.editar();
}

const nombreTarjeta = (el) => el.id === "comedero-caja" ? COMEDERO : luces.find((l) => l.id === Number(el.dataset.luz)).nombre;

async function guardarOrden(ruta, datos) {
  try {
    await api(ruta, datos);
  } catch {
    resultadoMoods("No se pudo guardar el orden");
  }
}

// Pone las tarjetas como se guardó. Las que no figuran quedan al final, y el comedero último
function ordenarLuces(deslizando = false) {
  const lugar = (n) => { const i = ordenLuces.indexOf(n); return i < 0 ? ordenLuces.length + (n === COMEDERO) : i; };
  luces.sort((a, b) => lugar(a.nombre) - lugar(b.nombre) || a.id - b.id);
  const caja = document.getElementById("luces"), tarjetas = [...caja.querySelectorAll(":scope > .luz")];
  const bien = [...tarjetas].sort((a, b) => lugar(nombreTarjeta(a)) - lugar(nombreTarjeta(b)) || Number(a.dataset.luz) - Number(b.dataset.luz));
  if (!bien.some((t, i) => t !== tarjetas[i])) return;
  const seVen = bien.filter((t) => !t.hidden), antes = dondeSeVen(seVen);
  caja.append(...bien);
  if (deslizando) deslizar(seVen, antes);
}

document.addEventListener("pointermove", (e) => {
  if (!orden || e.pointerId !== orden.id) return;
  orden.x = e.clientX;
  orden.y = e.clientY;
  if (Math.hypot(orden.x - orden.x0, orden.y - orden.y0) > 8) orden.movido = true;
});
// Con algo levantado, el dedo no desplaza la página
document.addEventListener("touchmove", (e) => { if (orden && e.cancelable) e.preventDefault(); }, { passive: false });
document.addEventListener("pointerup", (e) => soltarOrden(e, true));
document.addEventListener("pointercancel", (e) => soltarOrden(e, false));

document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-accion]");
  if (!el || el.disabled) return;
  const { luz, grupo, mood, tarjeta } = deTarjeta(el);
  switch (el.dataset.accion) {
    case "mood-aplicar":
      aplicarMood(mood);
      break;
    case "mood-editar":
      abrirEditarMood(mood);
      break;
    case "mood-nuevo":
      empezarGuardarMood();
      break;
    case "interruptor":
      ordenLuz(luz, vista(luz) && vista(luz).encendida ? "apagar" : "encender");
      break;
    case "modo":
      if (el.getAttribute("aria-pressed") !== "true") ordenLuz(luz, "modo", { valor: el.dataset.valor });
      break;
    case "grupo-interruptor":
      ordenGrupo(grupo, tarjeta.dataset.prendido === "true" ? "apagar" : "encender");
      break;
    case "desplegar":
      // Solo abre o cierra la sección: no manda nada a las luces
      if (abiertas.has(el.dataset.clave)) abiertas.delete(el.dataset.clave);
      else abiertas.add(el.dataset.clave);
      if (luz) dibujarLuz(luz);
      else dibujarGrupos();
      break;
    case "grupo-editar":
      abrirDialogo(grupo);
      break;
  }
});

// Los deslizantes mandan la orden al soltar, no en cada paso
document.addEventListener("change", (e) => {
  const el = e.target;
  const { luz, grupo } = deTarjeta(el);
  switch (el.dataset.accion) {
    case "temperatura":
      ordenLuz(luz, "temperatura", { valor: Number(el.value) });
      break;
    case "color": {
      const elegido = colorDeBarras(el.closest("[data-luz]"), "color");
      luz.elegido = elegido;
      ordenLuz(luz, "color", { color: aHex(elegido.color) });
      break;
    }
    case "grupo-color": {
      const elegido = colorDeBarras(el.closest("[data-grupo]"), "grupo-color");
      elegidoGrupo[grupo.nombre] = elegido;
      lucesDeGrupo(grupo).forEach((l) => { if (l.tieneColor) l.elegido = elegido; });
      ordenGrupo(grupo, "color", { color: aHex(elegido.color) });
      break;
    }
  }
});

// Mientras movés una barra de color, se actualiza el degradé sin mandar nada
document.addEventListener("input", (e) => {
  const el = e.target;
  if (el.dataset.barra) {
    el.classList.remove("sin-dato"); // ya la tocaste: muestra dónde está
    if (el.dataset.barra === "tono") {
      // El degradé de la saturación va de blanco al tono que estás eligiendo
      const sat = el.closest(".tarjeta").querySelector(`[data-accion="${el.dataset.accion}"][data-barra="sat"]`);
      sat.style.setProperty("--tono-puro", `rgb(${deTonoSat(Number(el.value), 100)})`);
    }
  }
});

document.addEventListener("pointerdown", (e) => {
  if (e.target.matches('input[type="range"]')) arrastrando = e.target;
});
document.addEventListener("pointerup", () => {
  if (!arrastrando || arrastrando.classList.contains("nivel")) return;
  // Esperamos al "change" del deslizante antes de redibujar lo que quedó pendiente
  setTimeout(() => {
    arrastrando = null;
    redibujarPendientes();
  }, 0);
});

function redibujarPendientes() {
  for (const p of pendientes) {
    if (p === "grupos") dibujarGrupos();
    else if (p === "moods") dibujarMoods();
    else dibujarLuz(luces.find((l) => "luz:" + l.id === p));
  }
  pendientes.clear();
}

// ---------- brillo arrastrando la tarjeta ----------
// El gesto empieza con el botón izquierdo sobre la tarjeta, pero no sobre un
// botón, una barra ni la sección desplegable. Recién cuenta como arrastre
// cuando te moviste más de UMBRAL px en horizontal (y más que en vertical):
// un clic quieto no cambia nada y un movimiento vertical se descarta (en el
// celular, con touch-action: pan-y, el dedo en vertical sigue haciendo scroll).
// Es relativo: arranca del brillo actual y el ancho de la tarjeta es 100%.
// Al soltar se manda la misma orden de brillo que mandaba la barra.

const UMBRAL = 6;
const NO_ARRASTRA = "button, input, select, textarea, a, label, .desplegable, .segmento, dialog";
let gesto = null;
let ignorarClic = false;

function nivelDe(tarjeta) {
  return tarjeta && tarjeta.querySelector(":scope > .nivel");
}

function mostrarNivel(nivel, v) {
  nivel.style.setProperty("--nivel", v + "%");
  nivel.parentElement.style.setProperty("--intensidad", v / 100); // el halo sigue al brillo
  nivel.setAttribute("aria-valuenow", v);
  nivel.setAttribute("aria-valuetext", v + "%");
  nivel.removeAttribute("data-sin-dato");
  rodarNumero(nivel.querySelector(".nivel-numero"), v);
}

// El % grande, con una rueda por cifra. Se arma al empezar a ajustar; al redibujar vuelve a ser texto.
function rodarNumero(el, v) {
  if (quieto.matches) {
    el.textContent = v + "%";
    return;
  }
  let ruedas = el.querySelector(".ruedas");
  if (!ruedas) {
    const antes = parseInt(el.textContent, 10);
    const rueda = `<span class="rueda"><span>${[..."0123456789"].map((n) => `<span>${n}</span>`).join("")}</span></span>`;
    el.innerHTML = `<span class="ruedas">${rueda.repeat(3)}%</span>`;
    ruedas = el.firstElementChild;
    girarRuedas(ruedas, antes);
    ruedas.getBoundingClientRect(); // arranca en el valor que se veía
  }
  girarRuedas(ruedas, v);
}

function girarRuedas(ruedas, v) {
  [...ruedas.children].forEach((r, i) => {
    r.classList.toggle("sobra", v < [100, 10, 0][i]);
    r.firstElementChild.style.transform = `translateY(${-10 * (Math.floor(v / [100, 10, 1][i]) % 10)}%)`;
  });
}

// Pasado el tope, la tarjeta cede un poco hacia ese lado, cada vez menos
function estirar(tarjeta, exceso) {
  if (quieto.matches) return;
  const q = exceso ? 0.07 * (1 - 1 / (1 + Math.abs(exceso) / 60)) : 0;
  tarjeta.style.transformOrigin = exceso > 0 ? "left" : "right";
  tarjeta.style.scale = q ? `${(1 + q).toFixed(4)} ${(1 - q * 0.6).toFixed(4)}` : "";
}

function soltarEstirada(tarjeta) {
  const { scale, transformOrigin } = tarjeta.style;
  tarjeta.style.scale = tarjeta.style.transformOrigin = "";
  if (scale) tarjeta.animate([{ scale, transformOrigin }, { scale: "1", transformOrigin }], { duration: 520, easing: RESORTE });
}

// Termina un ajuste: redibuja lo pendiente y, si cambió el valor, manda la orden
function soltarNivel(nivel, valor, inicial) {
  nivel.parentElement.classList.remove("ajustando");
  if (arrastrando === nivel) arrastrando = null;
  const { luz, grupo } = deTarjeta(nivel);
  if (valor != null && valor !== inicial) {
    if (luz) ordenLuz(luz, "brillo", { valor });
    else if (grupo) ordenGrupo(grupo, "brillo", { valor });
  } else {
    // sin cambios (o cancelado): vuelve a mostrar el valor de siempre
    if (luz) pendientes.add("luz:" + luz.id);
    else pendientes.add("grupos");
  }
  redibujarPendientes();
}

document.addEventListener("pointerdown", (e) => {
  if (e.button !== 0 || gesto) return;
  const tarjeta = e.target.closest(".tarjeta");
  const nivel = nivelDe(tarjeta);
  if (!nivel || nivel.getAttribute("aria-disabled") === "true") return;
  if (e.target.closest(NO_ARRASTRA)) return;
  gesto = { nivel, tarjeta, id: e.pointerId, x0: e.clientX, y0: e.clientY,
            inicial: Number(nivel.getAttribute("aria-valuenow")), valor: null, activo: false };
});

document.addEventListener("pointermove", (e) => {
  if (!gesto || e.pointerId !== gesto.id) return;
  const dx = e.clientX - gesto.x0;
  const dy = e.clientY - gesto.y0;
  if (!gesto.activo) {
    if (Math.abs(dy) > UMBRAL && Math.abs(dy) >= Math.abs(dx)) { gesto = null; return; } // vertical: no es brillo
    if (Math.abs(dx) <= UMBRAL || Math.abs(dx) < Math.abs(dy)) return;
    gesto.activo = true;
    gesto.x0 = e.clientX; // desde acá, así no salta lo que costó pasar el umbral
    arrastrando = gesto.nivel; // mientras tanto no se redibuja esta tarjeta
    gesto.tarjeta.classList.add("ajustando");
    try { gesto.tarjeta.setPointerCapture(e.pointerId); } catch { /* ya soltaste */ }
    getSelection().removeAllRanges();
  }
  e.preventDefault();
  const pide = gesto.inicial + ((e.clientX - gesto.x0) / gesto.tarjeta.offsetWidth) * 100;
  const v = Math.max(1, Math.min(100, Math.round(pide)));
  estirar(gesto.tarjeta, pide > 100 ? pide - 100 : Math.min(0, pide - 1));
  if (v !== gesto.valor) {
    gesto.valor = v;
    mostrarNivel(gesto.nivel, v);
  }
});

function terminarGesto(e, mandar) {
  if (!gesto || e.pointerId !== gesto.id) return;
  const g = gesto;
  gesto = null;
  if (!g.activo) return; // fue un clic: sigue como siempre
  soltarEstirada(g.tarjeta);
  // El clic que el navegador dispara al soltar no cuenta
  ignorarClic = true;
  setTimeout(() => { ignorarClic = false; }, 0);
  soltarNivel(g.nivel, mandar ? g.valor : null, g.inicial);
}
document.addEventListener("pointerup", (e) => terminarGesto(e, true));
document.addEventListener("pointercancel", (e) => terminarGesto(e, false));
document.addEventListener("click", (e) => {
  if (!ignorarClic) return;
  ignorarClic = false;
  e.stopPropagation();
  e.preventDefault();
}, true);

// Teclado: flechas de a 5%, Inicio y Fin. La orden sale 0,5 s después de la última tecla.
const ajusteTeclado = new WeakMap(); // nivel -> {inicial, valor, temporizador}
document.addEventListener("keydown", (e) => {
  const nivel = e.target;
  if (!nivel.classList || !nivel.classList.contains("nivel") || nivel.getAttribute("aria-disabled") === "true") return;
  const actual = Number(nivel.getAttribute("aria-valuenow"));
  const pasos = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5, PageUp: 10, PageDown: -10 };
  let v;
  if (e.key in pasos) v = actual + pasos[e.key];
  else if (e.key === "Home") v = 1;
  else if (e.key === "End") v = 100;
  else return;
  e.preventDefault();
  v = Math.max(1, Math.min(100, v));
  const ajuste = ajusteTeclado.get(nivel) || { inicial: actual };
  clearTimeout(ajuste.temporizador);
  ajuste.valor = v;
  arrastrando = nivel;
  nivel.parentElement.classList.add("ajustando");
  mostrarNivel(nivel, v);
  ajuste.temporizador = setTimeout(() => {
    ajusteTeclado.delete(nivel);
    soltarNivel(nivel, ajuste.valor, ajuste.inicial);
  }, 500);
  ajusteTeclado.set(nivel, ajuste);
});

// ---------- horarios (solo lectura) ----------
// Los horarios guardados en cada luz (hoy, la Magic Home). Se leen al desplegar la
// sección y con "Leer de nuevo"; nunca al abrir la app. No hay nada para escribir.

const horariosDeLuz = {}; // id de la luz -> {estado: "leyendo" | "ok" | "error", lugares, reloj, error, version}
const LETRAS_DIAS = ["L", "M", "M", "J", "V", "S", "D"];
const NOMBRES_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"];

function estadoReloj(d) {
  return d === 0 ? "en hora" : d > 0 ? `adelantado ${d} min` : `atrasado ${-d} min`;
}

function textoReloj(r) {
  if (!r || !r.controlador) return "La luz no informó su hora";
  return `Reloj de la luz: ${r.controlador} (${r.fecha}) · ${EQUIPO[0].toUpperCase() + EQUIPO.slice(1)}: ${r.compu} · ${estadoReloj(r.diferencia_min)}`;
}

function htmlDias(h) {
  if (h.fecha) return `<span class="una-vez">Una vez: ${esc(h.fecha)}</span>`;
  if (!h.dias) return "—";
  const letras = h.dias.map((on, k) =>
    `<span class="dia${on ? " on" : ""}" title="${NOMBRES_DIAS[k]}">${LETRAS_DIAS[k]}</span>`).join("");
  return `<span class="dias" role="img" aria-label="${esc(h.texto_dias)}" title="${esc(h.texto_dias)}">${letras}</span>`;
}

// ---------- pausar y reactivar desde la fila ----------
// Apagar el interruptor muestra, en la misma fila, "Solo esta vez" y "Hasta que lo
// reactive"; tocar una lo hace. Los resguardos (releer, simular, comparar, respaldo,
// verificar) corren en el servidor, en silencio: solo se muestra algo si hay un problema.
// La tabla va ordenada por hora; los pausados quedan entre los demás, apagados.

// "jueves 10/12, 19:35" → "jue 10/12 19:35"
function fechaCorta(texto) {
  return (texto || "").replace(/^(\S{3})\S*\s+([^,]+),\s*/, "$1 $2 ");
}

// El activo de una programación: el mismo botón redondo que prende y apaga las luces,
// con el dibujo de la luz de la tarjeta. Prendido: del color de la programación (o blanco
// cálido si no tiene), con brillo; apagado: gris mate. Sigue siendo un switch.
let luzDibujando = null; // la luz de la tarjeta que se está dibujando (para el dibujo del botón)
const BLANCO_CALIDO = [255, 214, 160];

function htmlBotonActivo(encendido, { datos = "", deshabilitado = false, titulo = "", etiqueta, color = null,
                                      soloLectura = false } = {}) {
  const estilo = encendido ? estiloIcono(color || BLANCO_CALIDO) : "";
  return `<button type="button" role="switch" class="icono boton-activo${encendido ? " encendido" : ""}${soloLectura ? " solo-lectura" : ""}"
      aria-checked="${encendido}" ${datos} style="${estilo}" ${deshabilitado ? "disabled" : ""}
      ${titulo ? `title="${esc(titulo)}"` : ""} aria-label="${esc(etiqueta)}">${iconoDe(luzDibujando ? luzDibujando.nombre : "")}</button>`;
}

// "Apagar programación de las 19:45" / "Prender programación de las 06:50"
function etiquetaActivo(encendido, hora) {
  return `${encendido ? "Apagar" : "Prender"} programación${hora && hora !== "—" ? ` de las ${hora}` : ""}`;
}

function htmlInterruptor(encendido, datos, deshabilitado, motivo, hora = "", color = null) {
  return `<span class="interruptor-fila">` +
    htmlBotonActivo(encendido, { datos, deshabilitado, titulo: deshabilitado ? motivo : "", color,
                                 // deshabilitado: el estado (y por qué no se puede tocar), no la acción
                                 etiqueta: deshabilitado
                                   ? `Programación${hora && hora !== "—" ? ` de las ${hora}` : ""}: ${encendido ? "activa" : "apagada"}${motivo ? ` (${motivo})` : ""}`
                                   : etiquetaActivo(encendido, hora) }) + `</span>` +
    (deshabilitado && motivo ? `<span class="tenue motivo-interruptor">${esc(motivo)}</span>` : "");
}

// Al apagar, la misma pregunta que en las Tuya: "¿Solo esta vez?" Sí (lo saltea una vez)
// o No (hasta que lo reactive). El interruptor (ya apagado) vuelve a dejarlo como estaba.
function htmlOpcionesPausa(h) {
  const deUnaVez = Boolean(h.fecha);
  return `<span class="opciones-pausa pregunta-plan">
    ${htmlBotonActivo(false, { datos: 'data-accion="cancelar-pausa"', etiqueta: "Dejarlo activo" })}
    <span class="pregunta">¿Solo esta vez?</span>
    <span class="respuestas">
      <button type="button" class="boton chico" data-accion="pausar-modo" data-modo="una_vez" data-lugar="${h.lugar}"
              ${deUnaVez ? 'disabled title="Es de una sola vez: solo se puede apagar hasta que lo reactives"' : ""}>Sí</button>
      <button type="button" class="boton chico" data-accion="pausar-modo" data-modo="normal" data-lugar="${h.lugar}">No</button>
    </span>
  </span>`;
}

function htmlTrabajando(texto) {
  return `<span class="interruptor-fila trabajando"><span class="ruedita" aria-hidden="true"></span>${esc(texto)}</span>`;
}

// Lo que dice la fila de un horario apagado
function htmlEstadoPausa(p) {
  if (!p || p.tipo !== "una_vez") return '<span class="estado-pausa">Apagado</span>';
  if (p.auto && !p.deberia_estar_activo) {
    return `<span class="estado-pausa">Apagado solo esta vez · vuelve ${esc(fechaCorta(p.proximo))}
      <small class="reloj-luz" title="La fecha sale del reloj de la luz. La luz no deja leer qué día de la semana cree que es: si no coincide con la fecha, el día puede ser otro.">(reloj de la luz)</small></span>`;
  }
  return `<span class="estado-pausa">Apagado solo esta vez · no vuelve solo: tocá el interruptor para reactivarlo
    <small>${esc(p.motivo_auto || "")}</small></span>`;
}

// Un lugar de la Magic Home: hora, días y el interruptor, como en las Tuya. Tocar la fila
// abre la ventana del horario (editar o borrar); el lugar se ve en esa ventana.
function htmlLugar(h, d = {}) {
  // Un desactivado con datos muestra la hora que tiene guardada
  const hora = h.hora || (h.detalle && h.detalle.hora) || "—";
  let dias = "—";
  let activo;
  let extra = "";
  let clase = "fila-plan lugar-" + h.estado;
  let que = "Horario";
  if (h.estado === "no-interpretado") {
    activo = htmlInterruptor(false, "", true, `No se pudo interpretar (${h.motivo})`, h.hora);
  } else if (h.estado === "desactivado") {
    // Inactivo pero con datos guardados: flux_led lo trata como vacío
    clase += " apagado";
    activo = htmlInterruptor(false, "", true, "Lo desactivó la app original", h.hora);
  } else {
    dias = htmlDias(h);
    que = h.accion || que;
    if (h.pausa_id) {
      // "Solo esta vez" de varios días: sigue en la luz sin ese día; el interruptor lo devuelve
      clase += " apagado";
      extra = htmlEstadoPausa((d.pausados || []).find((x) => x.id === h.pausa_id) ||
                              { tipo: "una_vez", auto: true, proximo: h.saltea });
      activo = d.ocupado === "p" + h.pausa_id ? htmlTrabajando("Reactivando…")
        : htmlInterruptor(false, `data-accion="reactivar" data-id="${esc(h.pausa_id)}"`,
                          d.pausadosBloqueado || Boolean(d.ocupado), "", h.hora);
    } else if (h.no_pausable === undefined) {
      // Lectura sin datos de pausa (la que vuelve después de escribir): se ve activo; "Leer de nuevo" lo habilita
      activo = `<span class="interruptor-fila">${htmlBotonActivo(true, {
        deshabilitado: true, color: h.color, titulo: "Tocá «Leer de nuevo» para poder apagarlo",
        etiqueta: `Programación${h.hora ? ` de las ${h.hora}` : ""}: activa` })}</span>`;
    } else if (d.ocupado === "l" + h.lugar) {
      activo = htmlTrabajando("Apagando…");
    } else if (d.opciones === h.lugar) {
      activo = htmlOpcionesPausa(h);
    } else {
      const motivo = d.pausadosBloqueado ? "Apagar no está disponible: revisá el aviso de pausados" : h.no_pausable;
      activo = htmlInterruptor(true, `data-accion="pausar" data-lugar="${h.lugar}"`,
                               Boolean(motivo) || Boolean(d.ocupado), motivo || "", h.hora, h.color);
    }
  }
  return `<tr class="${clase}" data-horario-magic data-lugar="${h.lugar}" tabindex="0" title="Ver y editar el horario"
      aria-label="${esc(que)} a las ${esc(hora)}: ver y editar">
    <td class="hora">${esc(hora)}</td><td>${dias}</td><td>${activo}${extra}</td></tr>`;
}

// Un apagado que no está en la luz (guardado en la app): se reactiva con su interruptor
function htmlFilaPausada(p, d) {
  const h = p.horario;
  const activo = d.ocupado === "p" + p.id ? htmlTrabajando("Reactivando…")
    : htmlInterruptor(false, `data-accion="reactivar" data-id="${esc(p.id)}"`,
                      d.pausadosBloqueado || Boolean(d.ocupado), "", h.hora);
  return `<tr class="fila-plan lugar-pausado apagado" title="Guardado en la app: se reactiva con el interruptor">
    <td class="hora">${esc(h.hora || "—")}</td>
    <td>${h.estado === "activo" ? htmlDias(h) : "—"}</td>
    <td>${activo}${htmlEstadoPausa(p)}</td></tr>`;
}

// Todas las filas ordenadas por hora (las que no tienen hora, al final). Los lugares
// vacíos no se muestran: el botón "+ Horario" dice si queda alguno libre.
function filasHorarios(d) {
  const enLuz = new Set(d.lugares.map((h) => h.pausa_id).filter(Boolean));
  const filas = [];
  for (const h of d.lugares) {
    if (h.estado !== "vacio") filas.push({ hora: h.hora, lugar: h.lugar, html: htmlLugar(h, d) });
  }
  for (const p of d.pausados || []) {
    if (!enLuz.has(p.id)) filas.push({ hora: p.horario.hora, lugar: 9, html: htmlFilaPausada(p, d) });
  }
  filas.sort((a, b) => (a.hora || "99:99").localeCompare(b.hora || "99:99") || a.lugar - b.lugar);
  return filas.length ? filas.map((f) => f.html).join("")
    : '<tr class="libres"><td colspan="3"><span class="tenue">No hay horarios en la luz</span></td></tr>';
}

function htmlNuevoMagic(d) {
  const libres = d.lugares.filter((h) => h.estado === "vacio").length;
  return libres
    ? `<button type="button" class="boton chico" data-accion="mh-nuevo"
         title="${libres === 1 ? "Queda 1 lugar libre" : `Quedan ${libres} lugares libres`}">+ Horario</button>`
    : `<button type="button" class="boton chico" data-accion="mh-nuevo"
         title="Los 6 lugares de la luz están ocupados: se puede reemplazar uno">+ Horario <span class="tenue">(sin lugar libre)</span></button>`;
}

function htmlAvisosPausados(d) {
  return d.pausadosAviso ? `<p class="aviso error-horarios" role="alert">${esc(d.pausadosAviso)}</p>` : "";
}

// Un bloque por luz, cerrado al abrir la app. Abierto o cerrado se guarda aparte de las
// lecturas: releer o escribir redibuja el bloque, pero no lo cierra.
const bloquesAbiertos = new Set(); // ids de luz con el bloque abierto

function plural(n, uno, varios) {
  return `${n} ${n === 1 ? uno : varios}`;
}

// "6 horarios · 5 activos" (y en el Velador, "· 5 planes"); antes de leer, "tocá para ver"
function resumenBloque(d) {
  if (!d) return "tocá para ver";
  if (d.estado === "leyendo") return "Leyendo…";
  if (d.estado === "error") return "No se pudo leer";
  let total, activos;
  if (d.tipo === "tuya") {
    total = d.horarios.length;
    activos = d.horarios.filter((h) => h.activo === true && !h.vencido).length;
  } else {
    const usados = d.lugares.filter((h) => h.estado !== "vacio");
    const enLuz = new Set(usados.map((h) => h.pausa_id).filter(Boolean));
    total = usados.length + (d.pausados || []).filter((p) => !enLuz.has(p.id)).length;
    activos = usados.filter((h) => h.estado === "activo" && !h.pausa_id).length;
  }
  let texto = total ? `${plural(total, "horario", "horarios")} · ${plural(activos, "activo", "activos")}` : "Sin horarios";
  if (d.tipo === "tuya" && d.planes && !d.planesError) {
    const planes = ["despertar", "sueno"].reduce((n, k) => n + (d.planes[k] && !d.planes[k].error ? d.planes[k].planes.length : 0), 0);
    texto += ` · ${plural(planes, "plan", "planes")}`;
  }
  return texto;
}

function alternarBloque(l) {
  const abrir = !bloquesAbiertos.has(l.id);
  if (abrir) bloquesAbiertos.add(l.id);
  else bloquesAbiertos.delete(l.id);
  if (!abrir) cerrarOpcionesPausa(false);
  dibujarHorarios();
  // Se lee solo la primera vez que se abre (después, con "Leer de nuevo")
  if (abrir && !horariosDeLuz[l.id]) leerHorariosDe(l);
}

function htmlHorariosLuz(l) {
  const d = horariosDeLuz[l.id];
  const abierto = bloquesAbiertos.has(l.id);
  return `
    <article class="tarjeta horarios-luz${abierto ? " abierto" : ""}" data-horarios="${l.id}">
      <h3 class="horarios-titulo">
        <button type="button" class="horarios-cabeza" data-accion="desplegar-luz" id="bloque-boton-${l.id}"
                aria-expanded="${abierto}" aria-controls="bloque-${l.id}">
          <span class="horarios-nombre">${esc(l.nombre)}</span>
          <span class="horarios-resumen${d && d.estado === "error" ? " error-resumen" : ""}">${esc(resumenBloque(d))}</span>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
        </button>
      </h3>
      <div class="horarios-panel" id="bloque-${l.id}" role="region" aria-labelledby="bloque-boton-${l.id}">
        <div class="horarios-panel-dentro" ${abierto ? "" : "inert"}>${abierto || d ? htmlCuerpoHorarios(l, d) : ""}</div>
      </div>
    </article>`;
}

function htmlCuerpoHorarios(l, d) {
  d = d || { estado: "leyendo" };
  luzDibujando = l;
  const releer = `<div class="horarios-barra"><button type="button" class="boton chico" data-accion="releer-luz"
      ${d.estado === "leyendo" ? "disabled" : ""}>Leer de nuevo</button></div>`;
  let cuerpo;
  if (d.estado === "leyendo") {
    cuerpo = '<p class="aviso">Leyendo…</p>';
  } else if (d.estado === "error") {
    cuerpo = `<p class="aviso error-horarios">${esc(d.error)}</p>`;
  } else if (d.tipo === "tuya") {
    cuerpo = htmlHorariosTuya(d);
  } else {
    cuerpo = `
      <div class="reloj-fila">
        <p class="reloj">${esc(textoReloj(d.reloj))}</p>
        <span class="botones-fila">
          <button class="boton chico" data-accion="poner-en-hora">Poner en hora</button>
          ${htmlNuevoMagic(d)}
        </span>
      </div>
      <p class="aviso">${esc(d.aviso || "")}</p>
      ${htmlAvisosPausados(d)}
      <div class="tabla-desliza">
        <table class="tabla-horarios tabla-tuya tabla-planes">
          <thead><tr><th>Hora</th><th>Días</th><th>Activo</th></tr></thead>
          <tbody>${filasHorarios(d)}</tbody>
        </table>
      </div>`;
  }
  return releer + cuerpo;
}

function dibujarHorarios() {
  const html = luces.filter((l) => l.tieneHorarios)
    .sort((a, b) => a.nombre.localeCompare(b.nombre, "es"))
    .map(htmlHorariosLuz).join("");
  parcharHijos(document.getElementById("horarios"), desdeHtml(html));
}

// Lo que la pantalla guarda de una lectura (también de la que viene después de escribir)
// Tuya: los horarios simples están en su nube. La fila muestra hora, días y el
// interruptor; tocar la fila abre la ventana del horario (hora, días, prender o apagar,
// borrar). Apagar uno semanal pregunta "¿Solo esta vez?" en la misma fila; prender es un
// toque. Los resguardos corren en el servidor, en silencio.
function claveHn(n) {
  return `hn:${n}`;
}
function htmlEstadoHorarioNube(h) {
  if (!h.pausa) return '<span class="estado-pausa">Apagado</span>';
  if (h.pausa.auto) return `<span class="estado-pausa">Apagado solo esta vez · vuelve ${esc(h.pausa.vuelve)}</span>`;
  return `<span class="estado-pausa">Apagado solo esta vez · no vuelve solo, tocá el interruptor
    <small>${esc(h.pausa.motivo || "")}</small></span>`;
}
function htmlActivoHorarioNube(h, d) {
  const clave = claveHn(h.n);
  if (d.ocupado === clave) return htmlTrabajando(h.activo ? "Apagando…" : "Prendiendo…");
  if (d.opciones === clave) {
    return `<span class="opciones-pausa pregunta-plan">
      ${htmlBotonActivo(false, { datos: 'data-accion="hn-cancelar"', etiqueta: "Dejarlo activo" })}
      <span class="pregunta">¿Solo esta vez?</span>
      <span class="respuestas">
        <button type="button" class="boton chico" data-accion="hn-apagar-como" data-solo="1">Sí</button>
        <button type="button" class="boton chico" data-accion="hn-apagar-como" data-solo="0">No</button>
      </span>
    </span>`;
  }
  if (typeof h.activo !== "boolean") return htmlInterruptor(false, "", true, "Estado desconocido: se cambia en SmartLife", h.hora);
  if (h.vencido) return htmlInterruptor(h.activo, "", true, "Vencido: tocá la fila para elegir otra hora", h.hora);
  return htmlInterruptor(h.activo, `data-accion="${h.activo ? "hn-apagar" : "hn-prender"}"`,
                         Boolean(d.ocupado), "", h.hora, h.color) + (h.activo ? "" : htmlEstadoHorarioNube(h));
}
function htmlFilaHorarioNube(h, d) {
  const dias = h.sin_dias ? "—" : htmlDias(h);
  const que = h.prender === null ? esc(h.accion) : h.prender ? "Prende" : "Apaga";
  return `<tr class="fila-plan${h.vencido || h.activo === false ? " apagado" : ""}" data-horario-nube data-n="${h.n}"
      tabindex="0" title="Ver y editar el horario" aria-label="${esc(que)} a las ${esc(h.hora || "—")}: ver y editar">
    <td class="hora">${esc(h.hora || "—")}</td><td>${dias}</td><td>${htmlActivoHorarioNube(h, d)}</td></tr>`;
}
function htmlHorariosTuya(d) {
  const filas = d.horarios.length
    ? d.horarios.map((h) => htmlFilaHorarioNube(h, d)).join("")
    : '<tr class="libres"><td colspan="3"><span class="tenue">No hay horarios en la nube</span></td></tr>';
  const aviso = d.horariosAviso ? `<p class="aviso error-horarios" role="alert">${esc(d.horariosAviso)}</p>` : "";
  const crear = d.puedeCrear
    ? '<button type="button" class="boton chico" data-accion="hn-nuevo">+ Horario</button>'
    : '<span class="tenue" title="Ningún horario dice la zona horaria de la luz">Para crear el primero, usá SmartLife</span>';
  return `
    <div class="reloj-fila"><p class="reloj">Nube de Tuya</p>${crear}</div>
    ${aviso}
    <div class="tabla-desliza">
      <table class="tabla-horarios tabla-tuya tabla-planes">
        <thead><tr><th>Hora</th><th>Días</th><th>Activo</th></tr></thead>
        <tbody>${filas}</tbody>
      </table>
    </div>
    ${d.planes === undefined ? "" : htmlPlanesTuya(d)}`;
}

// Planes de sueño y despertar (SmartLife). La fila muestra solo horario, días y el
// interruptor; los detalles (transición, duración, color) están en la ventana del plan,
// que se abre al tocar la fila. Apagar pregunta "¿Solo esta vez?" en la misma fila.
function textoMinutos(m) {
  const h = Math.floor(m / 60), r = m % 60;
  return h && r ? `${h} h ${String(r).padStart(2, "0")}` : h ? `${h} h` : `${r} min`;
}
function hsvARgb(tono, sat, val) {
  const h = (((tono % 360) + 360) % 360) / 60, s = sat / 100, v = val / 100;
  const c = v * s, x = c * (1 - Math.abs((h % 2) - 1)), m = v - c;
  const [r, g, b] = h < 1 ? [c, x, 0] : h < 2 ? [x, c, 0] : h < 3 ? [0, c, x]
    : h < 4 ? [0, x, c] : h < 5 ? [x, 0, c] : [c, 0, x];
  return [r, g, b].map((k) => Math.round((k + m) * 255));
}
function clavePlan(dato, n) {
  return `plan:${dato}:${n}`;
}
// Lo que dice la fila de un plan apagado
function htmlEstadoPlan(p) {
  if (!p.pausa) return '<span class="estado-pausa">Apagado</span>';
  if (p.pausa.auto) return `<span class="estado-pausa">Apagado solo esta vez · vuelve ${esc(p.pausa.vuelve)}</span>`;
  return `<span class="estado-pausa">Apagado solo esta vez · no vuelve solo, tocá el interruptor
    <small>${esc(p.pausa.motivo || "")}</small></span>`;
}
function htmlActivoPlan(p, dato, d) {
  const clave = clavePlan(dato, p.n);
  if (d.ocupado === clave) return htmlTrabajando(p.activo ? "Apagando…" : "Prendiendo…");
  if (d.opciones === clave) {
    return `<span class="opciones-pausa pregunta-plan">
      ${htmlBotonActivo(false, { datos: 'data-accion="plan-cancelar"', etiqueta: "Dejarlo activo" })}
      <span class="pregunta">¿Solo esta vez?</span>
      <span class="respuestas">
        <button type="button" class="boton chico" data-accion="plan-apagar-como" data-solo="1">Sí</button>
        <button type="button" class="boton chico" data-accion="plan-apagar-como" data-solo="0">No</button>
      </span>
    </span>`;
  }
  if (typeof p.activo !== "boolean") {
    return htmlInterruptor(false, "", true, "Estado desconocido: se cambia en SmartLife");
  }
  const color = p.color ? hsvARgb(p.color.tono, p.color.saturacion, 100) : null;
  return htmlInterruptor(p.activo, `data-accion="${p.activo ? "plan-apagar" : "plan-prender"}"`,
                         Boolean(d.ocupado), "", p.inicio, color) + (p.activo ? "" : htmlEstadoPlan(p));
}
function htmlFilaPlan(p, dato, d) {
  const dias = p.dias ? htmlDias(p) : `<span class="una-vez">${esc(p.texto_dias)}</span>`;
  return `<tr class="fila-plan${p.activo === false ? " apagado" : ""}" data-plan data-dato="${dato}" data-n="${p.n}"
      tabindex="0" title="Ver y editar el plan" aria-label="${dato === "despertar" ? "Despertar" : "Sueño"} de ${esc(p.inicio)} a ${esc(p.fin)}: ver y editar">
    <td class="hora">${esc(p.inicio)} ~ ${esc(p.fin)}</td><td>${dias}</td><td>${htmlActivoPlan(p, dato, d)}</td></tr>`;
}
function htmlBloquePlanes(titulo, dato, d) {
  const bloque = d.planes[dato];
  const nombre = dato === "despertar" ? "despertar" : "sueño";
  let cuerpo;
  if (!bloque) {
    cuerpo = `<p class="aviso">Sin datos de ${nombre}.</p>`;
  } else if (bloque.error) {
    cuerpo = `<p class="aviso error-horarios">${esc(bloque.error)}</p>`;
  } else {
    const filas = bloque.planes.length
      ? bloque.planes.map((p) => htmlFilaPlan(p, dato, d)).join("")
      : `<tr class="libres"><td colspan="3"><span class="tenue">No hay planes de ${nombre}</span></td></tr>`;
    cuerpo = `<div class="tabla-desliza">
      <table class="tabla-horarios tabla-tuya tabla-planes">
        <thead><tr><th>Horario</th><th>Días</th><th>Activo</th></tr></thead>
        <tbody>${filas}</tbody>
      </table>
    </div>`;
  }
  return `<h4 class="titulo-planes">${titulo}</h4>${cuerpo}`;
}
function htmlPlanesTuya(d) {
  if (d.planesError) {
    return `<h4 class="titulo-planes">Despertar y sueño</h4><p class="aviso error-horarios">${esc(d.planesError)}</p>`;
  }
  const aviso = d.planesAviso ? `<p class="aviso error-horarios" role="alert">${esc(d.planesAviso)}</p>` : "";
  return aviso + htmlBloquePlanes("Despertar", "despertar", d) + htmlBloquePlanes("Sueño", "sueno", d);
}

function datosHorarios(r) {
  if (r.tipo === "tuya") {
    return { estado: "ok", tipo: "tuya", horarios: r.horarios || [], huellaHorarios: r.huella_horarios || "",
             puedeCrear: Boolean(r.puede_crear), colorEditable: Boolean(r.color_editable), horariosAviso: r.horarios_aviso || "",
             planes: r.planes, planesError: r.planes_error || "", planesAviso: r.planes_aviso || "",
             tonoEditable: Boolean(r.tono_editable) };
  }
  return { estado: "ok", lugares: r.lugares, reloj: r.reloj, huella: r.huella, admiteBlanco: r.admite_blanco,
           pausados: r.pausados || [], pausadosAviso: r.pausados_aviso || "",
           pausadosBloqueado: Boolean(r.pausados_bloqueado), pausadosVencidos: r.pausados_vencidos || 0 };
}

async function leerHorariosDe(l) {
  const version = (horariosDeLuz[l.id]?.version || 0) + 1;
  horariosDeLuz[l.id] = { estado: "leyendo", version };
  dibujarHorarios();
  let nuevo;
  try {
    const r = await api(`/api/luces/${l.id}/horarios`);
    nuevo = { ...datosHorarios(r), version };
  } catch (e) {
    nuevo = { estado: "error", error: e.message, version };
  }
  // Una lectura vieja (de antes de "Leer de nuevo") no pisa a la nueva
  if (horariosDeLuz[l.id].version !== version) return;
  horariosDeLuz[l.id] = nuevo;
  dibujarHorarios();
}

// Abrir o cerrar el bloque de una luz, y "Leer de nuevo" (cada luz por separado; el
// servidor toma el candado de esa luz). Nada se lee solo al abrir la app.
document.getElementById("horarios").addEventListener("click", (e) => {
  const boton = e.target.closest('[data-accion="desplegar-luz"], [data-accion="releer-luz"]');
  if (!boton || boton.disabled) return;
  const l = luzDeElemento(boton);
  if (!l) return;
  if (boton.dataset.accion === "desplegar-luz") alternarBloque(l);
  else leerHorariosDe(l);
});

// ---------- poner en hora (con confirmación) ----------

const dialogoReloj = document.getElementById("dialogo-reloj");
let relojDe = null; // luz cuyo reloj se va a poner en hora

function abrirPonerEnHora(l) {
  const d = horariosDeLuz[l.id];
  const r = d && d.reloj;
  relojDe = l;
  document.getElementById("reloj-titulo").textContent = "Poner en hora: " + l.nombre;
  document.getElementById("reloj-diferencia").textContent = r && r.controlador
    ? `En la última lectura, el reloj de ${l.nombre} marcaba ${r.controlador} y ${EL_EQUIPO} ${r.compu}: ` +
      `${r.diferencia_min === 0 ? "estaba en hora" : "estaba " + estadoReloj(r.diferencia_min)}.`
    : `En la última lectura, ${l.nombre} no informó su hora.`;
  document.getElementById("reloj-error").textContent = "";
  document.getElementById("reloj-confirmar").disabled = false;
  dialogoReloj.showModal();
}

document.getElementById("horarios").addEventListener("click", (e) => {
  const boton = e.target.closest('[data-accion="poner-en-hora"], ' +
                                 '[data-accion="pausar"], [data-accion="reactivar"], [data-accion="pausar-modo"], ' +
                                 '[data-accion="cancelar-pausa"]');
  if (!boton) return;
  const id = Number(boton.closest("[data-horarios]").dataset.horarios);
  const l = luces.find((x) => x.id === id);
  if (!l) return;
  if (boton.dataset.accion === "poner-en-hora") abrirPonerEnHora(l);
  // (Restaurar desde un respaldo está desconectado: ver conectarRestaurar)
  else if (boton.dataset.accion === "pausar") abrirOpcionesPausa(l, Number(boton.dataset.lugar));
  else if (boton.dataset.accion === "cancelar-pausa") cerrarOpcionesPausa();
  else if (boton.dataset.accion === "pausar-modo") {
    hacerPausa(l, "pausar", { lugar: Number(boton.dataset.lugar), modo: boton.dataset.modo });
  } else if (boton.dataset.accion === "reactivar") hacerPausa(l, "reactivar", { id: boton.dataset.id });
});

document.getElementById("reloj-cancelar").addEventListener("click", () => dialogoReloj.close());

document.getElementById("form-reloj").addEventListener("submit", async (e) => {
  e.preventDefault();
  const l = relojDe;
  const confirmar = document.getElementById("reloj-confirmar");
  confirmar.disabled = true;
  try {
    const r = await api(`/api/luces/${l.id}/reloj`, {});
    const d = horariosDeLuz[l.id];
    if (d && d.estado === "ok") {
      d.reloj = r.reloj;
      d.aviso = r.reloj.controlador
        ? `Reloj puesto en hora: ahora marca ${r.reloj.controlador}.`
        : "Se mandó la hora, pero la luz no la informó al releerla.";
    }
    dialogoReloj.close();
    dibujarHorarios();
  } catch (err) {
    document.getElementById("reloj-error").textContent = err.message;
    confirmar.disabled = false;
  }
});

// ---------- editar un horario (etapa 3a: "Revisar" relee y simula; no escribe nada) ----------

function resumenHorario(h) {
  if (!h) return "—";
  if (h.estado === "vacio") return "Vacío";
  if (h.estado === "no-interpretado") return `No se pudo interpretar (${h.motivo})`;
  if (h.estado === "desactivado") {
    return "Desactivado (con datos" + (h.detalle ? ": " + resumenHorario(h.detalle) : "") + ")";
  }
  return `${h.hora} · ${h.texto_dias} · ${h.accion}`;
}

function htmlResumen(h) {
  const muestra = h && h.color
    ? `<span class="muestra" style="background: rgb(${h.color.map(Number).join(",")})" aria-hidden="true"></span>`
    : "";
  const clase = !h ? "" : h.estado === "vacio" ? "tenue"
    : h.estado === "no-interpretado" || h.estado === "desactivado" ? "no-interpretado" : "";
  return `<span class="${clase}">${muestra}${esc(resumenHorario(h))}</span>`;
}

// Qué pasa en cada lugar, en palabras de la pantalla. Solo cambia cómo se muestra:
// los datos (y los bloqueos) vienen tal cual del servidor.
function queCambia(f, lugarPedido) {
  // Notas de restaurar
  if (/^(Saltea|Vuelve a tener) /.test(f.nota)) return { visible: true, texto: f.nota };
  if (f.nota === "Reactivado") return { visible: true, texto: "Reactivado (vuelve idéntico)" };
  if (f.nota === "Vuelve como estaba") return { visible: true, texto: "Vuelve como estaba en el respaldo" };
  if (lugarPedido === 0 && f.nota === "Queda vacío") return { visible: true, texto: "Queda vacío" };
  const delRespaldo = /^Viene del lugar (\d+) del respaldo$/.exec(f.nota);
  if (delRespaldo) return { visible: true, texto: `Se corre (en el respaldo estaba en el lugar ${delRespaldo[1]})` };
  if (f.nota.startsWith("Nuevo")) {
    if (f.lugar !== lugarPedido) return { visible: true, texto: f.nota }; // el nuevo cae en otro lugar
    return { visible: true, texto: f.antes.estado === "vacio" ? "Nuevo" : "Reemplaza" };
  }
  const corre = /^Viene del lugar (\d+)/.exec(f.nota);
  if (corre) return { visible: true, texto: `Se corre (estaba en el lugar ${corre[1]})` };
  if (f.nota === "Queda vacío") {
    // Vacío antes y después: no cambia nada. Si antes había algo, se corrió o se borró: se ve.
    return f.antes.estado === "vacio"
      ? { visible: false, texto: "Sin cambios" }
      : { visible: true, texto: "Queda vacío (lo que había se corre o se borra)" };
  }
  return { visible: false, texto: f.nota };
}

function filaCambio(lugar, antes, despues, texto, clase) {
  return `<tr class="${clase}"><td>${lugar}</td><td>${antes}</td><td>${despues}</td><td>${esc(texto)}</td></tr>`;
}

// Tabla "Antes → Después" con solo lo que cambia. Lo que se corre o se borra se ve siempre;
// lo que no cambia queda detrás de "Ver todos" (si conVerTodos), o no se muestra.
function htmlCambios(r, conVerTodos, lugarPedido) {
  const visibles = [];
  const ocultas = [];
  let ocultasConVacio = false;
  for (const f of r.filas) {
    const c = queCambia(f, lugarPedido);
    if (!c.visible && f.antes.estado === "vacio") ocultasConVacio = true;
    const fila = filaCambio(f.lugar, htmlResumen(f.antes), htmlResumen(f.despues), c.texto,
                            c.visible ? "cambia" : "sin-cambio");
    (c.visible ? visibles : ocultas).push(fila);
  }
  // Al restaurar, el lugar de un borrado es el del respaldo, no el de la luz: se aclara
  const borrados = r.borrados.map((b) => lugarPedido === 0
    ? filaCambio("—", htmlResumen(b.horario), "—",
                 `No vuelve (lugar ${b.lugar} del respaldo): ${b.motivo.toLowerCase()}`, "borra")
    : filaCambio(b.lugar, htmlResumen(b.horario), "—", "Se borra: " + b.motivo, "borra"));
  const filas = [...visibles, ...borrados, ...(conVerTodos ? ocultas : [])];
  let pie = "";
  if (ocultas.length) {
    // "lugares" si entre los que no cambian hay alguno vacío: un vacío no es un horario
    const texto = `Los otros ${ocultas.length} ${ocultasConVacio ? "lugares" : "horarios"} no cambian.`;
    pie = conVerTodos
      ? `<p class="otros-iguales">${texto} <button type="button" class="enlace" data-accion="ver-todos"
           aria-expanded="false">Ver todos</button></p>`
      : "";
  }
  return `<h4>Antes → Después</h4>
    <div class="tabla-desliza"><table class="tabla-horarios tabla-revision solo-cambios">
      <thead><tr><th>Lugar</th><th>Antes</th><th>Después</th><th>Qué pasa</th></tr></thead>
      <tbody>${filas.join("")}</tbody></table></div>${pie}`;
}

// ---------- escribir (etapa 3b): respaldo, sendTimers con una copia y verificación ----------

function textoEscritura(r) {
  const respaldo = r.respaldo ? ` Respaldo: ${r.respaldo}.` : "";
  const envio = r.falla_envio ? ` (al mandar: ${r.falla_envio})` : "";
  if (r.estado === "ok") return { ok: true, texto: `Listo: la luz quedó como se esperaba.${respaldo}` };
  if (r.estado === "sin-cambios") {
    return { ok: false, texto: `La luz no recibió el cambio${envio}: quedó como antes.${respaldo}` };
  }
  if (r.estado === "distinto") {
    return { ok: false, texto: `La luz quedó distinta a lo esperado en ${r.distintos.length === 1 ? "el lugar" : "los lugares"} ` +
             `${r.distintos.join(", ")}${envio}. Revisá la tabla; el estado anterior está en el respaldo.${respaldo}` };
  }
  return { ok: false, texto: `No se pudo verificar${envio}: leé de nuevo para ver cómo quedó.${respaldo}` };
}

// Después de escribir: lo que cambió (ya verificado) y cómo quedó el resto
function htmlDespuesDeEscribir(r, revision, lugarPedido) {
  if (r.estado === "ok") {
    return htmlCambios(revision, false, lugarPedido) + '<p class="otros-iguales">Los demás quedaron iguales (verificado).</p>';
  }
  if (r.estado === "distinto" && r.lugares) {
    const filas = r.distintos.map((k) => {
      const esperado = revision.filas[k - 1] ? revision.filas[k - 1].despues : null;
      return filaCambio(k, htmlResumen(esperado), htmlResumen(r.lugares[k - 1]), "Quedó distinto", "borra");
    });
    return `<h4>Lugares que difieren</h4>
      <div class="tabla-desliza"><table class="tabla-horarios tabla-revision">
        <thead><tr><th>Lugar</th><th>Esperado</th><th>Quedó</th><th></th></tr></thead>
        <tbody>${filas.join("")}</tbody></table></div>`;
  }
  return ""; // no llegó o no se pudo verificar: alcanza con el mensaje
}

function alternarVerTodos(e) {
  const ver = e.target.closest('[data-accion="ver-todos"]');
  if (!ver) return;
  const tabla = ver.closest(".resultado-revision").querySelector(".tabla-revision");
  const mostrar = tabla.classList.toggle("solo-cambios") === false;
  ver.setAttribute("aria-expanded", String(mostrar));
  ver.textContent = mostrar ? "Ocultar" : "Ver todos";
}
// ---------- pausar y reactivar: un toque, con los resguardos en el servidor ----------

const dialogoPausa = document.getElementById("dialogo-pausa");
let seguirPausa = null; // qué hace "Seguir" en el diálogo de confirmar un borrado

function abrirOpcionesPausa(l, lugar) {
  const d = horariosDeLuz[l.id];
  if (!d || d.estado !== "ok" || d.ocupado) return;
  cerrarOpcionesPausa(false);
  d.opciones = lugar;
  dibujarHorarios();
  const primera = document.querySelector(`[data-horarios="${l.id}"] .opciones-pausa [data-modo]:not(:disabled)`);
  if (primera) primera.focus();
}

function cerrarOpcionesPausa(redibujar = true) {
  let habia = false;
  for (const d of Object.values(horariosDeLuz)) {
    if (d.opciones) {
      d.opciones = null;
      habia = true;
    }
  }
  if (habia && redibujar) dibujarHorarios();
}

// Esc o un toque afuera: el horario queda activo, como estaba
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector("dialog[open]")) cerrarOpcionesPausa();
});
document.addEventListener("click", (e) => {
  if (!e.target.closest('.opciones-pausa, [data-accion="pausar"], [data-accion="plan-apagar"], [data-accion="hn-apagar"]')) cerrarOpcionesPausa();
});

// Solo si algo frenó el cambio: qué pasó, en un diálogo
function mostrarProblema(titulo, texto, bloqueos, alSeguir = null, textoSeguir = "Seguir") {
  seguirPausa = alSeguir;
  document.getElementById("pausa-seguir").textContent = textoSeguir;
  document.getElementById("pausa-titulo").textContent = titulo;
  document.getElementById("pausa-ayuda").textContent = texto;
  document.getElementById("pausa-resultado").innerHTML = htmlBloqueos(bloqueos || [], "Qué lo frena:");
  document.getElementById("pausa-seguir").hidden = !alSeguir;
  document.getElementById("pausa-cerrar").textContent = alSeguir ? "Cancelar" : "Cerrar";
  if (!dialogoPausa.open) dialogoPausa.showModal();
}
document.getElementById("pausa-cerrar").addEventListener("click", () => dialogoPausa.close());
document.getElementById("pausa-seguir").addEventListener("click", () => {
  const f = seguirPausa;
  seguirPausa = null;
  dialogoPausa.close();
  if (f) f();
});

// accion: "pausar" ({lugar, modo}) o "reactivar" ({id})
async function hacerPausa(l, accion, datos) {
  let d = horariosDeLuz[l.id];
  if (!d || d.estado !== "ok" || d.ocupado) return;
  d.opciones = null;
  d.ocupado = accion === "pausar" ? "l" + datos.lugar : "p" + datos.id;
  dibujarHorarios();
  const titulo = accion === "pausar" ? "No se pudo apagar" : "No se pudo reactivar";
  let r;
  try {
    r = await api(`/api/luces/${l.id}/horarios/${accion}`, { ...datos, huella: d.huella, directo: true });
  } catch (err) {
    d = horariosDeLuz[l.id];
    d.ocupado = null;
    dibujarHorarios();
    const extra = err.datos || {};
    if (extra.confirmar_borrado) {
      // flux_led borraría horarios de una sola vez ya vencidos: se pregunta
      const lista = extra.confirmar_borrado;
      const cuales = lista.map((b) => `el de las ${b.hora || "—"} (lugar ${b.lugar})`).join(" y ");
      mostrarProblema(accion === "pausar" ? "Antes de apagar" : "Antes de reactivar",
        `Al escribir, flux_led va a borrar ${cuales}: ${lista.length === 1 ? "era" : "eran"} de una sola vez y ya pasó. ¿Seguir?`,
        null, () => hacerPausa(l, accion, { ...datos, acepta_borrar: lista.map((b) => b.lugar) }));
      return;
    }
    mostrarProblema(titulo, err.message, extra.bloqueos);
    if (err.estado === 409 && !extra.bloqueos) leerHorariosDe(l); // la luz cambió: se muestra cómo está
    return;
  }
  d = horariosDeLuz[l.id];
  d.ocupado = null;
  if (r.lugares) Object.assign(d, datosHorarios(r));
  d.aviso = "";
  dibujarHorarios();
  avisarPausadosVencidos();
  if (!r.lugares) leerHorariosDe(l);
  // Salió bien: la fila ya lo muestra, sin mensaje. Si no, qué pasó. Un problema con
  // la lista de pausados se muestra aunque la luz haya quedado bien.
  if (r.estado !== "ok") mostrarProblema(titulo, textoEscritura(r).texto + (r.pausa_nota ? ` ${r.pausa_nota}` : ""));
  else if (r.pausa_nota) mostrarProblema(accion === "pausar" ? "Se apagó, pero…" : "Se reactivó, pero…", r.pausa_nota);
}

// ---------- planes de sueño y despertar: interruptor y ventana del plan ----------
// Los resguardos (releer, comparar la huella, cambiar solo los bytes de ese plan,
// respaldo, verificar) corren en el servidor, en silencio: solo se avisa si hay un problema.

// ---------- horarios simples de las Tuya (nube) ----------
function horarioNubeDe(l, n) {
  const d = horariosDeLuz[l.id];
  if (!d || d.estado !== "ok" || d.tipo !== "tuya") return {};
  return { d, h: n === null ? null : d.horarios.find((x) => x.n === n) };
}

function aplicarHorariosNube(l, r) {
  const d = horariosDeLuz[l.id];
  if (!d || d.estado !== "ok") return;
  d.horarios = r.horarios || [];
  d.huellaHorarios = r.huella_horarios || "";
  d.puedeCrear = Boolean(r.puede_crear);
  d.horariosAviso = r.horarios_aviso || "";
  dibujarHorarios();
}

async function volverHorarioNube(l, id) {
  try {
    aplicarHorariosNube(l, await api(`/api/luces/${l.id}/horarios-nube/volver`, { volver: id }));
  } catch (err) {
    mostrarProblema("No se pudo", err.message);
    leerHorariosDe(l);
  }
}

function mostrarProblemaHn(l, titulo, err) {
  const volver = err.datos && err.datos.volver;
  mostrarProblema(titulo, err.message, null, volver ? () => volverHorarioNube(l, volver) : null,
                  (err.datos && err.datos.texto_volver) || "Volver a como estaba");
  if (err.estado === 409 || err.estado === 502) leerHorariosDe(l); // se muestra cómo quedó
}

async function cambiarActivoHn(l, n, activo, solo) {
  let { d, h } = horarioNubeDe(l, n);
  if (!h || d.ocupado) return;
  d.opciones = null;
  d.ocupado = claveHn(n);
  dibujarHorarios();
  let r;
  try {
    r = await api(`/api/luces/${l.id}/horarios-nube/activo`,
                  { n, huella: d.huellaHorarios, activo, solo_esta_vez: solo });
  } catch (err) {
    horariosDeLuz[l.id].ocupado = null;
    dibujarHorarios();
    mostrarProblemaHn(l, activo ? "No se pudo prender" : "No se pudo apagar", err);
    return;
  }
  horariosDeLuz[l.id].ocupado = null;
  aplicarHorariosNube(l, r);
  if (r.nota) mostrarProblema(activo ? "Se prendió, pero…" : "Se apagó, pero…", r.nota);
}

function preguntarSoloEstaVezHn(l, n) {
  const { d, h } = horarioNubeDe(l, n);
  if (!h || d.ocupado) return;
  if (!h.dias) { // de una sola vez: no hay "próximo" que saltear
    cambiarActivoHn(l, n, false, false);
    return;
  }
  cerrarOpcionesPausa(false);
  d.opciones = claveHn(n);
  dibujarHorarios();
  const si = document.querySelector(`[data-horarios="${l.id}"] .pregunta-plan [data-solo="1"]`);
  if (si) si.focus();
}

// La ventana del horario: ver, editar, crear (n = null) y borrar
const dialogoHn = document.getElementById("dialogo-hn");
// La misma ventana sirve para las Tuya (tipo "tuya": horario de la nube, por número) y para
// la Magic Home (tipo "magic": un lugar de la luz, con color, y quizás a reemplazar).
const editorHn = { tipo: "tuya", luz: null, n: null, horario: null, huella: "", dias: [], prender: true, editable: true,
                   lugar: null, nuevo: false, reemplazar: false, accion: "color", original: null, pendiente: null };

const MINUTOS_FADE = Array.from({ length: 24 }, (_, k) => (k + 1) * 5);
const opcionesFade = (sin = "De golpe") => `<option value="0">${sin}</option>` +
  MINUTOS_FADE.map((m) => `<option value="${m}">${textoMinutos(m)}</option>`).join("");

// En las Tuya un horario simple no respeta el color, pero un despertar sí: al elegir un color
// sin fade se usa el más corto
const FADE_POR_COLOR = MINUTOS_FADE[0];
const POR_COLOR = `Con color, esta luz prende de a poco, en ${FADE_POR_COLOR} minutos.`;

// Deja la ventana lista para un tipo: sus acciones y nada de lo propio del otro
function modoHn(tipo) {
  editorHn.tipo = tipo;
  editorHn.pendiente = null;
  Object.assign(editorHn, { fade: false, dPlanes: null, conColor: false, colorEditable: false, porColor: false });
  document.getElementById("hn-fade").innerHTML = document.getElementById("hn-salida").innerHTML = opcionesFade();
  document.getElementById("hn-queda").innerHTML = opcionesFade("Siempre");
  document.getElementById("hn-mas").open = false;
  for (const id of ["hn-lugar", "hn-revision", "hn-confirmar"]) {
    document.getElementById(id).hidden = true;
  }
  document.getElementById("hn-confirmar-cambios").innerHTML = "";
  document.getElementById("hn-revision-cuerpo").innerHTML = "";
  document.getElementById("hn-botones").hidden = false;
}

function dibujarDiasHn() {
  document.getElementById("hn-dias").innerHTML = editorHn.dias.map((on, k) =>
    `<button type="button" class="dia-boton" data-dia="${k}" aria-pressed="${on}" title="${NOMBRES_DIAS[k]}"
             aria-label="${NOMBRES_DIAS[k]}" ${editorHn.editable ? "" : "disabled"}>${LETRAS_DIAS[k]}</button>`).join("");
  document.getElementById("hn-cuando").textContent = editorHn.dias.some(Boolean) ? ""
    : editorHn.tipo === "magic" ? "" : "Una sola vez";
}
function dibujarAccionHn() {
  const magic = editorHn.tipo === "magic", el = (id) => document.getElementById("hn-" + id);
  const prender = magic ? editorHn.accion !== "apagar" : editorHn.prender;
  for (const b of document.querySelectorAll("#hn-accion [data-valor]")) {
    b.setAttribute("aria-pressed", String((b.dataset.valor === "prender") === prender));
    b.disabled = !editorHn.editable;
  }
  // Solo lo que esta luz acepta con esta acción
  const fade = fadeHn(), puede = puedeColorHn(), conColor = conColorHn(), apagado = apagadoHn();
  el("mas").hidden = !editorHn.editable || !editorHn.fade;
  el("fila-fade").hidden = !editorHn.fade;
  el("fade-nombre").textContent = prender ? "Prende" : "Se apaga";
  el("fila-queda").hidden = !(fade && prender);
  el("fila-salida").hidden = !apagado;
  el("fila-como").hidden = !(editorHn.editable && prender && (puede || colorPorPlanHn()));
  for (const b of document.querySelectorAll("#hn-como [data-como]")) {
    b.setAttribute("aria-pressed", String((b.dataset.como === "color") === conColor));
  }
  el("campos-color").hidden = !(editorHn.editable && (conColor || (fade && prender)));
  el("fila-color").hidden = !conColor;
  el("brillo-valor").textContent = el("brillo").value + " %";
  const t = horaHn() ? minutosDe(horaHn()) : null;
  el("fade-texto").textContent = !fade || t === null ? "" : (editorHn.porColor ? POR_COLOR + "\n" : "") + (prender
    ? `Prende ${aHoraMin(t - fade)} → ${aHoraMin(t)}` + (!apagado ? "" : apagado.fade
      ? ` · se apaga ${aHoraMin(t + apagado.queda)} → ${aHoraMin(t + apagado.queda + apagado.fade)}`
      : ` · se apaga ${aHoraMin(t + apagado.queda)}`)
    : `Se apaga ${aHoraMin(t)} → ${aHoraMin(t + fade)}`);
  el("mas-resumen").textContent = fade ? `Fade ${textoMinutos(fade)}` : "";
}
// {queda, fade} si prende con fade y después se apaga sola, o null
function apagadoHn() {
  const queda = Number(document.getElementById("hn-queda").value);
  return fadeHn() && editorHn.prender && queda
    ? { queda, fade: Number(document.getElementById("hn-salida").value) } : null;
}
// Con fade siempre hay un color: arranca con el de otro plan de la luz, si no se eligió uno
function colorDelPlanHn() {
  if (!fadeHn() || editorHn.conColor) return;
  const bloque = editorHn.dPlanes.planes[editorHn.prender ? "despertar" : "sueno"];
  const modelo = bloque && (bloque.planes || []).find((x) => x.color && x.color.valor);
  if (!modelo) return;
  const c = modelo.color;
  ponerColor(document.getElementById("hn-fila-color"), aHex(deTonoSat(c.tono, c.saturacion)));
  document.getElementById("hn-brillo").value = c.valor;
}
// ¿Esta luz deja elegir el color con lo que está puesto? (con fade es el color del plan)
function puedeColorHn() {
  if (editorHn.tipo === "magic") return true;
  return fadeHn() ? editorHn.dPlanes.tonoEditable : editorHn.colorEditable;
}
// ¿Puede llevar color usando un plan de despertar?
const colorPorPlanHn = () => Boolean(editorHn.fade && editorHn.dPlanes.tonoEditable);
// El fade que se puso solo por elegir un color se va con el color
function sacarFadePorColorHn() {
  if (!editorHn.porColor) return;
  Object.assign(editorHn, { porColor: false, conColor: false });
  document.getElementById("hn-fade").value = "0";
}
function conColorHn() {
  const prender = editorHn.tipo === "magic" ? editorHn.accion !== "apagar" : editorHn.prender;
  return Boolean(puedeColorHn() && (fadeHn() || (editorHn.conColor && prender)));
}
// {color, brillo} elegidos, o nada
const colorHn = () => (conColorHn() ? { color: deHex(document.getElementById("hn-color").value),
                                        brillo: Number(document.getElementById("hn-brillo").value) } : {});
const fadeHn = () => (editorHn.fade ? Number(document.getElementById("hn-fade").value) : 0);

// "HH:MM" de la ventana, o null si no es válida
function horaHn() {
  const th = document.getElementById("hn-hora").value, tm = document.getElementById("hn-minuto").value;
  const h = Number(th), m = Number(tm);
  if (th === "" || tm === "" || !Number.isInteger(h) || !Number.isInteger(m) || h < 0 || h > 23 || m < 0 || m > 59) return null;
  return `${dosCifras(h)}:${dosCifras(m)}`;
}

function abrirHorarioNube(l, n) {
  const { d, h } = horarioNubeDe(l, n);
  if (!d || (n !== null && !h)) return;
  cerrarOpcionesPausa();
  modoHn("tuya");
  const nuevo = n === null;
  let hora;
  if (nuevo) {
    const ahora = new Date(Date.now() + 60 * 60 * 1000); // dentro de una hora, en punto
    hora = `${dosCifras(ahora.getHours())}:00`;
  } else {
    hora = h.hora || "00:00";
  }
  Object.assign(editorHn, { luz: l, n, horario: h, huella: d.huellaHorarios,
                            dias: nuevo ? Array(7).fill(true) : h.dias ? [...h.dias] : Array(7).fill(false),
                            prender: nuevo ? true : h.prender !== false,
                            editable: nuevo || h.editable });
  // Fade: en las luces con planes de sueño y despertar que se pudieron leer
  if (d.planes && !d.planesError) {
    editorHn.fade = true;
    editorHn.dPlanes = d;
  }
  document.getElementById("hn-brillo").value = 100;
  editorHn.colorEditable = Boolean(d.colorEditable);
  editorHn.conColor = Boolean(h && h.color);
  ponerColor(document.getElementById("hn-fila-color"), aHex((h && h.color) || [255, 140, 40]));
  if (h && h.color) document.getElementById("hn-brillo").value = h.brillo;
  editorHn.colorDeAntes = JSON.stringify(colorHn());
  document.getElementById("hn-titulo").textContent = `${nuevo ? "Nuevo horario" : "Horario"} · ${l.nombre}`;
  document.getElementById("hn-ayuda").textContent = editorHn.editable ? ""
    : `Este horario se edita en SmartLife (${(h.motivo || "").toLowerCase()}). Desde acá se puede prender, apagar o borrar.`;
  document.getElementById("hn-hora").value = hora.slice(0, 2);
  document.getElementById("hn-minuto").value = hora.slice(3, 5);
  for (const id of ["hn-hora", "hn-minuto"]) document.getElementById(id).disabled = !editorHn.editable;
  let activo = "";
  if (!nuevo) {
    if (h.fecha) activo = `Una sola vez: ${esc(h.fecha)}${h.vencido ? " (ya pasó)" : ""}`;
  }
  document.getElementById("hn-activo").innerHTML = activo;
  document.getElementById("hn-error").textContent = "";
  document.getElementById("hn-borrar").hidden = nuevo;
  document.getElementById("hn-botones").hidden = false;
  document.getElementById("hn-confirmar").hidden = true;
  const guardar = document.getElementById("hn-guardar");
  guardar.hidden = !editorHn.editable;
  guardar.disabled = false;
  guardar.textContent = nuevo ? "Crear" : "Guardar";
  dibujarDiasHn();
  dibujarAccionHn();
  dialogoHn.showModal();
}

function problemaHn() {
  if (!horaHn()) return "La hora no es válida (de 00:00 a 23:59).";
  const fade = fadeHn(), minutos = minutosDe(horaHn());
  if (!fade) return "";
  const con = editorHn.porColor ? "color" : "fade";
  if (!editorHn.dias.some(Boolean)) return `Con ${con}, elegí al menos un día.`;
  if (editorHn.horario && editorHn.horario.activo === false) return `Este horario está apagado: prendelo antes de ponerle ${con}.`;
  if (editorHn.porColor && minutos < fade) return `Con color empieza a prender ${fade} minutos antes, el día anterior: elegí una hora desde las ${aHoraMin(fade)}.`;
  if (editorHn.prender && minutos < fade) return "Con ese fade empezaría el día anterior: elegí menos minutos u otra hora.";
  const apagado = apagadoHn();
  if (apagado && minutos + apagado.queda + apagado.fade >= 1440) return "Se apagaría al día siguiente: elegí menos minutos u otra hora.";
  if (!editorHn.prender && minutos + fade >= 1440) return "Con ese fade terminaría al día siguiente: elegí menos minutos u otra hora.";
  return "";
}

// Lo que cambió respecto de lo que se abrió (en uno nuevo, siempre hay algo para crear)
function cambioHn() {
  const h = editorHn.horario;
  if (!h) return true;
  if (fadeHn() || JSON.stringify(colorHn()) !== editorHn.colorDeAntes || horaHn() !== h.hora || editorHn.prender !== h.prender) return true;
  if (!h.dias) return editorHn.dias.some(Boolean) || h.vencido; // de una vez: vencido se reprograma
  return editorHn.dias.some((on, k) => on !== h.dias[k]);
}

document.getElementById("hn-dias").addEventListener("click", (e) => {
  const b = e.target.closest("[data-dia]");
  if (!b || !editorHn.editable) return;
  const k = Number(b.dataset.dia);
  editorHn.dias[k] = !editorHn.dias[k];
  dibujarDiasHn();
  document.getElementById("hn-error").textContent = "";
});
document.getElementById("hn-accion").addEventListener("click", (e) => {
  const b = e.target.closest("[data-valor]");
  if (!b || !editorHn.editable) return;
  if (editorHn.tipo === "magic") {
    editorHn.accion = b.dataset.valor === "apagar" ? "apagar" : editorHn.conColor ? "color" : "como_estaba";
  } else editorHn.prender = b.dataset.valor === "prender";
  if (!editorHn.prender) sacarFadePorColorHn();
  colorDelPlanHn();
  dibujarAccionHn();
});
document.getElementById("hn-como").addEventListener("click", (e) => {
  const b = e.target.closest("[data-como]");
  if (!b || b.disabled) return;
  editorHn.conColor = b.dataset.como === "color";
  if (editorHn.tipo === "magic") editorHn.accion = b.dataset.como;
  else if (!editorHn.colorEditable) {
    const fade = document.getElementById("hn-fade");
    if (!editorHn.conColor) {
      fade.value = "0"; // «Como estaba» es sin plan
      editorHn.porColor = false;
    } else if (!fadeHn()) {
      fade.value = String(FADE_POR_COLOR);
      editorHn.porColor = true;
    }
  }
  dibujarAccionHn();
});
document.getElementById("form-hn").addEventListener("input", (e) => {
  if (e.target.name === "hn-reemplazo") editorHn.lugar = Number(e.target.value);
  if (e.target.id === "hn-fade") {
    editorHn.porColor = false; // lo eligió la persona
    colorDelPlanHn();
  }
  if (e.target.id === "hn-brillo" || e.target.dataset.parte) editorHn.conColor = true; // ya es el elegido
  dibujarDiasHn();
  dibujarAccionHn();
  document.getElementById("hn-error").textContent = "";
});
document.getElementById("hn-cerrar").addEventListener("click", () => dialogoHn.close());

// Borrar: confirmación explícita en la misma ventana (no se puede deshacer)
document.getElementById("hn-borrar").addEventListener("click", () => {
  if (editorHn.tipo === "magic") {
    pedirBorrarMagic();
    return;
  }
  const h = editorHn.horario;
  document.getElementById("hn-confirmar-texto").textContent =
    `¿Borrar el horario de las ${h.hora || "—"}${h.texto_dias ? ` (${h.texto_dias.toLowerCase()})` : h.fecha ? ` (${h.fecha})` : ""}? No se puede deshacer.`;
  document.getElementById("hn-botones").hidden = true;
  document.getElementById("hn-confirmar").hidden = false;
  document.getElementById("hn-no-borrar").focus();
});
document.getElementById("hn-no-borrar").addEventListener("click", () => {
  editorHn.pendiente = null;
  document.getElementById("hn-confirmar").hidden = true;
  document.getElementById("hn-botones").hidden = false;
});
document.getElementById("hn-si-borrar").addEventListener("click", async () => {
  const l = editorHn.luz, si = document.getElementById("hn-si-borrar");
  if (editorHn.tipo === "magic") {
    if (editorHn.pendiente) escribirMagic(editorHn.pendiente, si, "Borrando…");
    return;
  }
  si.disabled = true;
  si.textContent = "Borrando…";
  try {
    const r = await api(`/api/luces/${l.id}/horarios-nube/borrar`, { n: editorHn.n, huella: editorHn.huella });
    dialogoHn.close();
    aplicarHorariosNube(l, r);
  } catch (err) {
    dialogoHn.close();
    mostrarProblemaHn(l, "No se pudo borrar", err);
  } finally {
    si.disabled = false;
    si.textContent = "Sí, borrar";
  }
});

// Guardar (o Crear) es la confirmación: los resguardos corren en el servidor
document.getElementById("form-hn").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (editorHn.tipo === "magic") {
    guardarMagic();
    return;
  }
  const l = editorHn.luz;
  const errorTexto = document.getElementById("hn-error");
  if (!editorHn.editable) return;
  const problema = problemaHn();
  if (problema) {
    errorTexto.textContent = problema;
    return;
  }
  if (!cambioHn()) {
    dialogoHn.close(); // sin cambios: no se escribe nada
    return;
  }
  const guardar = document.getElementById("hn-guardar");
  const texto = guardar.textContent;
  guardar.disabled = true;
  guardar.textContent = editorHn.n === null ? "Creando…" : "Guardando…";
  if (fadeHn()) {
    await guardarConFade(l, guardar, texto);
    return;
  }
  try {
    const r = await api(`/api/luces/${l.id}/horarios-nube/guardar`,
                        { n: editorHn.n, huella: editorHn.huella, hora: horaHn(), dias: [...editorHn.dias],
                          prender: editorHn.prender, ...colorHn() });
    dialogoHn.close();
    aplicarHorariosNube(l, r);
    if (r.nota) mostrarProblema("Se guardó, pero…", r.nota);
  } catch (err) {
    guardar.textContent = texto;
    if (err.estado === 409) {
      errorTexto.textContent = err.message + " Cerrá y volvé a abrir el horario para ver cómo está ahora.";
      leerHorariosDe(l);
      return;
    }
    if (err.estado === 502 && err.datos && err.datos.volver) {
      dialogoHn.close();
      mostrarProblemaHn(l, "No se pudo verificar el cambio", err);
      return;
    }
    errorTexto.textContent = err.message;
    guardar.disabled = false;
  }
});

// Con fade no es un horario simple: es un plan (despertar o sueño) de la luz. Si ya existía
// el horario simple, primero se crea el plan y recién después se borra el simple.
async function guardarConFade(l, guardar, texto) {
  const fade = fadeHn(), minutos = minutosDe(horaHn()), dato = editorHn.prender ? "despertar" : "sueno";
  const apagado = apagadoHn(), dias = [...editorHn.dias], { n, huella } = editorHn;
  const color = editorHn.prender ? { valor: Number(document.getElementById("hn-brillo").value) } : {};
  if (conColorHn()) {
    const elegido = colorHn(), { tono, sat } = aTonoSat(elegido.color);
    Object.assign(color, { tono: tono ?? 0, saturacion: sat, valor: elegido.brillo });
  }
  // El fade de salida es un plan de sueño aparte: va primero, y si falla no se crea nada más
  const planes = apagado && apagado.fade
    ? [["sueno", { inicio: aHoraMin(minutos + apagado.queda), dias, transicion: apagado.fade, ...color }]] : [];
  planes.push([dato, { inicio: aHoraMin(editorHn.prender ? minutos - fade : minutos), dias, transicion: fade, ...color,
                       ...(editorHn.prender ? { duracion: apagado && !apagado.fade ? apagado.queda : 0 } : {}) }]);
  let hechos = 0;
  try {
    for (const [cual, cambios] of planes) {
      const bloque = horariosDeLuz[l.id].planes[cual];
      if (!bloque || bloque.error) throw new Error("No se pudieron leer los planes de esta luz: tocá «Leer de nuevo».");
      aplicarPlanes(l, await api(`/api/luces/${l.id}/planes/crear`, { dato: cual, huella: bloque.huella, cambios }));
      hechos += 1;
    }
  } catch (err) {
    if (hechos) {
      dialogoHn.close();
      mostrarProblemaPlan(l, "Quedó creado solo el apagado: borralo o volvé a crear el prendido", err);
      return;
    }
    if (err.datos && err.datos.volver) {
      dialogoHn.close();
      mostrarProblemaPlan(l, "No se pudo verificar el cambio", err);
      return;
    }
    if (err.estado === 409) leerHorariosDe(l);
    document.getElementById("hn-error").textContent = err.message +
      (err.estado === 409 ? " Cerrá y volvé a abrir el horario para ver cómo está ahora." : "");
    guardar.textContent = texto;
    guardar.disabled = err.estado === 409;
    return;
  }
  if (n !== null) {
    try {
      aplicarHorariosNube(l, await api(`/api/luces/${l.id}/horarios-nube/borrar`, { n, huella }));
    } catch (err) {
      dialogoHn.close();
      mostrarProblemaHn(l, "Quedaron los dos: el nuevo con fade y el de antes. Borrá el de antes", err);
      return;
    }
  }
  dialogoHn.close();
}

// ---------- la Magic Home en la misma ventana ----------
// Guardar es la confirmación. Los resguardos corren igual que antes, en silencio: el
// servidor relee y compara la huella, simula con flux_led y compara byte a byte los demás
// ("revisar"); recién si no hay bloqueos se escribe con la huella_plan de esa simulación
// (respaldo, copia de la lista y verificación). Solo se pregunta si la escritura corre o
// borra algo, o pisa un horario (sin lugar libre).

function abrirHorarioMagic(l, lugar) {
  const d = horariosDeLuz[l.id];
  if (!d || d.estado !== "ok") return;
  const nuevo = lugar === null;
  const actual = nuevo ? null : d.lugares[lugar - 1];
  if (!nuevo && (!actual || actual.estado === "vacio")) return;
  cerrarOpcionesPausa();
  modoHn("magic");
  const libres = d.lugares.filter((h) => h.estado === "vacio");
  const reemplazar = nuevo && !libres.length;
  // Un lugar desactivado con datos arranca con esos datos (si se entienden)
  const h = actual && actual.estado === "desactivado" && actual.detalle && actual.detalle.estado === "activo"
    ? actual.detalle : actual;
  let hora = h && h.hora;
  if (!hora) {
    const ahora = new Date(Date.now() + 60 * 60 * 1000); // dentro de una hora, en punto
    hora = `${dosCifras(ahora.getHours())}:00`;
  }
  let accion = "como_estaba";
  if (h && h.estado === "activo" && h.accion === "Apagar") accion = "apagar";
  else if (h && h.estado === "activo" && h.accion !== "Prender (como estaba)") accion = "color";
  Object.assign(editorHn, { luz: l, n: null, horario: actual, huella: d.huella, nuevo, reemplazar, accion,
                            conColor: accion === "color",
                            lugar: nuevo ? (libres.length ? libres[0].lugar : null) : lugar, editable: true,
                            dias: h && h.dias ? [...h.dias] : Array(7).fill(nuevo), original: null });
  const color = (h && h.color) || [255, 140, 40];
  const mayor = Math.max(...color) || 255;
  ponerColor(document.getElementById("hn-fila-color"), aHex(color.map((c) => Math.round(c * 255 / mayor))));
  document.getElementById("hn-brillo").value = h && h.color ? Math.max(1, Math.round(mayor * 100 / 255)) : 100;
  document.getElementById("hn-hora").value = hora.slice(0, 2);
  document.getElementById("hn-minuto").value = hora.slice(3, 5);
  for (const id of ["hn-hora", "hn-minuto"]) document.getElementById(id).disabled = false;
  document.getElementById("hn-titulo").textContent = `${nuevo ? "Nuevo horario" : "Horario"} · ${l.nombre}`;
  let ayuda = "";
  if (actual && actual.estado === "desactivado") ayuda = "Lo desactivó la app original: al guardar queda activo con lo que elijas.";
  else if (actual && actual.estado === "no-interpretado") ayuda = `No se pudo interpretar (${actual.motivo}): al guardar se reemplaza por lo que elijas.`;
  document.getElementById("hn-ayuda").textContent = ayuda;
  document.getElementById("hn-activo").innerHTML = "";
  if (reemplazar) {
    document.getElementById("hn-lugares").innerHTML = d.lugares.map((x) =>
      `<label class="opcion-reemplazo"><input type="radio" name="hn-reemplazo" value="${x.lugar}">
         <span>${htmlResumen(x)}</span></label>`).join("");
    document.getElementById("hn-lugar").hidden = false;
  }
  document.getElementById("hn-error").textContent = "";
  document.getElementById("hn-borrar").hidden = nuevo;
  const guardar = document.getElementById("hn-guardar");
  guardar.hidden = false;
  guardar.disabled = false;
  guardar.textContent = nuevo ? "Crear" : "Guardar";
  dibujarDiasHn();
  dibujarAccionHn();
  // Para no escribir si no se cambió nada (solo si se entendía lo que había)
  if (h && h.estado === "activo" && actual.estado === "activo" && !actual.pausa_id) {
    editorHn.original = JSON.stringify(horarioMagic());
  }
  dialogoHn.showModal();
}

function horarioMagic() {
  const [hora, minuto] = (horaHn() || "00:00").split(":").map(Number);
  const datos = { hora, minuto, dias: [...editorHn.dias], accion: editorHn.accion };
  if (editorHn.accion === "color") {
    datos.color = deHex(document.getElementById("hn-color").value);
    datos.brillo = Number(document.getElementById("hn-brillo").value);
  }
  return datos;
}

// ¿La escritura cambia algo además del lugar pedido? (corre lugares, borra vencidos o
// el horario nuevo cae en otro lugar)
function cambiaOtrosMagic(r, lugar) {
  if (r.borrados.length) return true;
  return r.filas.some((f) => f.lugar === lugar ? !/^(Nuevo|Sin cambios|Queda vacío)$/.test(f.nota)
                                                : queCambia(f, lugar).visible);
}

function htmlBloqueosMagic(r) {
  return `<div class="bloqueo" role="alert"><strong>No se escribió nada.</strong>` +
    r.bloqueos.map((b) => `<p>${b.lugar ? `Lugar ${b.lugar}` : "La luz"}` +
      `${b.horario ? ` (${esc(resumenHorario(b.horario))})` : ""}: ${esc(b.motivo)}.</p>`).join("") + "</div>";
}

// Muestra algo en la ventana en lugar de los botones: una confirmación (con "Confirmar")
// o un problema (solo "Cerrar" o "Volver")
function mostrarEnVentanaMagic(html, confirmar, textoCancelar = "Cancelar") {
  document.getElementById("hn-revision-cuerpo").innerHTML = html;
  const si = document.getElementById("hn-confirmar-cambio");
  si.hidden = !confirmar;
  si.disabled = false;
  if (confirmar) si.textContent = confirmar;
  document.getElementById("hn-cancelar-cambio").textContent = textoCancelar;
  document.getElementById("hn-botones").hidden = true;
  document.getElementById("hn-confirmar").hidden = true;
  document.getElementById("hn-revision").hidden = false;
  (confirmar ? si : document.getElementById("hn-cancelar-cambio")).focus();
}

function volverAEditarMagic() {
  editorHn.pendiente = null;
  document.getElementById("hn-revision").hidden = true;
  document.getElementById("hn-confirmar").hidden = true;
  document.getElementById("hn-botones").hidden = false;
  const guardar = document.getElementById("hn-guardar");
  guardar.disabled = false;
  guardar.textContent = editorHn.nuevo ? "Crear" : "Guardar";
  document.getElementById("hn-borrar").disabled = false;
}

function falloMagic(err) {
  const l = editorHn.luz;
  volverAEditarMagic();
  document.getElementById("hn-error").textContent = err.message +
    (err.estado === 409 ? " Cerrá y volvé a abrir el horario para ver cómo está ahora." : "");
  if (err.estado === 409) leerHorariosDe(l); // la tabla de atrás muestra lo nuevo
}

async function guardarMagic() {
  const l = editorHn.luz;
  const errorTexto = document.getElementById("hn-error");
  const problema = !horaHn() ? "La hora no es válida (de 00:00 a 23:59)."
    : !editorHn.dias.some(Boolean) ? "Elegí al menos un día."
    : editorHn.lugar === null ? "Elegí qué horario reemplazar." : "";
  if (problema) {
    errorTexto.textContent = problema;
    return;
  }
  const horario = horarioMagic();
  if (editorHn.original && JSON.stringify(horario) === editorHn.original) {
    dialogoHn.close(); // sin cambios: no se escribe nada
    return;
  }
  errorTexto.textContent = "";
  const guardar = document.getElementById("hn-guardar");
  guardar.disabled = true;
  guardar.textContent = editorHn.nuevo ? "Creando…" : "Guardando…";
  const lugar = editorHn.lugar;
  let r;
  try {
    r = await api(`/api/luces/${l.id}/horarios/revisar`, { lugar, huella: editorHn.huella, horario });
  } catch (err) {
    falloMagic(err);
    return;
  }
  const pendiente = { tipo: "guardar", lugar, horario, huellaPlan: r.huella_plan, revision: r };
  if (r.bloqueos.length || !r.huella_plan) {
    mostrarEnVentanaMagic(htmlBloqueosMagic(r) + (r.filas.length ? htmlCambios(r, false, lugar) : ""), null, "Volver");
    return;
  }
  const otros = cambiaOtrosMagic(r, lugar);
  if (!editorHn.reemplazar && !otros) {
    escribirMagic(pendiente, guardar, guardar.textContent);
    return;
  }
  // Algo más que lo pedido: "Antes → Después" corto y confirmación
  editorHn.pendiente = pendiente;
  const partes = [];
  if (editorHn.reemplazar) {
    partes.push(`<p class="cambio-pedido">Se pisa el lugar ${lugar}: ${htmlResumen(r.reemplazado)}
      <span aria-label="pasa a">→</span> <strong>${htmlResumen(r.nuevo)}</strong></p>`);
  }
  if (otros) {
    partes.push('<p class="ayuda-dialogo">Al escribir, la luz también corre o borra otros horarios:</p>' +
                htmlCambios(r, false, lugar));
  }
  mostrarEnVentanaMagic(partes.join(""), editorHn.reemplazar ? `Reemplazar el de las ${r.reemplazado.hora || "—"}` : "Confirmar");
}

async function pedirBorrarMagic() {
  const l = editorHn.luz, h = editorHn.horario;
  const boton = document.getElementById("hn-borrar");
  document.getElementById("hn-error").textContent = "";
  boton.disabled = true;
  let r;
  try {
    r = await api(`/api/luces/${l.id}/horarios/borrar/revisar`, { lugar: editorHn.lugar, huella: editorHn.huella });
  } catch (err) {
    falloMagic(err);
    return;
  }
  boton.disabled = false;
  if (r.bloqueos.length || !r.huella_plan) {
    mostrarEnVentanaMagic(htmlBloqueosMagic(r) + (r.filas.length ? htmlCambios(r, false, editorHn.lugar) : ""), null, "Volver");
    return;
  }
  editorHn.pendiente = { tipo: "borrar", lugar: editorHn.lugar, huellaPlan: r.huella_plan, revision: r };
  document.getElementById("hn-confirmar-texto").textContent =
    `¿Borrar el horario de las ${h.hora || "—"}? Se puede recuperar desde el respaldo, pero no desde acá.`;
  document.getElementById("hn-confirmar-cambios").innerHTML = cambiaOtrosMagic(r, editorHn.lugar)
    ? '<p class="ayuda-dialogo">Al borrarlo, la luz también corre o borra otros horarios:</p>' + htmlCambios(r, false, editorHn.lugar)
    : "";
  document.getElementById("hn-botones").hidden = true;
  document.getElementById("hn-confirmar").hidden = false;
  document.getElementById("hn-no-borrar").focus();
}

// Escribe lo revisado (respaldo, copia de la lista y verificación en el servidor). Si
// quedó como se esperaba, cierra la ventana; si no, lo dice ahí mismo.
async function escribirMagic(p, boton, textoTrabajando) {
  const l = editorHn.luz;
  const textoBoton = boton.textContent;
  boton.disabled = true;
  boton.textContent = textoTrabajando;
  const ruta = p.tipo === "borrar" ? "borrar" : "escribir";
  const datos = { lugar: p.lugar, huella: editorHn.huella, huella_plan: p.huellaPlan };
  if (p.tipo !== "borrar") datos.horario = p.horario;
  let r;
  try {
    r = await api(`/api/luces/${l.id}/horarios/${ruta}`, datos);
  } catch (err) {
    boton.textContent = textoBoton;
    boton.disabled = false;
    falloMagic(err); // no se escribió nada
    return;
  } finally {
    editorHn.pendiente = null;
  }
  boton.textContent = textoBoton;
  boton.disabled = false;
  const { ok, texto } = textoEscritura(r);
  const d = horariosDeLuz[l.id];
  if (r.lugares && d && d.estado === "ok") {
    Object.assign(d, datosHorarios(r)); // lo que se leyó después de escribir
    editorHn.huella = r.huella;
  }
  if (d) d.aviso = ok ? "" : texto;
  dibujarHorarios();
  if (ok) {
    dialogoHn.close();
    leerHorariosDe(l); // para que los interruptores queden con los datos de pausa
    return;
  }
  mostrarEnVentanaMagic(`<p class="bloqueo" role="status">${esc(texto)}</p>` +
                        htmlDespuesDeEscribir(r, p.revision, p.lugar), null, "Cerrar");
  editorHn.pendiente = { tipo: "cerrar" };
  if (!r.lugares) leerHorariosDe(l);
}

document.getElementById("hn-confirmar-cambio").addEventListener("click", (e) => {
  const p = editorHn.pendiente;
  if (p && p.tipo === "guardar") escribirMagic(p, e.currentTarget, editorHn.nuevo ? "Creando…" : "Guardando…");
});
document.getElementById("hn-cancelar-cambio").addEventListener("click", () => {
  if (editorHn.pendiente && editorHn.pendiente.tipo === "cerrar") {
    dialogoHn.close();
    return;
  }
  volverAEditarMagic();
});

function planDe(l, dato, n) {
  const d = horariosDeLuz[l.id];
  const bloque = d && d.estado === "ok" && d.planes ? d.planes[dato] : null;
  return bloque && !bloque.error ? { d, bloque, p: bloque.planes.find((x) => x.n === n) } : {};
}

function aplicarPlanes(l, r) {
  const d = horariosDeLuz[l.id];
  if (!d || d.estado !== "ok") return;
  d.planes = r.planes;
  d.planesAviso = r.planes_aviso || "";
  d.tonoEditable = Boolean(r.tono_editable);
  dibujarHorarios();
}

async function volverPlan(l, id) {
  try {
    aplicarPlanes(l, await api(`/api/luces/${l.id}/planes/volver`, { volver: id }));
  } catch (err) {
    mostrarProblema("No se pudo volver a como estaba", err.message);
    leerHorariosDe(l);
  }
}

function mostrarProblemaPlan(l, titulo, err) {
  const volver = err.datos && err.datos.volver;
  mostrarProblema(titulo, err.message, null, volver ? () => volverPlan(l, volver) : null,
                  "Volver a como estaba");
  if (err.estado === 409 || volver) leerHorariosDe(l); // se muestra cómo quedó
}

async function cambiarActivoPlan(l, dato, n, activo, solo) {
  let { d, bloque, p } = planDe(l, dato, n);
  if (!p || d.ocupado) return;
  d.opciones = null;
  d.ocupado = clavePlan(dato, n);
  dibujarHorarios();
  let r;
  try {
    r = await api(`/api/luces/${l.id}/planes/activo`,
                  { dato, n, huella: bloque.huella, activo, solo_esta_vez: solo });
  } catch (err) {
    d = horariosDeLuz[l.id];
    d.ocupado = null;
    dibujarHorarios();
    mostrarProblemaPlan(l, activo ? "No se pudo prender" : "No se pudo apagar", err);
    return;
  }
  horariosDeLuz[l.id].ocupado = null;
  aplicarPlanes(l, r);
  if (r.nota) mostrarProblema(activo ? "Se prendió, pero…" : "Se apagó, pero…", r.nota);
}

function preguntarSoloEstaVez(l, dato, n) {
  const { d, p } = planDe(l, dato, n);
  if (!p || d.ocupado) return;
  if (!p.dias) { // de una sola vez: no hay "próximo" que saltear
    cambiarActivoPlan(l, dato, n, false, false);
    return;
  }
  cerrarOpcionesPausa(false);
  d.opciones = clavePlan(dato, n);
  dibujarHorarios();
  const si = document.querySelector(`[data-horarios="${l.id}"] .pregunta-plan [data-solo="1"]`);
  if (si) si.focus();
}

function luzDeElemento(el) {
  const id = Number(el.closest("[data-horarios]").dataset.horarios);
  return luces.find((x) => x.id === id);
}

document.getElementById("horarios").addEventListener("click", (e) => {
  if (e.target.closest("[data-accion=\"mh-nuevo\"]")) {
    const l = luzDeElemento(e.target);
    if (l) abrirHorarioMagic(l, null);
    return;
  }
  const filaMh = e.target.closest("tr[data-horario-magic]");
  if (filaMh) {
    // Los botones de la fila (interruptor, "¿Solo esta vez?") los atiende su propio código
    if (e.target.closest("[data-accion], .interruptor-fila, .opciones-pausa, .estado-pausa")) return;
    abrirFila(filaMh);
    return;
  }
  if (e.target.closest("[data-accion=\"hn-nuevo\"]")) {
    const l = luzDeElemento(e.target);
    if (l) abrirHorarioNube(l, null);
    return;
  }
  const filaHn = e.target.closest("tr[data-horario-nube]");
  if (filaHn) {
    const l = luzDeElemento(filaHn);
    if (!l) return;
    const n = Number(filaHn.dataset.n);
    const boton = e.target.closest("[data-accion]");
    if (boton) {
      if (boton.disabled) return;
      if (boton.dataset.accion === "hn-apagar") preguntarSoloEstaVezHn(l, n);
      else if (boton.dataset.accion === "hn-prender") cambiarActivoHn(l, n, true, false);
      else if (boton.dataset.accion === "hn-apagar-como") cambiarActivoHn(l, n, false, boton.dataset.solo === "1");
      else if (boton.dataset.accion === "hn-cancelar") cerrarOpcionesPausa();
      return;
    }
    if (e.target.closest(".interruptor-fila, .opciones-pausa, .estado-pausa")) return;
    abrirFila(filaHn);
    return;
  }
  const fila = e.target.closest("tr[data-plan]");
  if (!fila) return;
  const l = luzDeElemento(fila);
  if (!l) return;
  const dato = fila.dataset.dato, n = Number(fila.dataset.n);
  const boton = e.target.closest("[data-accion]");
  if (boton) {
    if (boton.disabled) return;
    if (boton.dataset.accion === "plan-apagar") preguntarSoloEstaVez(l, dato, n);
    else if (boton.dataset.accion === "plan-prender") cambiarActivoPlan(l, dato, n, true, false);
    else if (boton.dataset.accion === "plan-apagar-como") cambiarActivoPlan(l, dato, n, false, boton.dataset.solo === "1");
    else if (boton.dataset.accion === "plan-cancelar") cerrarOpcionesPausa();
    return;
  }
  // Un toque cerca del interruptor no abre la ventana
  if (e.target.closest(".interruptor-fila, .opciones-pausa, .estado-pausa")) return;
  abrirFila(fila);
});

document.getElementById("horarios").addEventListener("keydown", (e) => {
  const filaMh = e.target.matches && e.target.matches("tr[data-horario-magic]") ? e.target : null;
  if (filaMh && (e.key === "Enter" || e.key === " ")) {
    e.preventDefault();
    const l = luzDeElemento(filaMh);
    if (l) abrirHorarioMagic(l, Number(filaMh.dataset.lugar));
    return;
  }
  const filaHn = e.target.matches && e.target.matches("tr[data-horario-nube]") ? e.target : null;
  if (filaHn && (e.key === "Enter" || e.key === " ")) {
    e.preventDefault();
    const l = luzDeElemento(filaHn);
    if (l) abrirHorarioNube(l, Number(filaHn.dataset.n));
    return;
  }
  const fila = e.target.matches && e.target.matches("tr[data-plan]") ? e.target : null;
  if (!fila || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault();
  const l = luzDeElemento(fila);
  if (l) abrirPlan(l, fila.dataset.dato, Number(fila.dataset.n));
});

const dialogoPlan = document.getElementById("dialogo-plan");
const editorPlan = { luz: null, dato: "", n: 0, plan: null, huella: "", dias: [], editable: false };
const dosCifras = (x) => String(x).padStart(2, "0");
const aHoraMin = (m) => `${dosCifras(Math.floor((((m % 1440) + 1440) % 1440) / 60))}:${dosCifras((((m % 1440) + 1440) % 1440) % 60)}`;
const minutosDe = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));

function dibujarDiasPlan() {
  document.getElementById("p-dias").innerHTML = editorPlan.dias.map((on, k) =>
    `<button type="button" class="dia-boton" data-dia="${k}" aria-pressed="${on}" title="${NOMBRES_DIAS[k]}"
             aria-label="${NOMBRES_DIAS[k]}" ${editorPlan.editable ? "" : "disabled"}>${LETRAS_DIAS[k]}</button>`).join("");
}

function abrirPlan(l, dato, n) {
  const { d, bloque, p } = planDe(l, dato, n);
  if (!p) return;
  cerrarOpcionesPausa();
  const desp = dato === "despertar";
  // Una sola vez, estado desconocido o valores raros: todo se edita en SmartLife.
  // Modo blanco: horario, días y transición sí; el color no.
  const motivo = p.solo_smartlife;
  Object.assign(editorPlan, { luz: l, dato, n, plan: p, huella: bloque.huella, // lo que se ve ahora
                              dias: p.dias ? [...p.dias] : Array(7).fill(false),
                              editable: !motivo || motivo === "modo blanco" });
  document.getElementById("plan-titulo").textContent = `${desp ? "Prender" : "Apagar"} con fade · ${l.nombre}`;
  document.getElementById("plan-ayuda").textContent = editorPlan.editable ? ""
    : `Este plan se edita en SmartLife (${motivo}).`;
  document.getElementById("p-hora").value = p.inicio.slice(0, 2);
  document.getElementById("p-minuto").value = p.inicio.slice(3, 5);
  // Los límites abarcan el valor actual: un control nunca recorta (ni cambia) lo que no se tocó
  document.getElementById("p-transicion").max = Math.max(120, p.transicion);
  document.getElementById("p-duracion").max = Math.max(120, p.duracion || 0);
  document.getElementById("p-transicion").value = p.transicion;
  document.getElementById("p-trans-etiqueta").textContent = desp ? "Prende en" : "Se apaga en";
  document.getElementById("p-fila-duracion").hidden = !desp;
  document.getElementById("p-duracion").value = p.duracion || 0;
  const conColor = Boolean(p.color);
  document.getElementById("p-color").hidden = !conColor;
  document.getElementById("p-color-smartlife").hidden = conColor;
  document.getElementById("p-color-smartlife").textContent =
    `Color: editar en SmartLife${motivo ? ` (${motivo})` : ""}.`;
  if (conColor) {
    document.getElementById("p-tono").value = p.color.tono;
    document.getElementById("p-saturacion").value = p.color.saturacion;
    document.getElementById("p-valor").min = Math.min(1, p.color.valor);
    document.getElementById("p-valor").value = p.color.valor;
  }
  const tonoEditable = Boolean(d.tonoEditable) && editorPlan.editable;
  document.getElementById("p-tono").disabled = !tonoEditable;
  document.getElementById("p-tono-ayuda").hidden = tonoEditable;
  for (const id of ["p-hora", "p-minuto", "p-transicion", "p-duracion", "p-saturacion", "p-valor"]) {
    document.getElementById(id).disabled = !editorPlan.editable;
  }
  document.getElementById("plan-error").textContent = "";
  const guardar = document.getElementById("plan-guardar");
  guardar.hidden = !editorPlan.editable;
  guardar.disabled = false;
  guardar.textContent = "Guardar";
  document.getElementById("p-mas").open = false;
  document.getElementById("plan-borrar").disabled = false;
  dibujarDiasPlan();
  actualizarPlan();
  dialogoPlan.showModal();
}

// Inicio, transición y duración de la ventana → minutos (null si la hora no es válida)
function tiemposPlan() {
  const h = Number(document.getElementById("p-hora").value);
  const m = Number(document.getElementById("p-minuto").value);
  if (!Number.isInteger(h) || !Number.isInteger(m) || h < 0 || h > 23 || m < 0 || m > 59 ||
      document.getElementById("p-hora").value === "" || document.getElementById("p-minuto").value === "") return null;
  const inicio = h * 60 + m;
  const trans = Number(document.getElementById("p-transicion").value);
  const dur = editorPlan.dato === "despertar" ? Number(document.getElementById("p-duracion").value) : 0;
  return { inicio, trans, dur, pico: inicio + trans, fin: inicio + trans + dur };
}

function actualizarPlan() {
  const desp = editorPlan.dato === "despertar";
  const trans = Number(document.getElementById("p-transicion").value);
  const dur = Number(document.getElementById("p-duracion").value);
  document.getElementById("p-transicion-valor").textContent = textoMinutos(trans);
  document.getElementById("p-duracion-valor").textContent = dur ? textoMinutos(dur) : "Siempre";
  const t = tiemposPlan();
  let texto = "";
  if (t) {
    texto = desp
      ? `Prende ${aHoraMin(t.inicio)} → ${aHoraMin(t.pico)}${dur ? ` · se apaga ${aHoraMin(t.fin)}` : ""}`
      : `Se apaga ${aHoraMin(t.inicio)} → ${aHoraMin(t.fin)}`;
  }
  document.getElementById("p-fin").textContent = texto;
  document.getElementById("p-mas-resumen").textContent = `Fade ${textoMinutos(trans)}`;
  if (editorPlan.plan && editorPlan.plan.color) {
    const tono = Number(document.getElementById("p-tono").value);
    const sat = Number(document.getElementById("p-saturacion").value);
    const valor = Number(document.getElementById("p-valor").value);
    document.getElementById("p-valor-valor").textContent = valor + " %";
    document.getElementById("p-saturacion").style.setProperty("--tono-puro", `rgb(${deTonoSat(tono, 100)})`);
    document.getElementById("p-mas-resumen").innerHTML = `Fade ${textoMinutos(trans)} ` + htmlResumenColor(hsvARgb(tono, sat, 100), valor);
  }
}

// Solo lo que cambió respecto de lo que se abrió
function cambiosPlan() {
  const p = editorPlan.plan, c = {}, t = tiemposPlan();
  const inicio = t ? aHoraMin(t.inicio) : null;
  if (inicio !== p.inicio) c.inicio = inicio;
  if (p.dias && editorPlan.dias.some((on, k) => on !== p.dias[k])) c.dias = [...editorPlan.dias];
  if (t && t.trans !== p.transicion) c.transicion = t.trans;
  if (editorPlan.dato === "despertar" && t && t.dur !== p.duracion) c.duracion = t.dur;
  if (p.color) {
    const sat = Number(document.getElementById("p-saturacion").value);
    const valor = Number(document.getElementById("p-valor").value);
    const tono = Number(document.getElementById("p-tono").value);
    if (sat !== p.color.saturacion) c.saturacion = sat;
    if (valor !== p.color.valor) c.valor = valor;
    if (!document.getElementById("p-tono").disabled && tono !== p.color.tono) c.tono = tono;
  }
  return c;
}

// Lo mismo que controla el servidor, para avisar antes de mandar
function problemaPlan() {
  const t = tiemposPlan();
  if (!t) return "La hora de inicio no es válida (de 00:00 a 23:59).";
  if (!editorPlan.dias.some(Boolean)) return "Elegí al menos un día.";
  if (t.fin >= 1440) return `El plan tiene que terminar dentro del día: así terminaría a las ${aHoraMin(t.fin)} del día siguiente.`;
  return "";
}

document.getElementById("p-dias").addEventListener("click", (e) => {
  const b = e.target.closest("[data-dia]");
  if (!b || !editorPlan.editable) return;
  const k = Number(b.dataset.dia);
  editorPlan.dias[k] = !editorPlan.dias[k];
  dibujarDiasPlan();
  document.getElementById("plan-error").textContent = "";
});
document.getElementById("form-plan").addEventListener("input", () => {
  actualizarPlan();
  document.getElementById("plan-error").textContent = "";
});
document.getElementById("plan-cerrar").addEventListener("click", () => dialogoPlan.close());
document.getElementById("plan-borrar").addEventListener("click", async (e) => {
  const { luz: l, dato, n, huella, plan: p } = editorPlan, boton = e.currentTarget;
  if (!confirm(`¿Borrar el horario con fade de ${p.inicio} a ${p.fin}? No se puede deshacer.`)) return;
  boton.disabled = true;
  try {
    const r = await api(`/api/luces/${l.id}/planes/borrar`, { dato, n, huella });
    dialogoPlan.close();
    aplicarPlanes(l, r);
  } catch (err) {
    if (err.datos && err.datos.volver) {
      dialogoPlan.close();
      mostrarProblemaPlan(l, "No se pudo verificar el borrado", err);
      return;
    }
    if (err.estado === 409) leerHorariosDe(l);
    document.getElementById("plan-error").textContent = err.message +
      (err.estado === 409 ? " Cerrá y volvé a abrir el plan para ver cómo está ahora." : "");
    boton.disabled = err.estado === 409;
  }
});

// Guardar es la confirmación: los resguardos corren en el servidor
document.getElementById("form-plan").addEventListener("submit", async (e) => {
  e.preventDefault();
  const l = editorPlan.luz, cambios = cambiosPlan();
  const errorTexto = document.getElementById("plan-error");
  if (!Object.keys(cambios).length) {
    dialogoPlan.close(); // sin cambios: no se escribe nada
    return;
  }
  const problema = problemaPlan();
  if (problema) {
    errorTexto.textContent = problema;
    return;
  }
  const guardar = document.getElementById("plan-guardar");
  guardar.disabled = true;
  guardar.textContent = "Guardando…";
  let r;
  try {
    r = await api(`/api/luces/${l.id}/planes/guardar`,
                  { dato: editorPlan.dato, n: editorPlan.n, huella: editorPlan.huella, cambios });
  } catch (err) {
    guardar.textContent = "Guardar";
    if (err.estado === 409) {
      // Cambió desde que se abrió la ventana: no se escribió nada
      errorTexto.textContent = err.message + " Cerrá y volvé a abrir el plan para ver cómo está ahora.";
      leerHorariosDe(l);
      return;
    }
    if (err.datos && err.datos.volver) {
      dialogoPlan.close();
      mostrarProblemaPlan(l, "No se pudo verificar el cambio", err);
      return;
    }
    errorTexto.textContent = err.message;
    guardar.disabled = false;
    return;
  }
  dialogoPlan.close();
  aplicarPlanes(l, r);
  if (r.nota) mostrarProblema("Se guardó, pero…", r.nota);
});

// Bloqueos que frenan una escritura (los usa el diálogo de pausa)
function htmlBloqueos(bloqueos, titulo) {
  if (!bloqueos.length) return "";
  return `<div class="bloqueo" role="alert"><strong>${esc(titulo)}</strong>` +
    bloqueos.map((b) => {
      const bytes = (b.bytes || []).map((x) =>
        `<li>Byte ${x.byte} (${esc(x.nombre)}): ${esc(x.antes)} → ${esc(x.despues)}</li>`).join("");
      return `<p>${b.lugar ? `Lugar ${b.lugar}` : "La luz"}${b.horario ? ` (${esc(resumenHorario(b.horario))})` : ""}: ` +
             `${esc(b.motivo)}.</p>${bytes ? `<ul>${bytes}</ul>` : ""}`;
    }).join("") + "</div>";
}

// ---------- restaurar desde un respaldo (guardado y desactivado) ----------
// Se sacó de la pantalla: va a ir en un menú de configuración (ver SPEC.md). La lógica
// sigue entera (respaldos.py, rutas /respaldos y los respaldos automáticos antes de
// cada escritura). Para reconectarlo:
//   1. en index.html, sacar el diálogo de dentro de <template id="restaurar-guardado">;
//   2. llamar a conectarRestaurar() en iniciar();
//   3. volver a poner un botón con data-accion="restaurar" y, en el clic de #horarios,
//      la rama que llama a abrirRestaurar(l) (hay que devolverla desde esta función).

function conectarRestaurar() {
  const dialogoRestaurar = document.getElementById("dialogo-restaurar");
  const restaurar = { luz: null, revisado: null };

  // "editar lugar 5" → antes de «editar lugar 5»; "antes de restaurar" queda igual
  function textoMotivo(m) {
    return m.startsWith("antes de ") ? m : `antes de «${m}»`;
  }

  function htmlRespaldo(r) {
    if (r.problema) {
      return `<div class="respaldo-item danado"><strong>${esc(r.nombre)}</strong>
        <span>No se puede usar: ${esc(r.problema)}.</span></div>`;
    }
    const lugares = r.lugares.map((h) => `<li>${h.lugar}: ${htmlResumen(h)}</li>`).join("");
    return `<button type="button" class="respaldo-item" data-respaldo="${esc(r.nombre)}">
        <strong>${esc(r.fecha || r.nombre)}</strong> <span class="tenue">· ${esc(textoMotivo(r.motivo))}</span>
        <ul class="respaldo-lugares">${lugares}</ul>
      </button>`;
  }

  async function cargarRespaldos() {
    const l = restaurar.luz;
    const lista = document.getElementById("restaurar-lista");
    const total = document.getElementById("restaurar-total");
    lista.innerHTML = '<p class="aviso">Buscando respaldos…</p>';
    total.textContent = "";
    try {
      const r = await api(`/api/luces/${l.id}/respaldos`);
      if (!r.total) {
        lista.innerHTML = '<p class="aviso">Esta luz todavía no tiene respaldos.</p>';
        return;
      }
      total.textContent = r.total > r.respaldos.length
        ? `Se muestran los ${r.respaldos.length} más recientes de ${r.total} respaldos de esta luz.`
        : `${r.total === 1 ? "1 respaldo" : `${r.total} respaldos`} de esta luz.`;
      lista.innerHTML = r.respaldos.map(htmlRespaldo).join("");
    } catch (err) {
      lista.innerHTML = "";
      document.getElementById("restaurar-error").textContent = err.message;
    }
  }

  function abrirRestaurar(l) {
    restaurar.luz = l;
    restaurar.revisado = null;
    document.getElementById("restaurar-titulo").textContent = `Restaurar desde un respaldo · ${l.nombre}`;
    document.getElementById("restaurar-error").textContent = "";
    document.getElementById("restaurar-resultado").innerHTML = "";
    dialogoRestaurar.showModal();
    cargarRespaldos();
  }

  function htmlRevisionRestaurar(r) {
    const partes = [`<h4>Respaldo del ${esc(r.fecha)}</h4>`];
    partes.push(htmlBloqueos(r.bloqueos, "No se podría restaurar."));
    if (r.filas.length) partes.push(htmlCambios(r, true, 0));
    if (!r.bloqueos.length && r.huella_plan) {
      const nada = r.filas.every((f) => f.nota === "Sin cambios") && !r.borrados.length;
      partes.push(`<div class="confirmar-escritura">
        ${nada ? '<p class="nota-simulacion">La luz ya está como en este respaldo.</p>' : ""}
        <p class="aviso-restaurar"><strong>Se va a volver a todo como estaba la luz el ${esc(r.fecha)}</strong>,
          ${esc(textoMotivo(r.motivo))}${r.borrados.length ? " (salvo lo que figura como «No vuelve»)" : ""}.
          Cualquier cambio en los horarios hecho después de ese respaldo se pierde.</p>
        <p class="nota-simulacion">Todavía no se mandó nada a la luz. Antes de restaurar se guarda un respaldo
          de cómo está ahora (así también se puede deshacer) y después se vuelve a leer para verificar.</p>
        <button type="button" class="boton principal" data-accion="confirmar-restaurar">
          Restaurar el respaldo del ${esc(r.fecha)} (${esc(textoMotivo(r.motivo))})</button>
      </div>`);
    } else {
      partes.push('<p class="nota-simulacion">No se mandó nada a la luz.</p>');
    }
    return partes.join("");
  }

  document.getElementById("restaurar-lista").addEventListener("click", async (e) => {
    const item = e.target.closest("[data-respaldo]");
    if (!item) return;
    const l = restaurar.luz;
    const d = horariosDeLuz[l.id];
    const resultado = document.getElementById("restaurar-resultado");
    restaurar.revisado = null; // otro respaldo: hay que revisar de nuevo
    document.getElementById("restaurar-error").textContent = "";
    for (const b of document.querySelectorAll("#restaurar-lista [data-respaldo]")) {
      b.classList.toggle("elegido", b === item);
    }
    resultado.innerHTML = '<p class="aviso">Leyendo la luz y simulando…</p>';
    const nombre = item.dataset.respaldo;
    try {
      const r = await api(`/api/luces/${l.id}/respaldos/revisar`, { nombre, huella: d ? d.huella : "" });
      if (!item.classList.contains("elegido")) return; // mientras tanto eligió otro
      restaurar.revisado = { nombre, huella: d.huella, huellaPlan: r.huella_plan, revision: r };
      resultado.innerHTML = htmlRevisionRestaurar(r);
      resultado.scrollIntoView({ block: "nearest" });
    } catch (err) {
      resultado.innerHTML = "";
      document.getElementById("restaurar-error").textContent = err.message;
      if (err.estado === 409) leerHorariosDe(l);
    }
  });

  document.getElementById("restaurar-resultado").addEventListener("click", async (e) => {
    const boton = e.target.closest('[data-accion="confirmar-restaurar"]');
    if (!boton || !restaurar.revisado) return;
    const l = restaurar.luz;
    const revisado = restaurar.revisado;
    restaurar.revisado = null;
    boton.disabled = true;
    boton.textContent = "Restaurando…";
    const resultado = document.getElementById("restaurar-resultado");
    let r;
    try {
      r = await api(`/api/luces/${l.id}/respaldos/restaurar`, {
        nombre: revisado.nombre, huella: revisado.huella, huella_plan: revisado.huellaPlan,
      });
    } catch (err) {
      resultado.innerHTML = "";
      document.getElementById("restaurar-error").textContent = err.message;
      if (err.estado === 409) leerHorariosDe(l);
      return;
    }
    const { ok, texto } = textoEscritura(r);
    const d = horariosDeLuz[l.id];
    if (r.lugares && d) {
      Object.assign(d, datosHorarios(r));
    }
    if (d) d.aviso = texto;
    dibujarHorarios();
    resultado.innerHTML = `<p class="${ok ? "escritura-ok" : "bloqueo"}" role="status">${esc(texto)}</p>` +
      htmlDespuesDeEscribir(r, revisado.revision, 0);
    if (!r.lugares) leerHorariosDe(l);
    cargarRespaldos(); // aparece el respaldo de cómo estaba antes de restaurar
  });

  document.getElementById("restaurar-cerrar").addEventListener("click", () => dialogoRestaurar.close());

  document.getElementById("restaurar-resultado").addEventListener("click", alternarVerTodos);

  return abrirRestaurar;
}

// ---------- arranque ----------

// "Solo esta vez" que venció con la app cerrada: se avisa al abrir y se pide el OK
// ---------- comedero ----------
// Va por la nube. Dar de comer pide confirmar y se manda una sola vez: si no se sabe si
// sirvió, lo dice y no lo repite.

const PORCIONES_MAX = 12;
const comedero = { datos: null, porciones: 1, ocupado: "", nota: "", mal: false, leido: 0 };
const dialogoComedero = document.getElementById("dialogo-comedero");
const elCom = (id) => document.getElementById("comedero-" + id);
const textoPorciones = (n) => `${n} ${n === 1 ? "porción" : "porciones"}`;

function textoCuando(ms) {
  const f = new Date(ms), dia = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const hace = Math.round((dia(new Date()) - dia(f)) / 86400000), hora = `${dosCifras(f.getHours())}:${dosCifras(f.getMinutes())}`;
  return `${hace === 0 ? "hoy" : hace === 1 ? "ayer" : `el ${f.getDate()}/${f.getMonth() + 1}`} a las ${hora}`;
}

// Cerrada dice solo el nombre, y algo más nada más si está pasando algo
function dibujarComedero() {
  const d = comedero.datos, ocupado = Boolean(comedero.ocupado);
  const avisos = d ? [...d.avisos] : [];
  if (comidas.lista && !comidas.lista.some((c) => (c.activo && !c.vencido) || (c.pausa && !c.pausa.motivo))) {
    avisos.push("No hay ninguna comida activa: el comedero no va a servir solo.");
  }
  const importa = comidas.avisos.length > 0 || avisos.some((t) => !/batería/.test(t));
  const [texto, mal] = ocupado ? [comedero.ocupado, false] : comedero.nota ? [comedero.nota, comedero.mal]
    : !d ? ["", false] : !d.conectado ? ["Sin conexión", true] : d.sirviendo ? ["Sirviendo…", false] : importa ? ["Hay un aviso", true] : ["", false];
  elCom("nombre").textContent = d ? d.nombre : "Comedero";
  elCom("estado").textContent = texto;
  elCom("estado").classList.toggle("est-error", mal);
  elCom("ultima").textContent = d && d.ultima ? `Comió ${textoCuando(d.ultima.cuando)} (${textoPorciones(d.ultima.porciones)})` : "No se sabe cuándo comió";
  elCom("bateria").textContent = d && d.bateria !== null ? `Batería ${d.bateria} %` : "";
  elCom("bateria").classList.toggle("est-error", Boolean(d && d.avisos.some((t) => /batería/.test(t))));
  elCom("avisos").innerHTML = [...avisos.filter((t) => !/poca batería/.test(t)), ...comidas.avisos].map((t) => `<p>${esc(t)}</p>`).join("") +
    (comidas.avisos.length ? '<button type="button" class="boton chico" id="comidas-enterado">Entendido</button>' : "");
  elCom("dar").disabled = ocupado || !d || !d.conectado || d.sirviendo;
  elCom("caja").classList.toggle("sin-respuesta", Boolean(d && !d.conectado));
  elCom("caja").classList.toggle("se-toca", !elCom("dar").disabled);
}

function dibujarPorciones() {
  document.getElementById("porciones").textContent = textoPorciones(comedero.porciones);
  document.getElementById("porciones-menos").disabled = comedero.porciones <= 1;
  document.getElementById("porciones-mas").disabled = comedero.porciones >= PORCIONES_MAX;
}

function preguntarPorciones() {
  if (elCom("dar").disabled || dialogoComedero.open) return;
  comedero.porciones = 1;
  dibujarPorciones();
  dialogoComedero.showModal();
}

// Solo lee. Sin comedero en la cuenta (o sin claves de la nube), la sección no aparece
async function leerComedero(callada = false) {
  if (comedero.ocupado || comedero.leyendo) return;
  comedero.leyendo = true;
  if (!callada) comedero.ocupado = "Consultando…";
  dibujarComedero();
  try {
    comedero.datos = (await api("/api/comedero")).comedero;
    Object.assign(comedero, { nota: "", mal: false });
    elCom("caja").hidden = !comedero.datos;
  } catch (e) {
    Object.assign(comedero, { nota: "No se pudo leer", mal: true });
    elCom("caja").hidden = false;
  }
  comedero.leyendo = false;
  if (callada && comedero.ocupado) return; // empezó a servir mientras tanto
  Object.assign(comedero, { ocupado: "", leido: Date.now() });
  dibujarComedero();
  if (comedero.datos) leerComidas();
}

async function darDeComer() {
  if (comedero.ocupado) return;
  const n = comedero.porciones;
  // En la cajita, dos palabras; si algo salió mal, el detalle va en una ventana
  const fin = (nota, titulo = "", detalle = "") => {
    Object.assign(comedero, { ocupado: "", nota, mal: Boolean(titulo) });
    dibujarComedero();
    if (titulo) mostrarProblema(titulo, detalle);
    else setTimeout(() => {
      if (comedero.nota !== nota) return;
      comedero.nota = "";
      dibujarComedero();
    }, 8000);
  };
  Object.assign(comedero, { ocupado: "Sirviendo…", nota: "", mal: false });
  dibujarComedero();
  let antes;
  try {
    antes = (await api("/api/comedero/dar", { porciones: n })).antes;
  } catch (e) {
    if (e.estado === 409 || e.estado === 400) fin("No se sirvió", "No se le dio de comer", e.message.replace(/^No se le dio de comer\. /, ""));
    else fin("Mirá el plato", "No se sabe si sirvió", e.estado ? e.message : "Se cortó la conexión con la app. Mirá el plato antes de darle de nuevo.");
    return;
  }
  // La orden salió: se mira hasta que el comedero lo confirme (solo lee)
  const vieja = antes.ultima ? antes.ultima.cuando : 0;
  let empezo = false;
  for (let k = 0; k < 12; k++) {
    await new Promise((r) => setTimeout(r, 2500));
    try {
      const d = (await api("/api/comedero")).comedero;
      if (!d) continue;
      comedero.datos = d;
      dibujarComedero();
      if (d.sirviendo) empezo = true;
      else if (empezo || (d.ultima && d.ultima.cuando > vieja)) {
        if (d.avisos.some((a) => /trab|terminó/.test(a))) fin("Mirá el plato", "Terminó, pero hay un aviso", d.avisos.join(" "));
        else fin(`Sirvió ${textoPorciones(n)}`);
        return;
      }
    } catch { /* se vuelve a mirar */ }
  }
  fin("Mirá el plato", "El comedero no confirmó", "La orden salió, pero no se sabe si sirvió. Mirá el plato antes de darle de nuevo.");
}

for (const [id, suma] of [["porciones-menos", -1], ["porciones-mas", 1]]) {
  document.getElementById(id).addEventListener("click", () => {
    comedero.porciones = Math.max(1, Math.min(PORCIONES_MAX, comedero.porciones + suma));
    dibujarPorciones();
  });
}
// Tocar la cajita pregunta cuántas; la flechita muestra la última comida y la batería; mantenerla
// apretada (o clic derecho) abre las comidas programadas: ver edicionDe
elCom("caja").addEventListener("click", (e) => {
  if (!e.target.closest(".flecha, .desplegable")) preguntarPorciones();
});
elCom("flecha").innerHTML = ICONO_FLECHA;
elCom("flecha").addEventListener("click", () => {
  const abrir = elCom("flecha").getAttribute("aria-expanded") !== "true";
  elCom("flecha").setAttribute("aria-expanded", String(abrir));
  elCom("mas").classList.toggle("abierta", abrir);
  elCom("mas").inert = !abrir;
  if (abrir && Date.now() - comedero.leido > 60000) leerComedero();
});
const dialogoComidas = document.getElementById("dialogo-comidas");
function abrirComidas() {
  comidas.pregunta = null;
  dibujarComidas();
  dialogoComidas.showModal();
  if (comidas.ocupada === null) leerComidas();
}
elCom("comidas").addEventListener("click", abrirComidas);
document.getElementById("comidas-cerrar").addEventListener("click", () => dialogoComidas.close());
elCom("no").addEventListener("click", () => dialogoComedero.close());
document.getElementById("form-comedero").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!dialogoComedero.open) return;
  dialogoComedero.close();
  darDeComer();
});
elCom("avisos").addEventListener("click", async (e) => {
  if (!e.target.closest("#comidas-enterado")) return;
  try {
    await api("/api/comedero/comidas/enterado", {});
    comidas.avisos = [];
    dibujarComedero();
  } catch { /* sigue a la vista */ }
});
// Al volver a la app después de un rato, se actualiza
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && comedero.datos && !dialogoComedero.open && !dialogoComida.open && Date.now() - comedero.leido > 5 * 60000) leerComedero();
});

// ---- comidas programadas (horarios de la nube). Los resguardos corren en el servidor

const ICONO_PLATO = svgIcono('<path d="M3.5 12h17l-2 7.5h-13z"/><path d="M7 8.6h.01M12 6.6h.01M17 8.6h.01"/>');
elCom("dar").innerHTML = ICONO_PLATO;
const comidas = { lista: null, huella: null, puedeCrear: false, ocupada: null, pregunta: null, avisos: [], error: "", version: 0, reloj: 0 };
const editorComida = { c: null, dias: [], porciones: 1 };
const dialogoComida = document.getElementById("dialogo-comida");
const elComida = (id) => document.getElementById("comida-" + id);
const comidasActivas = () => (comidas.lista || []).filter((c) => c.activo && !c.vencido);

function aplicarComidas(r) {
  Object.assign(comidas, { lista: r.comidas, huella: r.huella, puedeCrear: r.puede_crear, avisos: r.avisos, ocupada: null, pregunta: null, error: "" });
  comidas.version += 1;
  dibujarComidas();
  dibujarComedero();
  // Cuando le toca volver a una apagada «solo esta vez», se relee para mostrarlo
  clearTimeout(comidas.reloj);
  const faltan = r.comidas.filter((c) => c.pausa && !c.pausa.motivo).map((c) => c.pausa.falta);
  if (faltan.length) comidas.reloj = setTimeout(leerComidas, (Math.min(...faltan) + 45) * 1000);
}

async function leerComidas() {
  const version = ++comidas.version;
  try {
    const r = await api("/api/comedero/comidas");
    if (version === comidas.version && comidas.ocupada === null) aplicarComidas(r);
  } catch (e) {
    if (version !== comidas.version) return;
    comidas.error = e.message;
    dibujarComidas();
  }
}

function dibujarComidas() {
  const lista = comidas.lista || [], ocupado = comidas.ocupada !== null;
  document.getElementById("comidas-aviso").textContent = comidas.error ||
    (comidas.lista ? "" : "Leyendo…");
  elComida("nueva").disabled = ocupado || !comidas.puedeCrear;
  elComida("nueva").title = comidas.puedeCrear ? "" : "Creá la primera en SmartLife";
  document.getElementById("comidas-lista").innerHTML = !lista.length ? "" : `<table class="tabla-horarios tabla-tuya tabla-planes">
    <thead><tr><th>Hora</th><th>Días</th><th>Activa</th></tr></thead><tbody>${lista.map((c) => {
    const hora = esc(c.hora || "—"), activa = c.activo && !c.vencido;
    return `<tr class="fila-plan${activa ? "" : " apagado"}" data-n="${c.n}" tabindex="0" aria-label="Comida de las ${hora}: ver y editar">
      <td class="hora">${hora} <span class="tenue">${c.porciones ? textoPorciones(c.porciones) : esc(c.motivo)}</span></td>
      <td>${c.dias || c.fecha ? htmlDias(c) : "—"}${!c.pausa ? "" : `<span class="estado-pausa">Apagada solo esta vez · ${
        c.pausa.motivo ? `no vuelve sola: ${esc(c.pausa.motivo)}` : `vuelve ${esc(c.pausa.vuelve)}`}</span>`}</td>
      <td>${comidas.ocupada === c.n ? htmlTrabajando("") : `<button type="button" role="switch" class="icono boton-activo${activa ? " encendido" : ""}"
        aria-checked="${Boolean(activa)}" style="${activa ? estiloIcono(BLANCO_CALIDO) : ""}" ${ocupado || c.vencido ? "disabled" : ""}
        aria-label="${activa ? "Apagar" : "Prender"} la comida de las ${hora}">${ICONO_PLATO}</button>`}</td></tr>` + (comidas.pregunta !== c.n ? "" : `<tr class="comida-pregunta"><td colspan="3"><span class="respuestas">
        <button type="button" class="boton chico" data-apagar="1" data-de="${c.n}">Solo esta vez</button>
        <button type="button" class="boton chico" data-apagar="0" data-de="${c.n}">Hasta que la prenda</button></span></td></tr>`);
  }).join("")}</tbody></table>`;
}

function problemaComida(titulo, e) {
  const volver = e.datos && e.datos.volver;
  comidas.ocupada = null;
  dibujarComidas();
  mostrarProblema(titulo, e.message, null, volver ? async () => {
    try { aplicarComidas(await api("/api/comedero/comidas/volver", { volver })); } catch (err) { problemaComida("No se pudo volver", err); }
  } : null, (e.datos && e.datos.texto_volver) || "Volver a como estaba");
  leerComidas(); // se muestra cómo quedó
}

// La huella va con la comida elegida: si la lista cambió mientras tanto, el servidor lo rechaza
async function activarComida(c, activo, huella = comidas.huella, solo = false) {
  comidas.pregunta = null;
  comidas.ocupada = c.n;
  dibujarComidas();
  try {
    aplicarComidas(await api("/api/comedero/comidas/activo", { n: c.n, huella, activo, solo_esta_vez: solo }));
  } catch (e) {
    problemaComida(activo ? "No se pudo prender" : "No se pudo apagar", e);
  }
}

function dibujarEditorComida() {
  const editable = !editorComida.c || editorComida.c.editable;
  elComida("dias").innerHTML = editorComida.dias.map((on, k) =>
    `<button type="button" class="dia-boton" data-dia="${k}" aria-pressed="${on}" title="${NOMBRES_DIAS[k]}"
             aria-label="${NOMBRES_DIAS[k]}" ${editable ? "" : "disabled"}>${LETRAS_DIAS[k]}</button>`).join("");
  elComida("porciones").textContent = textoPorciones(editorComida.porciones);
  elComida("menos").disabled = !editable || editorComida.porciones <= 1;
  elComida("mas").disabled = !editable || editorComida.porciones >= PORCIONES_MAX;
  elComida("error").textContent = "";
}

function abrirComida(c) {
  const hora = (c && c.hora) || `${dosCifras((new Date().getHours() + 1) % 24)}:00`, editable = !c || c.editable;
  Object.assign(editorComida, { c, huella: comidas.huella, dias: c ? (c.dias ? [...c.dias] : Array(7).fill(false)) : Array(7).fill(true),
                                porciones: (c && c.porciones) || 1 });
  elComida("titulo").textContent = c ? `Comida de las ${c.hora || "—"}` : "Nueva comida";
  elComida("hora").value = hora.slice(0, 2);
  elComida("minuto").value = hora.slice(3, 5);
  elComida("hora").disabled = elComida("minuto").disabled = !editable;
  elComida("ayuda").textContent = !editable ? `Se edita en SmartLife (${c.motivo.toLowerCase()}). Desde acá se puede apagar o borrar.`
    : c && c.activo === false ? "Está apagada: al guardar, sigue apagada." : "";
  elComida("borrar").hidden = !c;
  elComida("guardar").hidden = !editable;
  elComida("guardar").textContent = c ? "Guardar" : "Crear";
  confirmarBorrarComida(false);
  ocuparComida(false);
  dibujarEditorComida();
  dialogoComida.showModal();
}
function confirmarBorrarComida(si) {
  elComida("botones").hidden = si;
  elComida("confirmar").hidden = !si;
}
function ocuparComida(si) {
  for (const id of ["guardar", "borrar", "si", "no"]) elComida(id).disabled = si;
}
const esLaUltima = (c) => c && c.activo && !c.vencido && comidasActivas().length === 1;

async function escribirComida(ruta, datos, titulo) {
  ocuparComida(true);
  try {
    const r = await api(`/api/comedero/comidas/${ruta}`, { n: editorComida.c ? editorComida.c.n : null, huella: editorComida.huella, ...datos });
    dialogoComida.close();
    aplicarComidas(r);
  } catch (e) {
    ocuparComida(false);
    if (e.estado === 400) { // algo para corregir en la ventana
      elComida("error").textContent = e.message;
      return;
    }
    dialogoComida.close();
    problemaComida(titulo, e);
  }
}

elComida("nueva").addEventListener("click", () => abrirComida(null));
// Apagada para siempre siendo la última: se avisa
function apagarDelTodo(c) {
  if (!esLaUltima(c)) return activarComida(c, false);
  const huella = comidas.huella;
  mostrarProblema("Es la única comida activa", "Si la apagás, el comedero no va a servir solo.", null, () => activarComida(c, false, huella), "Apagar igual");
}
document.getElementById("comidas-lista").addEventListener("click", (e) => {
  const como = e.target.closest("[data-apagar]");
  if (como) {
    const c = comidas.lista.find((x) => x.n === Number(como.dataset.de));
    if (!c || comidas.ocupada !== null) return;
    if (como.dataset.apagar === "1") activarComida(c, false, comidas.huella, true);
    else apagarDelTodo(c);
    return;
  }
  const fila = e.target.closest("tr[data-n]"), c = fila && comidas.lista.find((x) => x.n === Number(fila.dataset.n));
  if (!c || comidas.ocupada !== null) return;
  const boton = e.target.closest(".boton-activo");
  if (!boton) abrirComida(c);
  else if (boton.disabled) return;
  else if (!c.activo) activarComida(c, true);
  else if (!c.dias) apagarDelTodo(c); // de una sola vez: no hay «solo esta vez»
  else {
    comidas.pregunta = comidas.pregunta === c.n ? null : c.n;
    dibujarComidas();
  }
});
document.getElementById("comidas-lista").addEventListener("keydown", (e) => {
  if ((e.key !== "Enter" && e.key !== " ") || !e.target.matches("tr[data-n]")) return;
  e.preventDefault();
  e.target.click();
});
elComida("dias").addEventListener("click", (e) => {
  const b = e.target.closest("[data-dia]");
  if (!b) return;
  editorComida.dias[Number(b.dataset.dia)] = !editorComida.dias[Number(b.dataset.dia)];
  dibujarEditorComida();
});
for (const [id, suma] of [["menos", -1], ["mas", 1]]) {
  elComida(id).addEventListener("click", () => {
    editorComida.porciones = Math.max(1, Math.min(PORCIONES_MAX, editorComida.porciones + suma));
    dibujarEditorComida();
  });
}
elComida("cerrar").addEventListener("click", () => dialogoComida.close());
elComida("borrar").addEventListener("click", () => {
  const c = editorComida.c;
  elComida("pregunta").textContent = `¿Borrar la comida de las ${c.hora || "—"}? No se puede deshacer.` +
    (esLaUltima(c) ? " Es la única activa: el comedero no va a servir solo." : "");
  confirmarBorrarComida(true);
  elComida("no").focus();
});
elComida("no").addEventListener("click", () => confirmarBorrarComida(false));
elComida("si").addEventListener("click", () => escribirComida("borrar", {}, "No se pudo borrar"));
document.getElementById("form-comida").addEventListener("submit", (e) => {
  e.preventDefault();
  if (elComida("guardar").disabled || elComida("guardar").hidden || !elComida("confirmar").hidden) return;
  const h = elComida("hora").value, m = elComida("minuto").value;
  const problema = !/^\d{1,2}$/.test(h) || !/^\d{1,2}$/.test(m) || Number(h) > 23 || Number(m) > 59 ? "La hora no es válida (de 00:00 a 23:59)."
    : !editorComida.dias.some(Boolean) ? "Elegí al menos un día." : "";
  if (problema) {
    elComida("error").textContent = problema;
    return;
  }
  escribirComida("guardar", { hora: `${dosCifras(Number(h))}:${dosCifras(Number(m))}`, dias: [...editorComida.dias], porciones: editorComida.porciones },
                 editorComida.c ? "No se pudo guardar" : "No se pudo crear");
});

// ---------- programaciones de varias luces ----------
// Un mismo horario en varias luces. La ventana manda primero "revisar" (lee todas las luces,
// no escribe): si algo pisa, borra o falla, se muestra y se confirma; si no, se guarda
// directo. El servidor escribe de a una luz, con los mismos resguardos que un horario suelto.
// Todo eso corre en segundo plano: la ventana se cierra al tocar Guardar y la fila muestra en
// qué anda. Si hace falta decidir algo, la fila y un aviso lo dicen; la ventana no salta sola.

const dialogoProg = document.getElementById("dialogo-prog");
let programaciones = { habilitada: false, luces: [], programaciones: [], aviso: null };
const editorProg = { id: null, dias: [], prender: true, luces: new Set(), fades: {}, colores: {}, apagados: {}, porColor: new Set() };
// Lo que está en camino: {pedido, texto} mientras corre, y {pedido, abrir, aviso} si hay que decidir
let trabajosProg = [];
let colaProg = Promise.resolve(); // de a una: cada revisión ve lo que escribió la anterior
const elProg = (id) => document.getElementById("prog-" + id);

async function cargarProgramaciones() {
  try {
    programaciones = await api("/api/programaciones");
  } catch {
    return; // sin conexión: el botón queda como estaba
  }
  dibujarProgramaciones();
}

function aplicarProgramaciones(r) {
  programaciones.programaciones = r.programaciones;
  programaciones.aviso = r.aviso;
  dibujarProgramaciones();
}

const nombresProg = (p, estado) => p.luces.filter((l) => l.estado === estado).map((l) => l.nombre);

// Una fila: una programación guardada, un trabajo (si es nueva todavía no tiene id) o las dos
function htmlProgramacion(p, trabajo) {
  const falta = nombresProg(p, "falta"), sacar = nombresProg(p, "sacar").filter((n) => !falta.includes(n));
  const pendiente = [falta.length ? `Falta en ${falta.join(", ")}` : "",
                     sacar.length ? `Falta sacarla de ${sacar.join(", ")}` : ""].filter(Boolean).join(" · ");
  const que = p.prender ? "Prender" : "Apagar";
  const nombres = [...new Set(p.luces.map((l) => l.nombre))]
    .map((n) => n + (p.fades[n] ? ` (fade ${p.fades[n]} min${p.colores[n] ? ", con color" : ""})` : p.colores[n] ? " (con color)" : ""));
  const estado = trabajo && trabajo.texto ? htmlTrabajando(trabajo.texto)
    : trabajo ? `<span class="aviso error-horarios">${esc(trabajo.aviso)} Tocá para verlo.</span>`
    : pendiente ? `<span class="aviso error-horarios">${esc(pendiente)}. Tocá para resolverlo.</span>` : "";
  return `<tr class="fila-plan" ${trabajo ? `data-trabajo="${trabajo.n}"` : `data-prog="${esc(p.id)}"`} tabindex="0"
      title="${trabajo && trabajo.texto ? "Se está guardando" : "Ver y editar la programación"}"
      aria-label="${que} a las ${esc(p.hora)}: ver y editar">
    <td class="hora">${esc(p.hora)}</td><td>${htmlDias(p)}</td>
    <td><strong>${que}</strong> <span class="tenue">${esc(nombres.join(", "))}</span>${estado}</td></tr>`;
}

function filasProg() {
  const filas = programaciones.programaciones.map((p) => {
    const t = trabajosProg.find((x) => x.pedido.id === p.id);
    // Mientras se guarda se ve lo nuevo; al borrar, lo que había
    return { hora: p.hora, html: htmlProgramacion(t && !t.pedido.borrar ? comoProg(t.pedido) : p, t) };
  });
  for (const t of trabajosProg) {
    if (!programaciones.programaciones.some((p) => p.id === t.pedido.id)) {
      filas.push({ hora: (t.pedido.hora || ""), html: htmlProgramacion(comoProg(t.pedido), t) });
    }
  }
  return filas.sort((a, b) => a.hora.localeCompare(b.hora)).map((f) => f.html).join("");
}

const comoProg = (pedido) => ({ hora: "—", prender: false, dias: null, texto_dias: "", ...pedido, fades: pedido.fades || {},
                                colores: pedido.colores || {}, apagados: pedido.apagados || {},
                                luces: (pedido.luces || []).map((nombre) => ({ nombre, estado: "ok" })) });

function dibujarProgramaciones() {
  const boton = elProg("nueva");
  boton.disabled = !programaciones.habilitada;
  document.getElementById("pronto-grupos").hidden = programaciones.habilitada;
  const filas = filasProg();
  elProg("lista").innerHTML =
    (programaciones.aviso ? `<p class="aviso error-horarios" role="alert">${esc(programaciones.aviso)}</p>` : "") +
    (filas ? `<div class="tabla-desliza"><table class="tabla-horarios tabla-tuya tabla-planes">
      <thead><tr><th>Hora</th><th>Días</th><th>Luces</th></tr></thead>
      <tbody>${filas}</tbody></table></div>` : "");
}

function dibujarEditorProg() {
  elProg("dias").innerHTML = editorProg.dias.map((on, k) =>
    `<button type="button" class="dia-boton" data-dia="${k}" aria-pressed="${on}" title="${NOMBRES_DIAS[k]}"
             aria-label="${NOMBRES_DIAS[k]}">${LETRAS_DIAS[k]}</button>`).join("");
  for (const b of document.querySelectorAll("#prog-accion [data-valor]")) {
    b.setAttribute("aria-pressed", String((b.dataset.valor === "prender") === editorProg.prender));
  }
  for (const c of document.querySelectorAll("#prog-luces input")) c.checked = editorProg.luces.has(c.value);
  dibujarOpcionesProg();
  dibujarCuandoProg();
}

// El color y «Más opciones» (el fade): de cada luz marcada, solo lo que acepta con esta acción
function dibujarOpcionesProg() {
  const filas = [], colores = [];
  const fila = (n, texto, que, opciones) => `<label class="fila-fade"><span>${texto}</span>
    <select data-luz="${esc(n)}" data-que="${que}" aria-label="${texto}: ${esc(n)}">${opciones}</select></label>`;
  for (const { nombre: n, fade, ...puede } of programaciones.luces.filter((l) => editorProg.luces.has(l.nombre))) {
    const suyas = [], conFade = Boolean(fade && editorProg.fades[n]), apagado = editorProg.apagados[n];
    if (fade) suyas.push(fila(n, editorProg.prender ? "Prende" : "Se apaga", "fade", opcionesFade()));
    if (conFade && editorProg.prender) {
      suyas.push(fila(n, "Queda prendida", "queda", opcionesFade("Siempre")));
      if (apagado) suyas.push(fila(n, "Se apaga", "salida", opcionesFade()));
    }
    if (conFade ? puede.color_fade : editorProg.prender && (puede.color || (fade && puede.color_fade))) {
      const c = editorProg.colores[n];
      colores.push(fila(n, `Color de ${esc(n)}`, "como", `<option value="">${conFade ? "Automático" : "Como estaba"}</option>
        <option value="color" ${c ? "selected" : ""}>Elegir</option>`));
      if (c) {
        colores.push(`<div class="campos-accion color-luz">
          <div class="barras-color"><input type="hidden" data-luz="${esc(n)}" data-que="color" value="${aHex(c.color)}">
            <label class="control"><input type="range" class="tono" data-parte="tono" min="0" max="359" aria-label="Color de ${esc(n)}"></label>
            <label class="control"><input type="range" class="saturacion" data-parte="sat" min="0" max="100" aria-label="Intensidad del color de ${esc(n)}"></label></div>
          <label class="fila-control"><span>Brillo</span><input type="range" min="1" max="100" data-luz="${esc(n)}" data-que="brillo"
            value="${c.brillo}"><output>${c.brillo} %</output></label></div>`);
      }
    }
    if (suyas.length) filas.push(`<h4 class="opciones-de">${esc(n)}</h4>` + suyas.join(""));
  }
  elProg("opciones").innerHTML = filas.join("");
  elProg("colores").innerHTML = colores.join("");
  elProg("mas").hidden = !filas.length;
  for (const s of document.querySelectorAll("#prog-opciones select")) {
    const { luz: n, que } = s.dataset, a = editorProg.apagados[n] || {};
    if (que !== "como") s.value = String((que === "fade" ? editorProg.fades[n] : que === "queda" ? a.queda : a.fade) || 0);
  }
  for (const b of document.querySelectorAll("#prog-colores .barras-color")) ponerColor(b, b.querySelector('[type="hidden"]').value);
}
// Las que prenden con fade y después se apagan solas
function apagadosProg() {
  const fades = fadesProg();
  return editorProg.prender ? Object.fromEntries(Object.entries(editorProg.apagados).filter(([n]) => fades[n])) : {};
}
// Los colores que valen: de las luces marcadas, al prender o con fade
function coloresProg() {
  const fades = fadesProg();
  return Object.fromEntries(Object.entries(editorProg.colores).filter(([n]) => {
    const l = programaciones.luces.find((x) => x.nombre === n);
    return l && editorProg.luces.has(n) && (fades[n] ? l.color_fade : l.color && editorProg.prender);
  }));
}

// Los minutos de fade de las luces marcadas
function fadesProg() {
  return Object.fromEntries(Object.entries(editorProg.fades).filter(([n, m]) => m && editorProg.luces.has(n)));
}

// Con fade, en palabras: qué hace cada luz y a qué hora
function dibujarCuandoProg() {
  const fades = fadesProg(), nombres = Object.keys(fades);
  const hora = Number(elProg("hora").value) * 60 + Number(elProg("minuto").value);
  let texto = "";
  if (nombres.length && !horaMalaProg()) {
    const apagados = apagadosProg(), demas = [...editorProg.luces].filter((n) => !fades[n]);
    texto = nombres.map((n) => {
      const a = apagados[n], fin = a && hora + a.queda;
      return `${n}: ${editorProg.prender ? `prende ${aHoraMin(hora - fades[n])} → ${aHoraMin(hora)}`
        : `se apaga ${aHoraMin(hora)} → ${aHoraMin(hora + fades[n])}`}` +
        (a ? ` · se apaga ${aHoraMin(fin)}${a.fade ? ` → ${aHoraMin(fin + a.fade)}` : ""}` : "");
    }).join("\n");
    // Al apagar, las que no tienen fade esperan a que termine el último
    if (demas.length && !editorProg.prender) texto += `\n${demas.join(", ")}: ${aHoraMin(hora + Math.max(...Object.values(fades)))}`;
  }
  if (texto && nombres.some((n) => editorProg.porColor.has(n))) texto = `${POR_COLOR}\n${texto}`;
  elProg("cuando").textContent = texto;
  elProg("mas-resumen").textContent = nombres.length ? "Con fade" : "";
}

// p: la programación a editar (null: nueva). pedido: lo que se había elegido, para seguir con eso
function abrirProgramacion(p, pedido = null) {
  const de = pedido || (p && { ...p, luces: p.luces.filter((l) => l.estado !== "sacar").map((l) => l.nombre) });
  const hora = de ? de.hora : `${dosCifras(new Date(Date.now() + 60 * 60 * 1000).getHours())}:00`; // dentro de una hora
  Object.assign(editorProg, { id: p ? p.id : null, dias: de ? [...de.dias] : Array(7).fill(true),
                              prender: de ? de.prender : true, luces: new Set(de ? de.luces : []),
                              fades: de ? { ...de.fades } : {}, colores: de ? { ...de.colores } : {},
                              apagados: de ? { ...de.apagados } : {}, porColor: new Set() });
  elProg("mas").open = false;
  elProg("titulo").textContent = p ? `Programación de las ${p.hora}` : "Nueva programación";
  elProg("hora").value = hora.slice(0, 2);
  elProg("minuto").value = hora.slice(3, 5);
  const posibles = programaciones.luces.map((l) => l.nombre);
  elProg("luces").innerHTML = posibles.map((n) =>
    `<label class="casilla"><input type="checkbox" value="${esc(n)}"> ${esc(n)}</label>`).join("");
  // Un toque en un grupo marca sus luces (las que se pueden programar)
  elProg("grupos").innerHTML = grupos
    .filter((g) => g.luces.some((n) => posibles.includes(n)))
    .map((g) => `<button type="button" class="boton chico" data-grupo="${esc(g.nombre)}">${esc(g.nombre)}</button>`).join("");
  elProg("borrar").hidden = !p;
  elProg("guardar").textContent = p ? "Guardar" : "Crear";
  elProg("campos").hidden = false;
  elProg("panel").hidden = true;
  elProg("botones").hidden = false;
  elProg("error").textContent = "";
  dibujarEditorProg();
  if (!dialogoProg.open) dialogoProg.showModal();
}

// ---- en segundo plano

let contadorTrabajos = 0;

function encolarProg(pedido, hacer) {
  // Uno nuevo de la misma programación reemplaza al que esperaba una decisión
  if (pedido.id) trabajosProg = trabajosProg.filter((t) => t.pedido.id !== pedido.id);
  const trabajo = { n: ++contadorTrabajos, pedido, texto: "En espera…" };
  trabajosProg.push(trabajo);
  dibujarProgramaciones();
  dialogoProg.close();
  colaProg = colaProg.then(() => hacer(trabajo)).catch((e) => {
    decidirProg(trabajo, "No se pudo.", () => panelErrorProg(trabajo, e.message || "Error"));
  });
}

function pasoProg(trabajo, texto) {
  trabajo.texto = texto;
  dibujarProgramaciones();
}

function terminarProg(trabajo, aviso = "") {
  trabajosProg = trabajosProg.filter((t) => t !== trabajo);
  dibujarProgramaciones();
  if (aviso) avisarProg(aviso);
}

// Hay que decidir (o ver) algo: queda en la fila hasta que se toque
function decidirProg(trabajo, aviso, abrir) {
  Object.assign(trabajo, { texto: "", aviso, abrir });
  dibujarProgramaciones();
  avisarProg(`Programación${trabajo.pedido.hora ? ` de las ${trabajo.pedido.hora}` : ""}: ${aviso}`, trabajo);
}

function abrirTrabajoProg(trabajo) {
  if (!trabajo || !trabajo.abrir || !trabajosProg.includes(trabajo)) return;
  cortarAviso(elProg("aviso"));
  elProg("aviso").hidden = true;
  elProg("titulo").textContent = trabajo.pedido.hora ? `Programación de las ${trabajo.pedido.hora}` : "Programación";
  trabajo.abrir();
  if (!dialogoProg.open) dialogoProg.showModal();
}

function avisarProg(texto, trabajo = null) {
  const el = elProg("aviso");
  el.innerHTML = `<span>${esc(texto)}</span>` + (trabajo ? '<button type="button" class="boton chico">Ver</button>' : "");
  if (trabajo) el.querySelector("button").addEventListener("click", () => abrirTrabajoProg(trabajo));
  el.hidden = false;
  quitarLuego(el, () => { el.hidden = true; }, trabajo ? 15 : AVISO_SEGUNDOS);
}

// botones: [[texto, función, "principal" | "peligro" | ""]]
function panelProg(html, botones) {
  elProg("campos").hidden = true;
  elProg("botones").hidden = true;
  elProg("error").textContent = "";
  elProg("panel").hidden = false;
  elProg("panel-cuerpo").innerHTML = html;
  const zona = elProg("panel-botones");
  zona.innerHTML = '<span class="espacio"></span>';
  for (const [texto, alTocar, clase] of botones) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "boton" + (clase === "principal" ? " principal" : clase === "peligro" ? " principal peligro-lleno" : "");
    b.textContent = texto;
    b.addEventListener("click", alTocar);
    zona.append(b);
  }
}

function cerrarTrabajoProg(trabajo) {
  terminarProg(trabajo);
  dialogoProg.close();
}

// Vuelve a la ventana con lo que se había elegido
function volverAEditarProg(trabajo) {
  terminarProg(trabajo);
  const p = programaciones.programaciones.find((x) => x.id === trabajo.pedido.id) || null;
  abrirProgramacion(p, trabajo.pedido.borrar ? null : trabajo.pedido);
}

function panelErrorProg(trabajo, texto) {
  panelProg(`<div class="bloqueo" role="alert"><p>${esc(texto)}</p></div>`, [
    ["Descartar", () => cerrarTrabajoProg(trabajo), ""], ["Volver", () => volverAEditarProg(trabajo), "principal"]]);
}

function pedidoProg() {
  return { id: editorProg.id, hora: `${dosCifras(Number(elProg("hora").value))}:${dosCifras(Number(elProg("minuto").value))}`,
           dias: [...editorProg.dias], prender: editorProg.prender, luces: [...editorProg.luces], fades: fadesProg(),
           colores: coloresProg(), apagados: apagadosProg() };
}

function horaMalaProg() {
  const h = elProg("hora").value, m = elProg("minuto").value;
  return h === "" || m === "" || !(Number.isInteger(Number(h)) && Number.isInteger(Number(m)) &&
                                   Number(h) >= 0 && Number(h) <= 23 && Number(m) >= 0 && Number(m) <= 59);
}

function problemaProg() {
  if (horaMalaProg()) return "La hora no es válida (de 00:00 a 23:59).";
  if (!editorProg.dias.some(Boolean)) return "Elegí al menos un día.";
  if (!editorProg.luces.size) return "Elegí al menos una luz.";
  const mayor = Math.max(0, ...Object.values(fadesProg()));
  const hora = Number(elProg("hora").value) * 60 + Number(elProg("minuto").value);
  if (mayor && editorProg.prender && hora < mayor) return "Con ese fade empezaría el día anterior: elegí menos minutos u otra hora.";
  if (Object.values(apagadosProg()).some((a) => hora + a.queda + a.fade >= 1440)) return "Se apagaría al día siguiente: elegí menos minutos u otra hora.";
  if (mayor && !editorProg.prender && hora + mayor >= 24 * 60) return "Con ese fade terminaría al día siguiente: elegí menos minutos u otra hora.";
  return "";
}

// Lo que hay que saber antes de escribir en una luz (vacío: nada fuera de lo pedido)
function avisosProg(l) {
  if (l.error) return [l.error];
  const avisos = [];
  if (l.pisa) avisos.push(`Reemplaza este horario: ${resumenHorario(l.pisa)}. Ese horario se pierde.`);
  for (const b of l.borrados) avisos.push(`Se borra el de las ${b.hora || "—"}, de una sola vez, que ya pasó.`);
  const d = l.desfase && !l.sacar ? l.desfase.diferencia_min : 0;
  if (d && Math.abs(d) > 1) {
    avisos.push(`Su reloj está ${estadoReloj(d)}: va a actuar corrido. Ponelo en hora desde su bloque.`);
  }
  return avisos;
}

async function revisarProg(trabajo) {
  const pedido = trabajo.pedido;
  pasoProg(trabajo, "Revisando las luces…");
  let r;
  try {
    r = await api("/api/programaciones/revisar", pedido);
  } catch (e) {
    decidirProg(trabajo, "No se pudo guardar.", () => panelErrorProg(trabajo, e.message));
    return;
  }
  const porElegir = r.luces.filter((l) => !l.error && l.elegir && !l.pisa);
  if (porElegir.length) {
    decidirProg(trabajo, "Hay que elegir qué horario reemplazar.", () => elegirLugaresProg(trabajo, porElegir));
    return;
  }
  const vistos = {};
  for (const l of r.luces) if (!l.error) vistos[l.clave] = { huella: l.huella, huella_plan: l.huella_plan };
  const filas = r.luces.filter((l) => avisosProg(l).length);
  // Borrar ya se confirmó en la ventana: solo se frena si alguna luz no se puede
  if (!filas.length) return guardarProg(trabajo, vistos);
  const posibles = r.luces.some((l) => !l.error);
  decidirProg(trabajo, "Hay algo para confirmar.", () => panelProg(
    `<h4>${pedido.borrar ? "Antes de borrar" : "Antes de guardar"}</h4>` + filas.map((l) =>
      `<div class="${l.error ? "bloqueo" : "aviso-prog"}"><strong>${esc(l.luz)}</strong>` +
      avisosProg(l).map((a) => `<p>${esc(a)}</p>`).join("") + "</div>").join(""), [
      ["Descartar", () => cerrarTrabajoProg(trabajo), ""],
      ["Volver", () => volverAEditarProg(trabajo), ""],
      ...(posibles ? [[
        r.luces.some((l) => l.error) ? (pedido.borrar ? "Borrar en las demás" : "Guardar en las demás") : "Confirmar",
        () => {
          terminarProg(trabajo);
          encolarProg(pedido, (t) => guardarProg(t, vistos));
        }, "principal"]] : []),
    ]));
}

// Magic Home con los 6 lugares ocupados: se elige cuál reemplazar en cada una
function elegirLugaresProg(trabajo, porElegir) {
  panelProg(porElegir.map((l, k) => `<fieldset class="campo"><legend>${esc(l.luz)}: no hay lugar libre, elegí cuál reemplazar</legend>
    <div class="lista-reemplazo">${l.elegir.map((h) =>
      `<label class="opcion-reemplazo"><input type="radio" name="prog-lugar-${k}" value="${h.lugar}">
        <span>${htmlResumen(h)}</span></label>`).join("")}</div></fieldset>`).join("") +
    '<p class="ayuda-dialogo">El que elijas se pierde.</p>', [
    ["Descartar", () => cerrarTrabajoProg(trabajo), ""],
    ["Volver", () => volverAEditarProg(trabajo), ""],
    ["Seguir", () => {
      const lugares = { ...trabajo.pedido.lugares };
      for (const [k, l] of porElegir.entries()) {
        const elegido = dialogoProg.querySelector(`input[name="prog-lugar-${k}"]:checked`);
        if (!elegido) {
          elProg("error").textContent = `Elegí cuál reemplazar en ${l.luz}.`;
          return;
        }
        lugares[l.luz] = Number(elegido.value);
      }
      terminarProg(trabajo);
      encolarProg({ ...trabajo.pedido, lugares }, revisarProg);
    }, "principal"],
  ]);
}

// Vuelve a leer los bloques que ya estaban leídos (los otros se leen al abrirlos)
function releerBloquesProg(nombres) {
  for (const l of luces) if (nombres.includes(l.nombre) && horariosDeLuz[l.id]) leerHorariosDe(l);
}

function htmlResultadosProg(r) {
  // Al cambiar el fade una luz viene dos veces (lo nuevo y lo que se saca): si salió bien, una sola
  const unicos = r.resultados.filter((x, k, todos) => !x.ok || x.nota || !todos.some((y, j) =>
    y.luz === x.luz && j !== k && (!y.ok || y.nota || j < k)));
  return unicos.map((x) => `<div class="${x.ok ? "aviso-prog" : "bloqueo"}"><strong>${esc(x.luz)}</strong>
    <p>${x.ok ? "Listo" + (x.nota ? `. ${esc(x.nota)}` : ".") : esc(x.texto)}</p></div>`).join("") +
    (r.nota ? `<p class="aviso error-horarios">${esc(r.nota)}</p>` : "");
}

async function guardarProg(trabajo, vistos) {
  const pedido = trabajo.pedido;
  pasoProg(trabajo, pedido.borrar ? "Borrando…" : "Guardando…");
  let r;
  try {
    r = await api("/api/programaciones/guardar", { ...pedido, vistos });
  } catch (e) {
    await cargarProgramaciones();
    decidirProg(trabajo, "No se pudo guardar.", () => panelErrorProg(trabajo, e.message));
    return;
  }
  trabajo.pedido = { ...pedido, id: r.id };
  aplicarProgramaciones(r);
  releerBloquesProg(r.resultados.map((x) => x.luz));
  if (r.resultados.every((x) => x.ok) && !r.nota) {
    terminarProg(trabajo, pedido.borrar ? "Programación borrada." : `Programación de las ${pedido.hora} guardada.`);
    return;
  }
  const fallo = r.resultados.some((x) => !x.ok);
  decidirProg(trabajo, fallo ? "Quedó a medias." : "Se guardó, con un aviso.", () => panelProg(
    `<h4>${fallo ? "Quedó a medias" : "Listo, con un aviso"}</h4>` + htmlResultadosProg(r), [
      ["Dejarlo así", () => cerrarTrabajoProg(trabajo), ""],
      ...(r.deshacer ? [["Deshacer todo", () => {
        terminarProg(trabajo);
        encolarProg(trabajo.pedido, (t) => deshacerProg(t, r.deshacer));
      }, ""]] : []),
      ...(fallo ? [["Reintentar", () => {
        terminarProg(trabajo);
        encolarProg(trabajo.pedido, revisarProg);
      }, "principal"]] : []),
    ]));
}

async function deshacerProg(trabajo, clave) {
  pasoProg(trabajo, "Deshaciendo…");
  let r;
  try {
    r = await api("/api/programaciones/deshacer", { deshacer: clave });
  } catch (e) {
    decidirProg(trabajo, "No se pudo deshacer.", () => panelErrorProg(trabajo, e.message));
    return;
  }
  aplicarProgramaciones(r);
  releerBloquesProg(r.resultados.map((x) => x.luz));
  if (r.resultados.every((x) => x.ok) && !r.nota) {
    terminarProg(trabajo, "Todo quedó como estaba antes.");
    return;
  }
  decidirProg(trabajo, "No se pudo deshacer todo.", () => panelProg(
    "<h4>No se pudo deshacer todo</h4>" + htmlResultadosProg(r),
    [["Cerrar", () => cerrarTrabajoProg(trabajo), "principal"]]));
}

elProg("nueva").addEventListener("click", () => abrirProgramacion(null));
elProg("cerrar").addEventListener("click", () => dialogoProg.close());
elProg("borrar").addEventListener("click", () => {
  const p = programaciones.programaciones.find((x) => x.id === editorProg.id);
  if (!p) return;
  const nombres = [...new Set(p.luces.map((l) => l.nombre))].join(", ");
  panelProg(`<h4>¿Borrar esta programación?</h4><p>Se borra su horario de: ${esc(nombres)}. Los demás horarios no se tocan.</p>`, [
    ["Volver", () => abrirProgramacion(p), ""],
    ["Sí, borrar", () => encolarProg({ id: p.id, borrar: true, hora: p.hora }, revisarProg), "peligro"],
  ]);
});
// Cerrar la app a mitad de una escritura la deja a medias: el navegador pregunta antes
addEventListener("beforeunload", (e) => {
  if (trabajosProg.some((t) => t.texto)) e.preventDefault();
});
document.getElementById("form-prog").addEventListener("submit", (e) => {
  e.preventDefault();
  if (elProg("botones").hidden) return;
  const problema = problemaProg();
  elProg("error").textContent = problema;
  if (!problema) encolarProg(pedidoProg(), revisarProg);
});
elProg("campos").addEventListener("click", (e) => {
  const b = e.target.closest("[data-dia], [data-valor], [data-grupo]");
  if (!b) return;
  if (b.dataset.dia !== undefined) editorProg.dias[Number(b.dataset.dia)] = !editorProg.dias[Number(b.dataset.dia)];
  else if (b.dataset.valor) {
    editorProg.prender = b.dataset.valor === "prender";
    if (!editorProg.prender) for (const n of [...editorProg.porColor]) sacarColorProg(n);
  }
  else {
    const posibles = programaciones.luces.map((l) => l.nombre);
    const g = grupos.find((x) => x.nombre === b.dataset.grupo);
    editorProg.luces = new Set((g ? g.luces : []).filter((n) => posibles.includes(n)));
  }
  elProg("error").textContent = "";
  dibujarEditorProg();
});
elProg("luces").addEventListener("change", (e) => {
  editorProg.luces[e.target.checked ? "add" : "delete"](e.target.value);
  elProg("error").textContent = "";
  dibujarEditorProg();
});
// Sin color; y sin el fade, si se había puesto solo por el color
function sacarColorProg(n) {
  delete editorProg.colores[n];
  if (editorProg.porColor.delete(n)) editorProg.fades[n] = 0;
}
for (const id of ["opciones", "colores"]) elProg(id).addEventListener("input", (e) => {
  // Las barras de color avisan por su campo oculto
  const campo = e.target.dataset.parte ? e.target.closest(".barras-color").querySelector('[type="hidden"]') : e.target;
  const { luz: n, que } = campo.dataset, valor = campo.value;
  if (que === "fade") {
    editorProg.fades[n] = Number(valor);
    editorProg.porColor.delete(n); // lo eligió la persona
    const l = programaciones.luces.find((x) => x.nombre === n);
    if (!Number(valor) && !l.color) delete editorProg.colores[n]; // de golpe no lleva color
    dibujarOpcionesProg(); // con fade cambia qué se puede elegir
  } else if (que === "queda") {
    if (Number(valor)) editorProg.apagados[n] = { fade: 0, ...editorProg.apagados[n], queda: Number(valor) };
    else delete editorProg.apagados[n];
    dibujarOpcionesProg();
  } else if (que === "salida") editorProg.apagados[n] = { ...editorProg.apagados[n], fade: Number(valor) };
  else if (que === "color") editorProg.colores[n] = { ...editorProg.colores[n], color: deHex(valor) };
  else if (que === "brillo") {
    editorProg.colores[n] = { ...editorProg.colores[n], brillo: Number(valor) };
    e.target.nextElementSibling.textContent = valor + " %";
  } else {
    if (valor) {
      editorProg.colores[n] = { color: [255, 140, 40], brillo: 100 };
      if (!editorProg.fades[n] && !programaciones.luces.find((x) => x.nombre === n).color) {
        editorProg.fades[n] = FADE_POR_COLOR;
        editorProg.porColor.add(n);
      }
    } else sacarColorProg(n);
    dibujarOpcionesProg();
  }
  elProg("error").textContent = "";
  dibujarCuandoProg();
});
for (const id of ["hora", "minuto"]) elProg(id).addEventListener("input", dibujarCuandoProg);
elProg("lista").addEventListener("click", (e) => {
  const fila = e.target.closest("tr[data-prog], tr[data-trabajo]");
  if (fila) abrirFila(fila);
});
elProg("lista").addEventListener("keydown", (e) => {
  if ((e.key !== "Enter" && e.key !== " ") || !e.target.matches("tr[data-prog], tr[data-trabajo]")) return;
  e.preventDefault();
  abrirFilaProg(e.target);
});
function abrirFilaProg(fila) {
  if (fila && fila.dataset.trabajo) {
    abrirTrabajoProg(trabajosProg.find((t) => t.n === Number(fila.dataset.trabajo)));
    return;
  }
  const p = fila && programaciones.programaciones.find((x) => x.id === fila.dataset.prog);
  if (p) abrirProgramacion(p);
}

// Los horarios los ejecutan las luces y la app no se entera: a la hora de cada programación
// relee las suyas (solo lee), para que la pantalla principal muestre cómo quedaron. Varias
// veces, porque la nube puede tardar y el reloj de una Magic Home puede estar algo corrido.
const RELEER_A_LOS = [3, 20, 65]; // segundos después de la hora
let programacionesVistasHasta = Date.now();

function seguirProgramaciones() {
  const desde = programacionesVistasHasta, ahora = Date.now();
  programacionesVistasHasta = ahora;
  const nombres = new Set();
  for (const p of programaciones.programaciones) {
    // Con fade también cambian al empezar a subir o al terminar de bajar
    const corridas = new Set([0, ...Object.values(p.fades).map((m) => (p.prender ? -m : m)),
                              ...Object.values(p.apagados).flatMap((a) => [a.queda, a.queda + a.fade])]);
    for (const atras of [0, 1]) { // hoy y ayer (una de las 23:59 se relee pasada la medianoche)
      const cuando = new Date(ahora);
      cuando.setDate(cuando.getDate() - atras);
      cuando.setHours(Number(p.hora.slice(0, 2)), Number(p.hora.slice(3, 5)), 0, 0);
      if (!p.dias[(cuando.getDay() + 6) % 7]) continue; // dias empieza el lunes
      for (const corrida of corridas) {
        const t = cuando.getTime() + corrida * 60000;
        if (RELEER_A_LOS.some((s) => t + s * 1000 > desde && t + s * 1000 <= ahora)) p.luces.forEach((l) => nombres.add(l.nombre));
      }
    }
  }
  luces.filter((l) => nombres.has(l.nombre)).forEach(releerCallada);
}

// Relee sin mostrar «Consultando…». Si hay una orden en camino gana la orden, y si la luz no
// contesta queda como estaba.
async function releerCallada(luz, como = "") {
  if (luz.releyendo || luz.estado === "consultando" || Object.keys(luz.pedido).length) return;
  const version = luz.version;
  luz.releyendo = true;
  try {
    const r = await api(`/api/luces/${luz.id}${typeof como === "string" ? como : ""}`);
    if (luz.version !== version || !r.controles) return;
    if (luz.estado === "ok" && JSON.stringify(luz.controles) === JSON.stringify(r.controles)) return; // todo igual
    luz.controles = r.controles;
    deducirMood();
    luz.estado = "ok";
    luz.aviso = "";
    actualizar(luz);
  } catch (e) {
    // se vuelve a intentar en la próxima relectura
    const lejos = e.message === "Solo en casa";
    if (luz.version === version && luz.estado === "no-responde" && luz.lejos !== lejos) {
      luz.lejos = lejos;
      dibujarLuz(luz);
    }
  } finally {
    luz.releyendo = false;
  }
}

// Lo que no contesta se prueba de nuevo solo, cada vez más espaciado (cada intento puede ser un
// pedido a la nube). Saber si volviste a casa es gratis: esas se miran seguido.
const reintentos = { paso: 0, proximo: 0 };
const sinContestar = (l) => l.estado === "no-responde" || l.estado === "error";

function reintentar(yaMismo = false) {
  if (yaMismo) Object.assign(reintentos, { paso: 0, proximo: 0 });
  if (document.hidden) return;
  luces.filter((l) => sinContestar(l) && l.lejos).forEach(releerCallada);
  if (Date.now() < reintentos.proximo) return;
  const otras = luces.filter((l) => sinContestar(l) && !l.lejos);
  const plato = comedero.nota === "No se pudo leer" || (comedero.datos && !comedero.datos.conectado);
  if (!otras.length && !plato) {
    reintentos.paso = 0;
    return;
  }
  reintentos.proximo = Date.now() + Math.min(300, 10 * 2 ** reintentos.paso++) * 1000;
  otras.forEach(releerCallada);
  if (plato) leerComedero(true);
}

// Al cambiar de red (prender la wifi, salir de casa) se prueba todo lo que no contestaba
let relojRed;
function cambioDeRed() {
  clearTimeout(relojRed);
  relojRed = setTimeout(() => reintentar(true), 1500); // que la red nueva termine de conectar
}
addEventListener("online", cambioDeRed);
if (navigator.connection) navigator.connection.addEventListener("change", cambioDeRed);
document.addEventListener("visibilitychange", () => reintentar(true));

// ---------- mis luces: agregar, renombrar y quitar ----------
// Al cambiar la lista el servidor se arma de nuevo, así que la página se recarga.

const misLuces = { datos: null, halladas: null, editando: null, ocupada: false };
const dialogoMisLuces = document.getElementById("dialogo-mis-luces");
const elMis = (id) => document.getElementById("mis-luces-" + id);

async function cargarMisLuces() {
  try {
    misLuces.datos = await api("/api/mis-luces");
  } catch (e) {
    return mostrarMisLucesError(e.message);
  }
  const d = misLuces.datos, vacia = !d.ejemplo && !luces.length;
  document.getElementById("abrir-mis-luces").hidden = d.ejemplo || !d.cambiable;
  document.getElementById("sin-luces").hidden = !d.cambiable || !(d.ejemplo || vacia);
  document.getElementById("sin-luces-texto").textContent = d.ejemplo
    ? "Estas luces son de ejemplo: podés tocar todo." : "Todavía no agregaste ninguna luz.";
  document.getElementById("usar-propias").textContent = d.ejemplo ? "Usar las mías" : "Agregar luz";
  document.getElementById("ver-ejemplo").hidden = d.ejemplo || d.luces.length > 0;
  if (sessionStorage.getItem("mis-luces")) {
    sessionStorage.removeItem("mis-luces");
    abrirMisLuces();
  }
}

function mostrarMisLucesError(texto) {
  elMis("error").textContent = texto;
}

const TIPOS_LUZ = { magic: "Magic Home", tuya: "SmartLife" };
// Las Magic Home andan fuera de casa entrando a su cuenta: [cómo está, qué hace el botón, su texto]
const LEJOS = { no: [" · solo en casa", "magic-entrar", "Usar fuera de casa"], si: [" · también fuera de casa", "magic-salir", "Dejar solo en casa"],
                vencido: [" · fuera de casa, hay que entrar de nuevo", "magic-entrar", "Entrar de nuevo"] };

function dibujarMisLuces() {
  const d = misLuces.datos, edita = misLuces.editando;
  const formulario = (valor, si) => `
    <form class="mi-luz-fila"><input type="text" maxlength="40" autocomplete="off" placeholder="Nombre" aria-label="Nombre" value="${esc(valor)}">
      <button type="submit" class="boton principal">${si}</button></form>`;
  elMis("lista").innerHTML = d.luces.map((l) => `
    <div class="mi-luz" data-id="${esc(l.id)}">
      ${edita === l.id ? formulario(l.nombre, "Guardar") : `
      <div class="mi-luz-fila"><span class="nombre">${esc(l.nombre)}<small>${TIPOS_LUZ[l.tipo]}${l.quitada ? " · quitada" : l.lejos ? LEJOS[l.lejos][0] : ""}</small></span>
        ${l.quitada ? '<button type="button" class="boton" data-que="volver">Agregar</button>'
          : '<button type="button" class="boton" data-que="editar">Renombrar</button><button type="button" class="boton peligro" data-que="quitar">Quitar</button>'}
      </div>${l.lejos && !l.quitada ? `<div class="mi-luz-fila"><button type="button" class="boton" data-que="${LEJOS[l.lejos][1]}">${LEJOS[l.lejos][2]}</button></div>` : ""}`}
    </div>`).join("");
  const nuevas = (misLuces.halladas || []).filter((h) => !h.ya);
  elMis("halladas").innerHTML = nuevas.map((h) => `
    <div class="mi-luz" data-clave="${h.clave}">
      <div class="mi-luz-fila"><span class="nombre">Magic Home<small>${esc(h.modelo)}</small></span>
        <button type="button" class="boton" data-que="probar">Parpadear</button>
        ${edita === h.clave ? "" : '<button type="button" class="boton principal" data-que="editar">Agregar</button>'}</div>
      ${edita !== h.clave ? "" : formulario("", "Agregar") + (d.sugeridos.length
        ? `<small>Nombres que usan tus moods y grupos:</small><div class="mi-luz-fila">${d.sugeridos.map((n) =>
          `<button type="button" class="boton" data-que="sugerido">${esc(n)}</button>`).join("")}</div>` : "")}
    </div>`).join("");
  if (misLuces.halladas && !misLuces.ocupada) {
    const ya = misLuces.halladas.filter((h) => h.ya).map((h) => h.ya);
    elMis("nota").textContent = [nuevas.length ? "" : ya.length ? "No hay ninguna nueva." : "No contestó ninguna Magic Home. Tiene que estar enchufada y en esta misma wifi.",
                                 ya.length ? `Ya ${ya.length === 1 ? "está" : "están"}: ${ya.join(", ")}.` : ""].filter(Boolean).join(" ");
  }
  dialogoMisLuces.querySelectorAll("button:not(#mis-luces-cerrar), input").forEach((b) => { b.disabled = misLuces.ocupada; });
}

// Manda un cambio. Si recarga, la página vuelve con la lista nueva
async function mandarMisLuces(que, datos, { nota = "", recarga = true } = {}) {
  if (misLuces.ocupada) return null;
  misLuces.ocupada = true;
  mostrarMisLucesError("");
  elMis("nota").textContent = nota;
  dibujarMisLuces();
  try {
    const r = await api("/api/mis-luces/" + que, datos);
    if (recarga) location.reload();
    return r;
  } catch (e) {
    mostrarMisLucesError(e.message);
    return null;
  } finally {
    if (nota) elMis("nota").textContent = "";
    misLuces.ocupada = false;
    dibujarMisLuces();
  }
}

// Si los nombres pasan al otro equipo, y si no, por qué
function dibujarMisLucesVinculo() {
  const v = vinculo.datos;
  elMis("vinculo").textContent = !v?.disponible ? "" : !v.vinculado ? "Este equipo no está vinculado: los nombres que cambies quedan solo acá."
    : v.error ? `Los nombres no están pasando al otro equipo: ${v.error}` : "Los nombres que cambies pasan a tu otro equipo.";
}

function abrirMisLuces() {
  Object.assign(misLuces, { halladas: null, editando: null });
  mostrarMisLucesError("");
  elMis("nota").textContent = "";
  dibujarMisLuces();
  dibujarMisLucesVinculo();
  dialogoMisLuces.showModal();
}

document.getElementById("abrir-mis-luces").addEventListener("click", abrirMisLuces);
document.getElementById("usar-propias").addEventListener("click", () => {
  if (misLuces.datos.ejemplo) mandarSinLuces("propias");
  else abrirMisLuces();
});
document.getElementById("ver-ejemplo").addEventListener("click", () => mandarSinLuces("ejemplo"));

async function mandarSinLuces(que) {
  try {
    await api("/api/mis-luces/" + que, {});
    location.reload();
  } catch (e) {
    document.getElementById("sin-luces-texto").textContent = e.message;
  }
}

elMis("cerrar").addEventListener("click", () => dialogoMisLuces.close());
elMis("buscar").addEventListener("click", async () => {
  misLuces.halladas = misLuces.editando = null;
  const r = await mandarMisLuces("buscar", {}, { nota: "Buscando en la wifi…", recarga: false });
  if (!r) return;
  misLuces.halladas = r.halladas;
  dibujarMisLuces();
});

dialogoMisLuces.addEventListener("click", (e) => {
  const boton = e.target.closest("[data-que]"), fila = e.target.closest(".mi-luz");
  if (!boton || !fila) return;
  const { id, clave } = fila.dataset, que = boton.dataset.que;
  if (que === "editar") {
    misLuces.editando = id || clave;
    dibujarMisLuces();
    dialogoMisLuces.querySelector(".mi-luz input")?.focus();
  } else if (que === "sugerido") {
    fila.querySelector("input").value = boton.textContent;
  } else if (que === "probar") {
    mandarMisLuces("probar", { clave }, { nota: "Mirá cuál parpadea…", recarga: false });
  } else if (que === "magic-entrar") {
    abrirMagic(id);
  } else if (que === "magic-salir") {
    mandarMisLuces("magic-salir", { id }, { recarga: false }).then((r) => r && refrescarMisLuces());
  } else if (que === "volver") {
    mandarMisLuces("agregar", { id });
  } else if (que === "quitar") {
    const l = misLuces.datos.luces.find((x) => x.id === id);
    if (confirm(`¿Quitar «${l.nombre}» de este equipo? Sus moods y horarios quedan, y la podés volver a agregar.`)) mandarMisLuces("quitar", { id });
  }
});
dialogoMisLuces.addEventListener("submit", (e) => {
  e.preventDefault();
  const { id, clave } = e.target.closest(".mi-luz").dataset, nombre = e.target.querySelector("input").value;
  if (id) mandarMisLuces("renombrar", { id, nombre });
  else mandarMisLuces("agregar", { clave, nombre }, { nota: "Probando la luz…" });
});

// ---------- la cuenta de Magic Home ----------

const dialogoMagic = document.getElementById("dialogo-magic");
const elMagic = (id) => document.getElementById("magic-" + id);
let magicId = null;

async function refrescarMisLuces() {
  await cargarMisLuces();
  dibujarMisLuces();
  luces.filter((l) => l.estado === "no-responde").forEach((l) => releerCallada(l));
}

function abrirMagic(id) {
  magicId = id;
  elMagic("titulo").textContent = `Usar ${misLuces.datos.luces.find((l) => l.id === id).nombre} fuera de casa`;
  elMagic("contrasena").value = elMagic("error").textContent = elMagic("nota").textContent = "";
  dialogoMagic.showModal();
  elMagic("mail").focus();
}

elMagic("cerrar").addEventListener("click", () => dialogoMagic.close());
dialogoMagic.addEventListener("close", () => { elMagic("contrasena").value = ""; });
elMagic("forma").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (elMagic("si").disabled) return;
  elMagic("si").disabled = true;
  elMagic("error").textContent = "";
  elMagic("nota").textContent = "Entrando…";
  try {
    await api("/api/mis-luces/magic-entrar", { id: magicId, mail: elMagic("mail").value, contrasena: elMagic("contrasena").value });
    dialogoMagic.close();
    await refrescarMisLuces();
  } catch (x) {
    elMagic("error").textContent = x.message;
  } finally {
    elMagic("nota").textContent = "";
    elMagic("si").disabled = false;
  }
});

// ---------- guía para agregar las luces de SmartLife ----------
// Un paso por pantalla. Si algo falla, el servidor dice qué paso revisar. Los nombres en inglés son los de la web de Tuya.

const TUYA_PASOS = [
  { id: "antes", titulo: "Agregar luces de SmartLife", si: "Empezar", cuerpo: (d) => `
    <p>Tuya, la empresa detrás de SmartLife, pide una cuenta de desarrollador para dejar que otra app maneje tus luces. Es gratis y se hace una sola vez.</p>
    <p>Antes de empezar, tus luces tienen que andar en SmartLife.</p>
    ${d.celular ? "<p><b>Conviene hacerlo en la compu:</b> en un paso hay que escanear un código con este celular. Después pasás las luces acá.</p>" : "<p>Tené a mano el celular con SmartLife.</p>"}` },
  { id: "cuenta", titulo: "Creá la cuenta", pagina: "cuenta", cuerpo: () => `<ol>
    <li>Registrate en la página de Tuya. Es una cuenta aparte de la de SmartLife.</li>
    <li>Si pregunta el tipo de cuenta, salteá ese paso.</li></ol>` },
  { id: "proyecto", titulo: "Creá un proyecto", pagina: "proyectos", cuerpo: () => `<ol>
    <li>En <b>Cloud</b>, tocá <b>Create Cloud Project</b>.</li>
    <li>Ponele cualquier nombre. En <b>Industry</b> y en <b>Development Method</b>, elegí <b>Smart Home</b>.</li>
    <li>En <b>Data Center</b>, elegí el de tu país. Para Argentina, probá con <b>Eastern America</b>; si la cuenta de SmartLife es vieja, puede ser <b>Western America</b>.</li></ol>
    <p class="tenue">Si no es ese, al final te aviso y lo cambiás.</p>` },
  { id: "servicios", titulo: "Activá los servicios", pagina: "proyectos", cuerpo: () => `<ol>
    <li>Si te los ofrece al crear el proyecto, autorizalos ahí. Si no, entrá al proyecto y a <b>Service API</b>, y tocá <b>Go to Authorize</b>.</li>
    <li>Tienen que estar <b>IoT Core</b>, <b>Authorization</b> y, para los horarios, <b>Device Timer</b>.</li></ol>
    <p class="tenue">IoT Core es una prueba gratis que hay que renovar cada tanto. Si vence, en casa las luces siguen andando; afuera y los horarios, no.</p>` },
  { id: "vincular", titulo: "Vinculá SmartLife", pagina: "proyectos", cuerpo: () => `<ol>
    <li>En el proyecto, entrá a <b>Devices</b>, <b>Link Tuya App Account</b> y <b>Add App Account</b>. Aparece un código QR.</li>
    <li>En el celular, abrí SmartLife, entrá a <b>Yo</b> y tocá el escáner de arriba a la derecha.</li>
    <li>Escaneá el código y confirmá. En la página, dejá <b>Automatic</b> y, si pregunta el permiso, el que deja controlar.</li></ol>
    <p>Tus luces tienen que aparecer en esa página. Si no aparecen, cambiá el centro de datos arriba a la derecha.</p>` },
  { id: "claves", titulo: "Pegá las dos claves", pagina: "proyectos", si: "Buscar mis luces", cuerpo: () => `
    <p>Están en el proyecto, en <b>Overview</b>. Quedan guardadas solo en este equipo.</p>
    <label class="campo"><span>Access ID</span><input type="text" id="tuya-id" autocomplete="off" spellcheck="false"></label>
    <label class="campo"><span>Access Secret</span><input type="password" id="tuya-secreto" autocomplete="off"></label>` },
  { id: "luces", titulo: "Elegí tus luces", cuerpo: () => "" },
];
const tuya = { paso: 0, luces: null, ocupada: false, probadas: false };
const dialogoTuya = document.getElementById("dialogo-tuya");
const elTuya = (id) => document.getElementById("tuya-" + id);

function dibujarTuya(error = "") {
  const p = TUYA_PASOS[tuya.paso], d = misLuces.datos, elegir = p.id === "luces";
  elTuya("puntos").innerHTML = TUYA_PASOS.map((_, i) => `<i class="${i <= tuya.paso ? "hecho" : ""}"></i>`).join("");
  elTuya("titulo").textContent = p.titulo;
  // Solo se redibuja al cambiar de paso: lo escrito no se pierde si algo falla
  if (elTuya("cuerpo").dataset.paso !== p.id || elegir) {
    const nuevo = elTuya("cuerpo").cloneNode(false);
    nuevo.dataset.paso = p.id;
    nuevo.innerHTML = p.cuerpo(d) + (elegir ? lucesDeTuya() : "") + (!p.pagina ? "" : d.celular
      ? "<p>La página es <b>platform.tuya.com</b></p>"
      : `<div><button type="button" class="boton" data-pagina="${p.pagina}">Abrir la página de Tuya</button></div>`);
    elTuya("cuerpo").replaceWith(nuevo);
  }
  elTuya("error").textContent = error;
  elTuya("nota").textContent = tuya.ocupada ? (elegir && tuya.luces ? "Agregando…" : "Buscando tus luces. Puede tardar un minuto…") : "";
  elTuya("atras").hidden = tuya.paso === 0;
  elTuya("si").textContent = elegir ? (tuya.luces ? "Agregar" : "Probar de nuevo") : p.si || "Listo, seguir";
  elTuya("si").hidden = elegir && Boolean(tuya.luces) && !tuya.luces.some(sirveTuya);
  dialogoTuya.querySelectorAll("button:not(#tuya-cerrar), input").forEach((b) => { b.disabled = tuya.ocupada; });
}

// Las que solo se prenden y se apagan no se agregan
const sirveTuya = (l) => !l.ya && (l.color || l.blanco);

function lucesDeTuya() {
  if (!tuya.luces) return "";
  if (!tuya.luces.length) return "<p>La cuenta no tiene luces: solo otros aparatos.</p>";
  return tuya.luces.map((l) => {
    const detalle = l.ya ? "Ya está en la app" : !sirveTuya(l) ? "Solo se prende y se apaga: la app no la maneja"
      : [l.color ? (l.blanco ? "Color y blanco" : "Color") : l.temperatura ? "Blanco cálido y frío" : "Solo blanco", l.cerca ? "por la wifi" : "por internet"].join(" · ");
    return !sirveTuya(l) ? `<div class="tuya-luz"><div><span>${esc(l.nombre)}</span><small>${detalle}</small></div></div>`
      : `<div class="tuya-luz" data-clave="${l.clave}"><input type="checkbox" ${l.saltear ? "" : "checked"} aria-label="Agregar ${esc(l.nombre)}">
        <div><input type="text" maxlength="40" autocomplete="off" aria-label="Nombre" value="${esc(l.nombre)}"><small>${detalle}</small></div></div>`;
  }).join("") + (tuya.luces.some((l) => sirveTuya(l) && !l.cerca)
    ? '<p class="tenue">Las que dicen «por internet» no aparecieron en esta wifi. Andan igual, un poco más lento; si están en casa, buscá de nuevo más tarde.</p>' : "");
}

function irATuya(id, error) {
  tuya.paso = TUYA_PASOS.findIndex((p) => p.id === id);
  dibujarTuya(error);
}

async function buscarTuya(claves = {}) {
  tuya.ocupada = true;
  tuya.luces = null;
  dibujarTuya();
  let r;
  try {
    r = await api("/api/mis-luces/tuya", claves);
  } catch (e) {
    r = { falla: e.message, paso: "" };
  }
  tuya.ocupada = false;
  if (r.falla) {
    // Con las claves ya probadas, después de arreglar el paso se busca directo
    tuya.probadas = r.paso !== "claves" && (tuya.probadas || Boolean(claves.access_id) || misLuces.datos.tuya);
    return r.paso ? irATuya(r.paso, r.falla) : dibujarTuya(r.falla);
  }
  tuya.luces = r.luces;
  misLuces.datos.tuya = true;
  irATuya("luces");
}

async function agregarTuya() {
  const elegidas = [...dialogoTuya.querySelectorAll(".tuya-luz[data-clave]")].filter((f) => f.querySelector("[type=checkbox]").checked)
    .map((f) => ({ clave: f.dataset.clave, nombre: f.querySelector("[type=text]").value }));
  if (!elegidas.length) return void (elTuya("error").textContent = "Elegí al menos una luz.");
  // Si falla, lo escrito y lo elegido quedan
  for (const l of tuya.luces) {
    const e = elegidas.find((x) => x.clave === l.clave);
    l.saltear = !e;
    if (e) l.nombre = e.nombre;
  }
  tuya.ocupada = true;
  dibujarTuya();
  let error = "";
  try {
    await api("/api/mis-luces/agregar-tuya", { luces: elegidas });
    return location.reload();
  } catch (e) {
    error = e.message;
  }
  tuya.ocupada = false;
  dibujarTuya(error);
}

elMis("tuya").addEventListener("click", () => {
  dialogoMisLuces.close();
  Object.assign(tuya, { luces: null, ocupada: false, probadas: misLuces.datos.tuya });
  if (!misLuces.datos.tuya) tuya.paso = tuya.paso === TUYA_PASOS.length - 1 ? 0 : tuya.paso; // sigue donde quedó
  else tuya.paso = TUYA_PASOS.length - 1;
  elTuya("cuerpo").dataset.paso = "";
  dibujarTuya();
  dialogoTuya.showModal();
  if (misLuces.datos.tuya) buscarTuya(); // las claves ya están: directo a las luces
});
elTuya("cerrar").addEventListener("click", () => dialogoTuya.close());
elTuya("atras").addEventListener("click", () => {
  tuya.paso--;
  dibujarTuya();
});
elTuya("si").addEventListener("click", () => {
  const id = TUYA_PASOS[tuya.paso].id;
  if (id === "luces") return tuya.luces ? agregarTuya() : buscarTuya();
  if (id === "claves") {
    const [access_id, access_secret] = ["id", "secreto"].map((x) => elTuya(x).value.trim());
    if (!access_id !== !access_secret || (!access_id && !tuya.probadas)) return dibujarTuya("Hacen falta las dos claves.");
    return buscarTuya(access_id ? { access_id, access_secret } : {});
  }
  // Volvió a un paso para arreglar algo: con las claves ya puestas no hace falta seguir la guía entera
  if (tuya.probadas && id !== "antes") return buscarTuya();
  tuya.paso++;
  dibujarTuya();
});
dialogoTuya.addEventListener("click", async (e) => {
  const pagina = e.target.closest("[data-pagina]")?.dataset.pagina;
  if (!pagina) return;
  try {
    await api("/api/mis-luces/abrir", { pagina });
  } catch (err) {
    elTuya("error").textContent = err.message;
  }
});

// ---------- vínculo con el otro equipo ----------
// El servidor sincroniza y recibe los avisos del otro equipo. Acá queda siempre un pedido abierto, que
// se contesta cuando hay algo nuevo (con la marca de lo último que se vio).

const vinculo = { datos: null, cambios: 0, luces: 0, preguntando: false, desvincular: false };
const dialogoVinculo = document.getElementById("dialogo-vinculo");
const elVin = (id) => document.getElementById("vinculo-" + id);

async function mirarVinculo() {
  if (document.hidden || vinculo.preguntando) return;
  vinculo.preguntando = true;
  try {
    const v = await api("/api/vinculo" + (vinculo.datos?.marca ? "?marca=" + encodeURIComponent(vinculo.datos.marca) : "?ya=1"));
    // La app se rehízo (el otro equipo le cambió el nombre a una luz): se carga todo de nuevo
    if (vinculo.arranque && v.arranque !== vinculo.arranque) vinculo.recargar = true;
    vinculo.arranque = v.arranque;
    vinculo.datos = v;
    dibujarVinculo();
    if (v.disponible && v.luces !== vinculo.luces) {
      vinculo.luces = v.luces;
      mirarLuces();
      setTimeout(mirarLuces, 1200); // por si alguna todavía estaba cambiando
    }
    await traerCambios();
    if (v.disponible) setTimeout(mirarVinculo, 100);
  } catch {
    // se vuelve a preguntar enseguida
  } finally {
    vinculo.preguntando = false;
  }
}

async function traerCambios() {
  if (!vinculo.datos || vinculo.trayendo) return;
  vinculo.trayendo = true;
  try {
    // Nada se recarga con algo en la mano o una ventana de edición abierta: queda para la próxima
    const ocupada = orden || [...document.querySelectorAll("dialog[open]")].some((d) => d !== dialogoVinculo && !(d === dialogoMisLuces && !misLuces.editando && !misLuces.ocupada));
    if (vinculo.recargar && !ocupada) {
      if (dialogoMisLuces.open) sessionStorage.setItem("mis-luces", "1"); // vuelve a abrirse con los nombres nuevos
      return location.reload();
    }
    if (vinculo.datos.disponible && vinculo.datos.cambios !== vinculo.cambios && !ocupada) {
      const cuantos = vinculo.datos.cambios;
      ordenLuces = (await api("/api/orden")).luces;
      ordenarLuces(true); // lo cambió el otro equipo: se ve el movimiento
      await Promise.all([cargarMoods(), cargarGrupos(), cargarProgramaciones()]);
      vinculo.cambios = cuantos;
    }
  } catch {
    // queda para la próxima
  } finally {
    vinculo.trayendo = false;
  }
}

function dibujarVinculo() {
  const v = vinculo.datos, boton = document.getElementById("boton-vinculo");
  boton.hidden = !v.disponible;
  dibujarMisLucesVinculo();
  boton.classList.toggle("con-error", Boolean(v.vinculado && v.error));
  if (!v.disponible) return;
  const [titulo, texto, si] = v.pedido
    ? ["Poné este código en GitHub", "Se abre la página, entrás a tu cuenta y lo escribís. Después volvé acá.", "Abrir GitHub"]
    : v.vinculado
    ? vinculo.desvincular ? ["¿Desvincular este equipo?", "Lo que tenés queda. Deja de recibir los cambios del otro.", "Desvincular"]
      : ["Vinculado", (v.error ? "" : v.hace === null ? "Sincronizando…" : v.hace < 60 ? "Todo al día." : `Al día hace ${Math.round(v.hace / 60)} min.`)
          + (v.celular || v.error ? "" : " Para sumar el celular, tocá «Pasar al celular»."), "Desvincular…"]
    : v.celular ? ["Vincular", "Se empieza en la compu: vinculala y después tocá «Pasar al celular».", ""]
    : ["Vincular la compu y el celular", "Los moods, grupos, horarios de varias luces y el orden quedan iguales en los dos. Se guardan cifrados en tu cuenta de GitHub.", "Vincular"];
  elVin("titulo").textContent = titulo;
  elVin("texto").textContent = texto;
  elVin("codigo").hidden = !v.pedido;
  elVin("codigo").textContent = v.pedido ? v.pedido.codigo : "";
  elVin("error").textContent = v.error || "";
  elVin("si").hidden = !si;
  elVin("si").textContent = si;
  elVin("si").classList.toggle("principal", !v.vinculado || vinculo.desvincular);
  elVin("cerrar").textContent = v.pedido || vinculo.desvincular ? "Cancelar" : "Cerrar";
  elVin("pasar").hidden = !v.pase || Boolean(v.pedido) || vinculo.desvincular;
}

// ---------- pasar al celular: el QR ----------
// Sirve una vez y vence a los 10 minutos. Al cerrar la ventana se corta. El QR lleva la llave de las
// luces: se borra de la pantalla apenas deja de servir.

const dialogoPase = document.getElementById("dialogo-pase");
const elPase = (id) => document.getElementById("pase-" + id);
let relojPase = null, turnoPase = 0;

function dibujarPase(estado, { qr = "", resta = 0, error = "" } = {}) {
  const [titulo, texto] = {
    armando: ["Pasar al celular", "Armando el código…"],
    esperando: ["Pasar al celular", "Con el celular en la misma wifi y Hi-lights instalada, escanealo con la cámara y tocá «Traer mis luces»."],
    listo: ["Listo", "El celular ya tiene tus luces. El código ya no sirve."],
    vencido: ["El código venció", "No se pasó nada. Podés pedir otro."],
    error: ["No se pudo pasar", ""],
  }[estado];
  elPase("titulo").textContent = titulo;
  if (elPase("texto").textContent !== texto) elPase("texto").textContent = texto;
  if (qr) elPase("qr").src = "data:image/svg+xml," + encodeURIComponent(qr);
  if (estado !== "esperando") elPase("qr").removeAttribute("src");
  elPase("qr").hidden = estado !== "esperando";
  elPase("pie").textContent = estado === "esperando"
    ? `No lo compartas: da acceso a tus luces. Vence en ${Math.floor(resta / 60)}:${String(resta % 60).padStart(2, "0")}.` : "";
  elPase("error").textContent = error;
  elPase("otro").hidden = estado !== "vencido" && estado !== "error";
  elPase("cerrar").textContent = estado === "armando" || estado === "esperando" ? "Cancelar" : "Cerrar";
}

async function empezarPase() {
  const turno = ++turnoPase;
  clearTimeout(relojPase);
  dibujarPase("armando");
  try {
    const r = await api("/api/pase/empezar", {});
    if (turno !== turnoPase) { // se cerró mientras se armaba
      if (!dialogoPase.open) api("/api/pase/cancelar", {}).catch(() => {});
      return;
    }
    dibujarPase(r.estado, r);
    relojPase = setTimeout(() => mirarPase(turno), 1000);
  } catch (e) {
    if (turno === turnoPase) dibujarPase("error", { error: e.message });
  }
}

async function mirarPase(turno) {
  let r = null;
  try {
    r = await api("/api/pase");
  } catch { /* se vuelve a preguntar */ }
  if (turno !== turnoPase) return;
  if (r) dibujarPase(r.estado === "no" ? "vencido" : r.estado, r);
  if (!r || r.estado === "esperando") relojPase = setTimeout(() => mirarPase(turno), 1000);
}

elVin("pasar").addEventListener("click", () => {
  dialogoVinculo.close();
  dialogoPase.showModal();
  empezarPase();
});
elPase("otro").addEventListener("click", empezarPase);
elPase("cerrar").addEventListener("click", () => dialogoPase.close());
dialogoPase.addEventListener("close", () => {
  turnoPase++;
  clearTimeout(relojPase);
  elPase("qr").removeAttribute("src");
  api("/api/pase/cancelar", {}).catch(() => {});
});

document.getElementById("boton-vinculo").addEventListener("click", () => {
  vinculo.desvincular = false;
  dibujarVinculo();
  dialogoVinculo.showModal();
});
elVin("cerrar").addEventListener("click", () => dialogoVinculo.close());
dialogoVinculo.addEventListener("close", async () => {
  vinculo.desvincular = false;
  if (vinculo.datos.pedido) await mandarVinculo("cancelar");
});
elVin("si").addEventListener("click", async () => {
  const v = vinculo.datos;
  if (v.pedido) await mandarVinculo("abrir");
  else if (!v.vinculado) await mandarVinculo("empezar");
  else if (vinculo.desvincular) {
    vinculo.desvincular = false;
    await mandarVinculo("desvincular");
  } else {
    vinculo.desvincular = true;
    dibujarVinculo();
  }
});

async function mandarVinculo(que) {
  elVin("si").disabled = true;
  try {
    vinculo.datos = await api("/api/vinculo/" + que, {});
  } catch (e) {
    vinculo.datos = { ...vinculo.datos, error: e.message };
  }
  elVin("si").disabled = false;
  dibujarVinculo();
}

// En casa, los cambios hechos desde el otro equipo (o la app de la luz) se ven solos
function mirarLuces() {
  if (document.hidden || orden || arrastrando) return;
  luces.filter((l) => l.estado === "ok").forEach((l) => releerCallada(l, "?cerca=1"));
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  if (vinculo.datos?.disponible) api("/api/vinculo?ya=1").catch(() => {});
  mirarVinculo();
  mirarLuces();
});

async function avisarPausadosVencidos() {
  try {
    const r = await api("/api/horarios/pausados-vencidos");
    const aviso = document.getElementById("aviso-pausados-vencidos");
    aviso.textContent = r.cantidad
      ? `Hay ${r.cantidad === 1 ? "un horario pausado que ya debería estar activo" : `${r.cantidad} horarios pausados que ya deberían estar activos`}. ` +
        "Abrí Horarios para revisarlos y reactivarlos."
      : "";
    aviso.hidden = !r.cantidad;
  } catch {
    // sin aviso: al abrir Horarios se vuelve a ver
  }
}

// Título grande "Luces": cuando se va hacia arriba, el nombre chico aparece en la barra
function seguirTituloGrande() {
  const titulo = document.getElementById("t-luces");
  if (!titulo || !("IntersectionObserver" in window)) return;
  new IntersectionObserver(([e]) => document.body.classList.toggle("compacta", !e.isIntersecting),
                           { rootMargin: "-56px 0px 0px 0px" }).observe(titulo);
}

async function iniciar() {
  seguirTituloGrande();
  let lista;
  try {
    lista = await api("/api/luces");
  } catch (e) {
    // Sin el contador de luces, el aviso va en la etiqueta de conexión
    const conexion = document.getElementById("conexion");
    conexion.textContent = e.estado === 403 ? "Abrí la app con python app.py" : "No se pudo conectar con la app";
    conexion.hidden = false;
    return;
  }
  for (const l of lista) {
    luces.push({ id: l.id, nombre: l.nombre, blanco: l.blanco, tieneColor: l.tiene_color, tieneTemperatura: l.tiene_temperatura,
                 tieneHorarios: l.tiene_horarios,
                 controles: null, pedido: {}, estado: "consultando", aviso: "", version: 0 });
  }
  luces.forEach(dibujarLuz);
  cargarMisLuces();
  try {
    ordenLuces = (await api("/api/orden")).luces;
    ordenarLuces();
  } catch { /* quedan en el orden de siempre */ }
  setInterval(() => reintentar(), 5000);
  setInterval(mirarLuces, 5000);
  setInterval(() => { mirarVinculo(); traerCambios(); }, 2000);
  mirarVinculo();
  // Horarios: cada luz se lee recién al desplegar su bloque. Si ninguna los maneja, no se muestra
  const hayHorarios = luces.some((l) => l.tieneHorarios);
  document.getElementById("seccion-horarios").hidden = !hayHorarios;
  if (hayHorarios) {
    dibujarHorarios();
    avisarPausadosVencidos(); // solo lee el archivo de pausados
    cargarProgramaciones(); // solo lee el archivo: no consulta ninguna luz
    setInterval(seguirProgramaciones, 2000);
  }
  cargarMoods();
  cargarGrupos();
  leerComedero();
  luces.forEach(leerLuz); // cada luz por separado: una lenta no frena a las otras
  // Avisa al servidor que la ventana sigue abierta
  setInterval(() => api("/api/latido").catch(() => {}), 30000);
}

// Al cerrar la ventana, avisa para que la app termine enseguida.
// keepalive: el pedido sale aunque la página ya se esté cerrando.
addEventListener("pagehide", () => {
  fetch("/api/adios", { method: "POST", keepalive: true, headers: { "X-Token": TOKEN } }).catch(() => {});
});

iniciar();

// ---------- la marca guiña al pasarle el mouse o tocarla ----------

const marca = document.getElementById("marca");
marca.addEventListener("pointerenter", () => marca.classList.add("guinando"));
marca.addEventListener("animationend", (e) => { if (e.animationName === "marca-brillo") marca.classList.remove("guinando"); });
