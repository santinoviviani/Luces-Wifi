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

const luces = []; // {id, nombre, blanco, tieneColor, controles, pedido, elegido, estado, aviso, version}
let grupos = [];
const avisoGrupo = {}; // nombre del grupo -> texto
const pedidoGrupo = {}; // nombre del grupo -> valores puestos mientras la orden está en camino
const elegidoGrupo = {}; // nombre del grupo -> último {tono, sat, color} elegido con las barras
const abiertas = new Set(); // tarjetas con la sección de más controles abierta ("luz:Techo", "grupo:Pieza")
let moods = [];
let moodAplicando = null; // nombre del mood que se está aplicando
let moodActivo = null; // último mood aplicado sin fallas (se resalta hasta que toques otra cosa)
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
  [/techo|plafon|living|comedor|cocina|central|pasillo/, "plafon"],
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
  if (luz.estado === "no-responde") return { clase: "no-responde", texto: "Sin respuesta" };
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
    modo = `
      <div class="segmento" role="group" aria-label="Modo">
        <button data-accion="modo" data-valor="white" aria-pressed="${c && c.modo === "white"}" ${bloqueada ? "disabled" : ""}>Blanco</button>
        <button data-accion="modo" data-valor="colour" aria-pressed="${c && c.modo === "colour"}" ${bloqueada ? "disabled" : ""}>Color</button>
      </div>
      ${enBlanco ? `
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
    document.getElementById("luces").append(nuevo);
  }
}

async function leerLuz(luz) {
  const version = luz.version;
  luz.estado = "consultando";
  dibujarLuz(luz);
  try {
    const r = await api(`/api/luces/${luz.id}`);
    if (luz.version !== version) return; // tocaste algo mientras leíamos: gana lo tuyo
    luz.controles = r.controles;
    luz.pedido = {};
    luz.estado = "ok";
    luz.aviso = "";
  } catch (e) {
    if (luz.version !== version) return;
    luz.pedido = {}; // vuelve al último valor real
    luz.estado = e.estado === 503 ? "no-responde" : luz.controles && e.estado === 409 ? "ok" : "error";
    luz.aviso = e.estado === 503 ? "" : e.message;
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

// Cada mood es solo un círculo; el nombre va en la etiqueta flotante (y en aria-label)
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
      </button>
      <button class="mood-mas" data-accion="mood-editar"
              aria-label="Renombrar o borrar ${esc(m.nombre)}">${ICONO_MAS}</button>
    </div>`;
}

function dibujarMoods() {
  const texto = leyendoParaMood ? "Leyendo luces…" : "Guardar mood";
  const nuevo = `
    <div class="mood nuevo" data-etiqueta="${texto}">
      <button class="mood-boton" data-accion="mood-nuevo" aria-label="${texto}" ${leyendoParaMood ? "disabled" : ""}>
        <span class="mood-circulo" aria-hidden="true">${ICONO_SUMAR}</span>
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
// Se muestra al lado de la columna y se va solo a los 6 segundos.

const AVISO_SEGUNDOS = 6;
const temporizadores = new Map();

function quitarLuego(el, quitar) {
  clearTimeout(temporizadores.get(el));
  temporizadores.set(el, setTimeout(quitar, AVISO_SEGUNDOS * 1000));
}

function resultadoMoods(texto) {
  const el = document.getElementById("resultado-moods");
  el.textContent = texto;
  if (texto) quitarLuego(el, () => { el.textContent = ""; });
  else clearTimeout(temporizadores.get(el));
}

function soltarMoodActivo() {
  if (moodActivo === null) return;
  moodActivo = null;
  dibujarMoods();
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
  try {
    const r = await api("/api/moods/aplicar", { nombre: m.nombre });
    const partes = [];
    if (r.fallas.length) partes.push("Falló: " + r.fallas.join(", "));
    if (r.faltan.length) partes.push("Falta: " + r.faltan.join(", ") + " (se aplicó con las demás)");
    resultadoMoods(partes.length ? `${m.nombre}: ${partes.join(" · ")}` : `${m.nombre} aplicado`);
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

// Clic derecho sobre un mood: abre renombrar/borrar (el mismo diálogo que el botón "…")
document.addEventListener("contextmenu", (e) => {
  const chip = e.target.closest("[data-mood]");
  if (!chip) return;
  e.preventDefault();
  abrirEditarMood(moods[Number(chip.dataset.mood)]);
});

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
  nivel.querySelector(".nivel-numero").textContent = v + "%";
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
  const ancho = gesto.tarjeta.getBoundingClientRect().width;
  const v = Math.max(1, Math.min(100, Math.round(gesto.inicial + ((e.clientX - gesto.x0) / ancho) * 100)));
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
  return `Reloj de la luz: ${r.controlador} (${r.fecha}) · Compu: ${r.compu} · ${estadoReloj(r.diferencia_min)}`;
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

function htmlInterruptor(encendido, datos, deshabilitado, motivo) {
  return `<span class="interruptor-fila">
    <button type="button" role="switch" class="interruptor" aria-checked="${encendido}" ${datos}
      ${deshabilitado ? `disabled title="${esc(motivo)}"` : ""}
      aria-label="${encendido ? "Activo: tocá para apagarlo" : "Apagado: tocá para reactivarlo"}"><i></i></button></span>` +
    (deshabilitado && motivo ? `<span class="tenue motivo-interruptor">${esc(motivo)}</span>` : "");
}

// Las dos opciones, en la fila. El interruptor (ya apagado) vuelve a dejarlo como estaba.
function htmlOpcionesPausa(h) {
  const deUnaVez = Boolean(h.fecha);
  return `<span class="opciones-pausa">
    <button type="button" role="switch" class="interruptor" aria-checked="false" data-accion="cancelar-pausa"
            aria-label="Dejarlo activo"><i></i></button>
    <button type="button" class="boton chico" data-accion="pausar-modo" data-modo="una_vez" data-lugar="${h.lugar}"
            ${deUnaVez ? 'disabled title="Es de una sola vez: solo se puede apagar hasta que lo reactives"' : ""}>Solo esta vez</button>
    <button type="button" class="boton chico" data-accion="pausar-modo" data-modo="normal" data-lugar="${h.lugar}">Hasta que lo reactive</button>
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

function htmlCeldaLugar(lugar) {
  return `<td class="lugar" title="${lugar === "—" ? "No está en la luz: guardado en la app" : `Lugar ${lugar} de la luz`}">${lugar}</td>`;
}

function htmlLugar(h, d = {}) {
  let hora = h.hora || "—";
  let dias = "—";
  let accion;
  let activo;
  let clase = "lugar-" + h.estado;
  if (h.estado === "no-interpretado") {
    accion = `<span class="no-interpretado">No se pudo interpretar</span> <span class="tenue">(${esc(h.motivo)})</span>`;
    activo = "—";
  } else if (h.estado === "desactivado") {
    // Inactivo pero con datos guardados: flux_led lo trata como vacío
    accion = `<span class="no-interpretado">Desactivado (con datos)</span>` +
      (h.detalle ? ` <span class="tenue">(${esc(resumenHorario(h.detalle))})</span>` : "");
    activo = "No";
  } else {
    dias = htmlDias(h);
    const muestra = h.color
      ? `<span class="muestra" style="background: rgb(${h.color.map(Number).join(",")})" aria-hidden="true"></span>`
      : "";
    accion = muestra + esc(h.accion);
    if (h.pausa_id) {
      // "Solo esta vez" de varios días: sigue en la luz sin ese día; el interruptor lo devuelve
      clase += " apagado";
      accion += htmlEstadoPausa((d.pausados || []).find((x) => x.id === h.pausa_id) ||
                                { tipo: "una_vez", auto: true, proximo: h.saltea });
      activo = d.ocupado === "p" + h.pausa_id ? htmlTrabajando("Reactivando…")
        : htmlInterruptor(false, `data-accion="reactivar" data-id="${esc(h.pausa_id)}"`,
                          d.pausadosBloqueado || Boolean(d.ocupado), "");
    } else if (h.no_pausable === undefined) {
      activo = "Sí";
    } else if (d.ocupado === "l" + h.lugar) {
      activo = htmlTrabajando("Apagando…");
    } else if (d.opciones === h.lugar) {
      activo = htmlOpcionesPausa(h);
    } else {
      const motivo = d.pausadosBloqueado ? "Apagar no está disponible: revisá el aviso de pausados" : h.no_pausable;
      activo = htmlInterruptor(true, `data-accion="pausar" data-lugar="${h.lugar}"`,
                               Boolean(motivo) || Boolean(d.ocupado), motivo || "");
    }
  }
  return `<tr class="${clase}">${htmlCeldaLugar(h.lugar)}<td class="hora">${esc(hora)}</td>
    <td>${dias}</td><td>${accion}</td><td>${activo}</td>
    <td><button class="boton chico" data-accion="editar-horario" data-lugar="${h.lugar}"
                aria-label="Editar lugar ${h.lugar}">Editar</button></td></tr>`;
}

// Un apagado que no está en la luz (guardado en la app): misma fila que los demás
function htmlFilaPausada(p, d) {
  const h = p.horario;
  const activo = d.ocupado === "p" + p.id ? htmlTrabajando("Reactivando…")
    : htmlInterruptor(false, `data-accion="reactivar" data-id="${esc(p.id)}"`,
                      d.pausadosBloqueado || Boolean(d.ocupado), "");
  return `<tr class="lugar-pausado apagado">${htmlCeldaLugar("—")}<td class="hora">${esc(h.hora || "—")}</td>
    <td>${h.estado === "activo" ? htmlDias(h) : "—"}</td>
    <td>${htmlResumenAccion(h)}${htmlEstadoPausa(p)}</td>
    <td>${activo}</td><td></td></tr>`;
}

// Todas las filas ordenadas por hora (las que no tienen hora, al final) y,
// en vez de una fila por lugar vacío, una línea con cuántos quedan libres.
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
  const libres = d.lugares.filter((h) => h.estado === "vacio");
  const texto = libres.length === 0 ? "Sin lugares libres"
    : libres.length === 1 ? "1 lugar libre" : `${libres.length} lugares libres`;
  const agregar = libres.length
    ? ` <button class="boton chico" data-accion="editar-horario" data-lugar="${libres[0].lugar}">Agregar</button>`
    : "";
  return filas.map((f) => f.html).join("") +
    `<tr class="libres"><td colspan="6"><span class="tenue">${texto}</span>${agregar}</td></tr>`;
}

function htmlAvisosPausados(d) {
  return d.pausadosAviso ? `<p class="aviso error-horarios" role="alert">${esc(d.pausadosAviso)}</p>` : "";
}

function htmlResumenAccion(h) {
  const muestra = h.color
    ? `<span class="muestra" style="background: rgb(${h.color.map(Number).join(",")})" aria-hidden="true"></span>`
    : "";
  return muestra + esc(h.accion || resumenHorario(h));
}

function htmlHorariosLuz(l) {
  const d = horariosDeLuz[l.id] || { estado: "leyendo" };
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
        <button class="boton chico" data-accion="poner-en-hora">Poner en hora</button>
      </div>
      <p class="aviso">${esc(d.aviso || "")}</p>
      ${htmlAvisosPausados(d)}
      <div class="tabla-desliza">
        <table class="tabla-horarios">
          <thead><tr><th class="lugar">Lugar</th><th>Hora</th><th>Días</th><th>Acción</th><th>Activo</th><th><span class="solo-lector">Editar</span></th></tr></thead>
          <tbody>${filasHorarios(d)}</tbody>
        </table>
      </div>`;
  }
  return `
    <article class="tarjeta horarios-luz" data-horarios="${l.id}">
      <div class="horarios-cabeza">
        <h3>${esc(l.nombre)}</h3>
        <span class="indicador ind-${d.estado === "leyendo" ? "consultando" : d.estado === "error" ? "error" : "apagada"}"><i></i></span>
      </div>
      ${cuerpo}
    </article>`;
}

function dibujarHorarios() {
  const html = luces.filter((l) => l.tieneHorarios).map(htmlHorariosLuz).join("");
  parcharHijos(document.getElementById("horarios"), desdeHtml(html));
}

// Lo que la pantalla guarda de una lectura (también de la que viene después de escribir)
// Tuya: los horarios están en su nube. Solo lectura (se editan en SmartLife).
function htmlHorariosTuya(d) {
  const filas = d.horarios.length
    ? d.horarios.map((h) => {
      // Interruptor de solo lectura: muestra el estado, todavía no cambia nada
      const vencido = h.vencido ? '<span class="tenue">Vencido</span>' : "";
      const activo = typeof h.activo === "boolean"
        ? `<span class="interruptor-fila"><button type="button" role="switch" class="interruptor solo-lectura"
            aria-checked="${h.activo}" disabled title="Solo lectura: se cambia en SmartLife"
            aria-label="${h.activo ? "Activo" : "Apagado"} (solo lectura)"><i></i></button>${vencido}</span>`
        : (vencido || "—");
      const accion = h.otro ? `<span class="tenue">${esc(h.accion)}</span>` : esc(h.accion);
      const apagado = h.vencido || h.activo === false ? "apagado" : "";
      return `<tr class="${apagado}"><td class="hora">${esc(h.hora || "—")}</td>
        <td>${h.sin_dias ? "—" : htmlDias(h)}</td><td>${accion}</td><td>${activo}</td></tr>`;
    }).join("")
    : '<tr class="libres"><td colspan="4"><span class="tenue">No hay horarios en la nube</span></td></tr>';
  return `
    <p class="reloj">Nube de Tuya · solo lectura</p>
    <div class="tabla-desliza">
      <table class="tabla-horarios tabla-tuya">
        <thead><tr><th>Hora</th><th>Días</th><th>Acción</th><th>Activo</th></tr></thead>
        <tbody>${filas}</tbody>
      </table>
    </div>`;
}

function datosHorarios(r) {
  if (r.tipo === "tuya") return { estado: "ok", tipo: "tuya", horarios: r.horarios || [] };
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

function leerHorarios() {
  luces.filter((l) => l.tieneHorarios).forEach(leerHorariosDe); // cada luz por separado
}

document.getElementById("abrir-horarios").addEventListener("click", (e) => {
  const boton = e.currentTarget;
  const abrir = boton.getAttribute("aria-expanded") !== "true";
  boton.setAttribute("aria-expanded", String(abrir));
  document.getElementById("horarios-cuerpo").hidden = !abrir;
  document.getElementById("leer-horarios").hidden = !abrir;
  if (abrir) leerHorarios(); // entrar a la sección = leer
});

document.getElementById("leer-horarios").addEventListener("click", leerHorarios);

// ---------- poner en hora (con confirmación) ----------

const dialogoReloj = document.getElementById("dialogo-reloj");
let relojDe = null; // luz cuyo reloj se va a poner en hora

function abrirPonerEnHora(l) {
  const d = horariosDeLuz[l.id];
  const r = d && d.reloj;
  relojDe = l;
  document.getElementById("reloj-titulo").textContent = "Poner en hora: " + l.nombre;
  document.getElementById("reloj-diferencia").textContent = r && r.controlador
    ? `En la última lectura, el reloj de ${l.nombre} marcaba ${r.controlador} y la compu ${r.compu}: ` +
      `${r.diferencia_min === 0 ? "estaba en hora" : "estaba " + estadoReloj(r.diferencia_min)}.`
    : `En la última lectura, ${l.nombre} no informó su hora.`;
  document.getElementById("reloj-error").textContent = "";
  document.getElementById("reloj-confirmar").disabled = false;
  dialogoReloj.showModal();
}

document.getElementById("horarios").addEventListener("click", (e) => {
  const boton = e.target.closest('[data-accion="poner-en-hora"], [data-accion="editar-horario"], ' +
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
  else abrirEditorHorario(l, Number(boton.dataset.lugar));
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

const dialogoHorario = document.getElementById("dialogo-horario");
const editor = { luz: null, lugar: 0, huella: "", dias: [], accion: "color", revisado: null };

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

function dibujarDiasEditor() {
  document.getElementById("h-dias").innerHTML = editor.dias.map((on, k) =>
    `<button type="button" class="dia-boton" data-dia="${k}" aria-pressed="${on}" title="${NOMBRES_DIAS[k]}"
             aria-label="${NOMBRES_DIAS[k]}">${LETRAS_DIAS[k]}</button>`).join("");
}

function dibujarAccionEditor() {
  const blanco = horariosDeLuz[editor.luz.id].admiteBlanco;
  const opciones = [["color", "Prender con color"], ["como_estaba", "Prender como estaba"],
                    ...(blanco ? [["blanco", "Blanco cálido"]] : []), ["apagar", "Apagar"]];
  document.getElementById("h-accion").innerHTML = opciones.map(([valor, texto]) =>
    `<button type="button" data-valor="${valor}" aria-pressed="${editor.accion === valor}">${texto}</button>`).join("");
  document.getElementById("h-campos-color").hidden = editor.accion !== "color";
  document.getElementById("h-campos-blanco").hidden = editor.accion !== "blanco";
  document.getElementById("h-ayuda-como-estaba").hidden = editor.accion !== "como_estaba";
}

function limpiarRevision() {
  editor.revisado = null; // cualquier cambio obliga a revisar de nuevo antes de escribir
  document.getElementById("horario-resultado").innerHTML = "";
  document.getElementById("horario-error").textContent = "";
}

function abrirEditorHorario(l, lugar) {
  const d = horariosDeLuz[l.id];
  if (!d || d.estado !== "ok") return;
  const actual = d.lugares[lugar - 1];
  // Un lugar desactivado con datos arranca con esos datos (si se entienden)
  const h = actual.estado === "desactivado" && actual.detalle && actual.detalle.estado === "activo"
    ? actual.detalle : actual;
  editor.luz = l;
  editor.lugar = lugar;
  editor.huella = d.huella; // lo que se ve ahora: si la luz cambió, "Revisar" lo detecta
  const [hh, mm] = (h.hora || "07:00").split(":").map(Number);
  document.getElementById("h-hora").value = String(hh).padStart(2, "0");
  document.getElementById("h-minuto").value = String(mm).padStart(2, "0");
  editor.dias = h.dias ? [...h.dias] : h.estado === "vacio" ? Array(7).fill(true) : Array(7).fill(false);
  if (h.estado === "activo" && h.accion === "Apagar") editor.accion = "apagar";
  else if (h.estado === "activo" && h.accion === "Prender (como estaba)") editor.accion = "como_estaba";
  else if (h.estado === "activo" && /^Blanco cálido/.test(h.accion) && d.admiteBlanco) editor.accion = "blanco";
  else editor.accion = "color";
  const color = h.color || [255, 140, 40];
  const mayor = Math.max(...color) || 255;
  document.getElementById("h-color").value = aHex(color.map((c) => Math.round(c * 255 / mayor)));
  document.getElementById("h-brillo").value = h.color ? Math.max(1, Math.round(mayor * 100 / 255)) : 100;
  const nivel = /Blanco cálido (\d+)/.exec(h.accion || "");
  document.getElementById("h-nivel").value = nivel ? Math.max(1, Number(nivel[1])) : 100;
  actualizarValores();
  document.getElementById("horario-titulo").textContent = `Editar lugar ${lugar} · ${l.nombre}`;
  document.getElementById("horario-antes").textContent = "Ahora: " + resumenHorario(actual);
  dibujarDiasEditor();
  dibujarAccionEditor();
  limpiarRevision();
  document.getElementById("horario-revisar").disabled = false;
  dialogoHorario.showModal();
}

function actualizarValores() {
  document.getElementById("h-brillo-valor").textContent = document.getElementById("h-brillo").value + " %";
  document.getElementById("h-nivel-valor").textContent = document.getElementById("h-nivel").value + " %";
}

function horarioDelEditor() {
  const datos = {
    hora: Number(document.getElementById("h-hora").value),
    minuto: Number(document.getElementById("h-minuto").value),
    dias: editor.dias,
    accion: editor.accion,
  };
  if (editor.accion === "color") {
    datos.color = deHex(document.getElementById("h-color").value);
    datos.brillo = Number(document.getElementById("h-brillo").value);
  } else if (editor.accion === "blanco") {
    datos.nivel = Number(document.getElementById("h-nivel").value);
  }
  return datos;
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
function htmlCambios(r, conVerTodos, lugarPedido = editor.lugar) {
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

function htmlRevision(r) {
  const partes = [];
  // El cambio pedido, con la acción escrita completa (por ejemplo "Prender (como estaba)")
  if (r.nuevo) {
    partes.push(`<p class="cambio-pedido">Lugar ${editor.lugar}: ${htmlResumen(r.reemplazado)} ` +
                `<span aria-label="pasa a">→</span> <strong>${htmlResumen(r.nuevo)}</strong></p>`);
  }
  if (r.bloqueos.length) {
    partes.push(`<div class="bloqueo" role="alert"><strong>No se podría escribir.</strong>` +
      r.bloqueos.map((b) => {
        const bytes = (b.bytes || []).map((x) =>
          `<li>Byte ${x.byte} (${esc(x.nombre)}): ${esc(x.antes)} → ${esc(x.despues)}</li>`).join("");
        return `<p>${b.lugar ? `Lugar ${b.lugar}` : "La luz"}${b.horario ? ` (${esc(resumenHorario(b.horario))})` : ""}: ` +
               `${esc(b.motivo)}.</p>${bytes ? `<ul>${bytes}</ul>` : ""}`;
      }).join("") + "</div>");
  }
  if (r.filas.length) partes.push(htmlCambios(r, true));
  if (!r.bloqueos.length && r.huella_plan && r.nuevo) {
    // El botón dice qué pasa. Lo que se escribe es exactamente lo revisado (huella_plan).
    const verbo = r.reemplazado && r.reemplazado.estado === "vacio" ? "Escribir en el" : "Reemplazar";
    partes.push(`<div class="confirmar-escritura">
      <p class="nota-simulacion">Todavía no se mandó nada a la luz. Antes de escribir se guarda un respaldo
        y después se vuelve a leer para verificar.</p>
      <button type="button" class="boton principal" data-accion="escribir-horario">
        ${verbo} lugar ${editor.lugar} (${esc(resumenHorario(r.nuevo))})</button>
    </div>`);
  } else {
    partes.push(`<p class="nota-simulacion">No se mandó nada a la luz.</p>`);
  }
  return partes.join("");
}

document.getElementById("h-dias").addEventListener("click", (e) => {
  const b = e.target.closest("[data-dia]");
  if (!b) return;
  editor.dias[Number(b.dataset.dia)] = !editor.dias[Number(b.dataset.dia)];
  dibujarDiasEditor();
  limpiarRevision();
});

document.getElementById("h-accion").addEventListener("click", (e) => {
  const b = e.target.closest("[data-valor]");
  if (!b) return;
  editor.accion = b.dataset.valor;
  dibujarAccionEditor();
  limpiarRevision();
});

for (const id of ["h-hora", "h-minuto", "h-color", "h-brillo", "h-nivel"]) {
  document.getElementById(id).addEventListener("input", () => {
    actualizarValores();
    limpiarRevision();
  });
}

document.getElementById("horario-cerrar").addEventListener("click", () => dialogoHorario.close());

document.getElementById("form-horario").addEventListener("submit", async (e) => {
  e.preventDefault();
  const l = editor.luz;
  const boton = document.getElementById("horario-revisar");
  limpiarRevision();
  boton.disabled = true;
  document.getElementById("horario-resultado").innerHTML = '<p class="aviso">Leyendo la luz y simulando…</p>';
  try {
    const horario = horarioDelEditor();
    const r = await api(`/api/luces/${l.id}/horarios/revisar`,
                        { lugar: editor.lugar, huella: editor.huella, horario });
    editor.revisado = { horario, huellaPlan: r.huella_plan, revision: r };
    document.getElementById("horario-resultado").innerHTML = htmlRevision(r);
  } catch (err) {
    document.getElementById("horario-resultado").innerHTML = "";
    document.getElementById("horario-error").textContent = err.message;
    if (err.estado === 409) leerHorariosDe(l); // la tabla de atrás muestra lo nuevo
  }
  boton.disabled = false;
});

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
function htmlDespuesDeEscribir(r, revision, lugarPedido = editor.lugar) {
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
document.getElementById("horario-resultado").addEventListener("click", alternarVerTodos);

document.getElementById("horario-resultado").addEventListener("click", async (e) => {
  const boton = e.target.closest('[data-accion="escribir-horario"]');
  if (!boton || !editor.revisado) return;
  const l = editor.luz;
  const revisado = editor.revisado;
  boton.disabled = true;
  document.getElementById("horario-revisar").disabled = true;
  boton.textContent = "Escribiendo…";
  let r;
  try {
    r = await api(`/api/luces/${l.id}/horarios/escribir`, {
      lugar: editor.lugar, huella: editor.huella, horario: revisado.horario, huella_plan: revisado.huellaPlan,
    });
  } catch (err) {
    // No se escribió nada (cambió la luz, no se pudo respaldar, etc.)
    limpiarRevision();
    document.getElementById("horario-error").textContent = err.message;
    document.getElementById("horario-revisar").disabled = false;
    if (err.estado === 409) leerHorariosDe(l);
    return;
  }
  const { ok, texto } = textoEscritura(r);
  const d = horariosDeLuz[l.id];
  if (r.lugares && d) {
    // La tabla muestra lo que se leyó después de escribir
    Object.assign(d, datosHorarios(r));
    editor.huella = r.huella;
  }
  if (d) d.aviso = texto;
  dibujarHorarios();
  editor.revisado = null;
  document.getElementById("horario-resultado").innerHTML =
    `<p class="${ok ? "escritura-ok" : "bloqueo"}" role="status">${esc(texto)}</p>` +
    htmlDespuesDeEscribir(r, revisado.revision);
  document.getElementById("horario-revisar").disabled = false;
  if (!r.lugares) leerHorariosDe(l);
});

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
  if (!e.target.closest('.opciones-pausa, [data-accion="pausar"]')) cerrarOpcionesPausa();
});

// Solo si algo frenó el cambio: qué pasó, en un diálogo
function mostrarProblema(titulo, texto, bloqueos, alSeguir = null) {
  seguirPausa = alSeguir;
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
    luces.push({ id: l.id, nombre: l.nombre, blanco: l.blanco, tieneColor: l.tiene_color,
                 tieneHorarios: l.tiene_horarios,
                 controles: null, pedido: {}, estado: "consultando", aviso: "", version: 0 });
  }
  luces.forEach(dibujarLuz);
  // La sección Horarios aparece si alguna luz tiene; no se lee hasta desplegarla
  document.getElementById("seccion-horarios").hidden = !luces.some((l) => l.tieneHorarios);
  if (luces.some((l) => l.tieneHorarios)) avisarPausadosVencidos();
  cargarMoods();
  cargarGrupos();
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
