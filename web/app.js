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
  if (!resp.ok) throw new ErrorApi(cuerpo.error || "Error", resp.status);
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

const ICONO_LUZ =
  '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18h6M10 21h4"/>' +
  '<path d="M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.3 1.1 2.2h5c0-.9.4-1.6 1.1-2.2A6 6 0 0 0 12 3z"/></svg>';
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
      <span class="control-titulo"><span>Tono</span><span>${sinDato ? "sin dato" : ""}</span></span>
      <input type="range" class="tono ${sinDato ? "sin-dato" : ""}" data-accion="${accion}" data-barra="tono"
             min="0" max="360" value="${ts.tono ?? 0}" aria-label="Tono de ${esc(nombre)}" ${dis}>
    </label>
    <label class="control">
      <span class="control-titulo"><span>Saturación</span><span>${sinDato ? "sin dato" : ""}</span></span>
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
  if (luz.estado === "no-responde") return { clase: "no-responde", texto: "No responde" };
  if (luz.estado === "error") return { clase: "error", texto: "Error" };
  if (!luz.controles) return { clase: "consultando", texto: "Consultando…" };
  return vista(luz).encendida ? { clase: "prendida", texto: "Prendida" } : { clase: "apagada", texto: "Apagada" };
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
  const estilo = prendida ? estiloPrendida(rgb) : "";
  // Sin respuesta, el ícono queda gris y deshabilitado
  const icono = rgb && !sinRespuesta ? estiloIcono(rgb) : "";
  const brillo = c && c.brillo != null ? c.brillo : null;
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
        <span class="control-titulo"><span>Cálida</span><span>Fría</span></span>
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
                  aria-label="${prendida ? "Apagar" : "Prender"} ${esc(luz.nombre)}" ${bloqueada ? "disabled" : ""}>${ICONO_LUZ}</button>
          <span class="indicador ind-${vis.clase}"><i></i>${vis.texto}</span>
        </div>
        <div class="luz-titulo">
          <h3>${esc(luz.nombre)}</h3>
          ${extra.trim() ? htmlFlecha(clave, idExtra, luz.nombre) : ""}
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
  const nombres = g.luces.join(" · ");
  const resumen = prendido ? `${prendidas.length} de ${g.luces.length} prendidas` : "Apagado";
  const clave = "grupo:" + g.nombre;
  const idExtra = "mas-grupo-" + i;
  const extra = suyas.some((l) => l.tieneColor)
    ? htmlTonoSat("grupo-color", tonoSatDe(promedio, elegidoGrupo[g.nombre]), false, g.nombre)
    : "";
  return `
    <article class="tarjeta grupo ${prendido ? "prendida" : ""}" data-grupo="${i}" data-prendido="${prendido}"
             style="${prendido ? estiloPrendida(promedio) : ""}">
      ${htmlNivel(brillo, g.nombre, false)}
      <div class="grupo-fila">
        <button class="icono" style="${prendido && promedio ? estiloIcono(promedio) : ""}" data-accion="grupo-interruptor"
                aria-label="${prendido ? "Apagar" : "Prender"} ${esc(g.nombre)}">${ICONO_LUZ}</button>
        <div class="grupo-nombre">
          <h3>${esc(g.nombre)}</h3>
          <p class="grupo-luces">${esc(resumen)} · ${esc(nombres)}</p>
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

function htmlLugar(h) {
  let hora = h.hora || "—";
  let dias = "—";
  let accion;
  let activo;
  if (h.estado === "vacio") {
    accion = '<span class="tenue">Vacío</span>';
    activo = "No";
  } else if (h.estado === "no-interpretado") {
    accion = `<span class="no-interpretado">No se pudo interpretar</span> <span class="tenue">(${esc(h.motivo)})</span>`;
    activo = "—";
  } else {
    dias = htmlDias(h);
    const muestra = h.color
      ? `<span class="muestra" style="background: rgb(${h.color.map(Number).join(",")})" aria-hidden="true"></span>`
      : "";
    accion = muestra + esc(h.accion);
    activo = "Sí";
  }
  return `<tr class="lugar-${esc(h.estado)}"><td>${h.lugar}</td><td class="hora">${esc(hora)}</td>
    <td>${dias}</td><td>${accion}</td><td>${activo}</td></tr>`;
}

function htmlHorariosLuz(l) {
  const d = horariosDeLuz[l.id] || { estado: "leyendo" };
  let cuerpo;
  if (d.estado === "leyendo") {
    cuerpo = '<p class="aviso">Leyendo…</p>';
  } else if (d.estado === "error") {
    cuerpo = `<p class="aviso error-horarios">${esc(d.error)}</p>`;
  } else {
    cuerpo = `
      <div class="reloj-fila">
        <p class="reloj">${esc(textoReloj(d.reloj))}</p>
        <button class="boton chico" data-accion="poner-en-hora">Poner en hora</button>
      </div>
      <p class="aviso">${esc(d.aviso || "")}</p>
      <div class="tabla-desliza">
        <table class="tabla-horarios">
          <thead><tr><th>Lugar</th><th>Hora</th><th>Días</th><th>Acción</th><th>Activo</th></tr></thead>
          <tbody>${d.lugares.map(htmlLugar).join("")}</tbody>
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

async function leerHorariosDe(l) {
  const version = (horariosDeLuz[l.id]?.version || 0) + 1;
  horariosDeLuz[l.id] = { estado: "leyendo", version };
  dibujarHorarios();
  let nuevo;
  try {
    const r = await api(`/api/luces/${l.id}/horarios`);
    nuevo = { estado: "ok", lugares: r.lugares, reloj: r.reloj, version };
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
  const boton = e.target.closest('[data-accion="poner-en-hora"]');
  if (!boton) return;
  const id = Number(boton.closest("[data-horarios]").dataset.horarios);
  const l = luces.find((x) => x.id === id);
  if (l) abrirPonerEnHora(l);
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

// ---------- arranque ----------

async function iniciar() {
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
