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

const luces = []; // {id, nombre, blanco, tieneColor, controles, pedido, estado, aviso, version}
let grupos = [];
const avisoGrupo = {}; // nombre del grupo -> texto
const pedidoGrupo = {}; // nombre del grupo -> valores puestos mientras la orden está en camino
let moods = [];
let moodAplicando = null; // nombre del mood que se está aplicando
let moodActivo = null; // último mood aplicado sin fallas (se resalta hasta que toques otra cosa)
let leyendoParaMood = false;
let arrastrando = null; // deslizante que se está moviendo: no redibujamos su tarjeta
const pendientes = new Set();

const ICONO_LUZ =
  '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18h6M10 21h4"/>' +
  '<path d="M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.3 1.1 2.2h5c0-.9.4-1.6 1.1-2.2A6 6 0 0 0 12 3z"/></svg>';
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
  return `--fondo-luz: linear-gradient(180deg, rgb(${claro}) 0%, rgb(${base}) 55%, rgb(${oscuro}) 100%); --texto-luz: ${texto};`;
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
  const icono = rgb ? `--color-icono: rgb(${rgb}); --texto-icono: ${esClaro(rgb) ? "#2a2419" : "#fff"};` : "";
  const brillo = c && c.brillo != null ? c.brillo : null;
  const puedeColor = luz.tieneColor && !enBlanco && !bloqueada;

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

  return `
    <article class="${clases}" data-luz="${luz.id}" style="${estilo}">
      <div class="luz-cuerpo">
        <div class="luz-cabeza">
          <button class="icono" style="${icono}" data-accion="elegir-color" ${puedeColor ? "" : "disabled"}
                  title="${puedeColor ? "Elegir color" : enBlanco ? "En blanco: pasá a Color para elegir un color" : ""}"
                  aria-label="Elegir color de ${esc(luz.nombre)}">${ICONO_LUZ}</button>
          <span class="indicador ind-${vis.clase}"><i></i>${vis.texto}</span>
        </div>
        <h3>${esc(luz.nombre)}</h3>
        <div class="controles">
          ${modo}
          <label class="control">
            <span class="control-titulo"><span>Brillo</span><span>${brillo == null && luz.estado === "ok" ? "sin dato" : ""}</span></span>
            <input type="range" data-accion="brillo" min="1" max="100" value="${brillo ?? 100}"
                   aria-label="Brillo de ${esc(luz.nombre)}" ${bloqueada ? "disabled" : ""}>
          </label>
        </div>
        <p class="aviso">${esc(luz.aviso || "")}</p>
      </div>
      <div class="luz-pie">
        <span class="valor" data-valor-brillo>${brillo == null ? "—" : brillo + "%"}</span>
        <button class="interruptor" role="switch" data-accion="interruptor" aria-checked="${prendida}"
                aria-label="Prender o apagar ${esc(luz.nombre)}" ${bloqueada ? "disabled" : ""}></button>
      </div>
      <input type="color" hidden data-accion="color" value="${aHex(rgb || [255, 255, 255])}">
    </article>`;
}

function dibujarLuz(luz) {
  const viejo = document.querySelector(`[data-luz="${luz.id}"]`);
  if (viejo && arrastrando && viejo.contains(arrastrando)) {
    pendientes.add("luz:" + luz.id);
    return;
  }
  const plantilla = document.createElement("template");
  plantilla.innerHTML = htmlLuz(luz).trim();
  const nuevo = plantilla.content.firstElementChild;
  if (viejo) viejo.replaceWith(nuevo);
  else document.getElementById("luces").append(nuevo);
}

function dibujarResumen() {
  const conocidas = luces.filter((l) => l.controles && l.estado === "ok");
  const prendidas = conocidas.filter((l) => l.controles.encendida).length;
  const consultando = luces.some((l) => l.estado === "consultando");
  document.getElementById("resumen").textContent =
    (prendidas === 1 ? "1 luz prendida" : `${prendidas} luces prendidas`) +
    ` de ${luces.length}` + (consultando ? " · consultando…" : "");
}

async function leerLuz(luz) {
  const version = luz.version;
  luz.estado = "consultando";
  dibujarLuz(luz);
  dibujarResumen();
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

async function ordenLuz(luz, accion, datos = {}) {
  soltarMoodActivo();
  luz.version++;
  const version = luz.version;
  luz.pedido = { ...luz.pedido, ...pedidoDe(accion, datos) }; // el control queda donde lo pusiste
  luz.estado = "consultando";
  luz.aviso = "";
  dibujarLuz(luz);
  try {
    const r = await api(`/api/luces/${luz.id}/${accion}`, datos);
    if (luz.version !== version) return; // hay una orden más nueva: ella decide
    luz.estado = "ok";
    if (r.controles) {
      luz.controles = r.controles; // el valor real: si coincide con el tuyo, no cambia nada
    } else {
      luz.controles = { ...luz.controles, ...luz.pedido }; // la orden salió, pero no se pudo releer
      luz.aviso = "Hecho, pero no se pudo volver a leer la luz";
    }
    luz.pedido = {};
  } catch (e) {
    if (luz.version !== version) return;
    luz.pedido = {}; // falló: vuelve al valor real
    if (e.estado === 503) {
      luz.estado = "no-responde";
    } else {
      luz.estado = luz.controles ? "ok" : "error";
      luz.aviso = e.message;
    }
  }
  actualizar(luz);
}

function actualizar(luz) {
  dibujarLuz(luz);
  dibujarGrupos();
  dibujarResumen();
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
  return `
    <article class="tarjeta grupo ${prendido ? "prendida" : ""}" data-grupo="${i}" style="${prendido ? estiloPrendida(promedio) : ""}">
      <div class="grupo-fila">
        <div class="grupo-nombre">
          <h3>${esc(g.nombre)}</h3>
          <p class="grupo-luces">${esc(resumen)} · ${esc(nombres)}</p>
        </div>
        <button class="redondo" data-accion="grupo-elegir-color" title="Color para todo el grupo" aria-label="Color de ${esc(g.nombre)}">
          <span class="muestra"></span>
        </button>
        <button class="redondo" data-accion="grupo-editar" title="Editar grupo" aria-label="Editar ${esc(g.nombre)}">${ICONO_MAS}</button>
        <button class="interruptor" role="switch" data-accion="grupo-interruptor" aria-checked="${prendido}"
                aria-label="Prender o apagar ${esc(g.nombre)}"></button>
      </div>
      <input type="range" data-accion="grupo-brillo" min="1" max="100" value="${brillo}" aria-label="Brillo de ${esc(g.nombre)}">
      <p class="aviso">${esc(avisoGrupo[g.nombre] || "")}</p>
      <input type="color" hidden data-accion="grupo-color" value="${aHex(promedio || [255, 255, 255])}">
    </article>`;
}

function dibujarGrupos() {
  const caja = document.getElementById("grupos");
  if (arrastrando && caja.contains(arrastrando)) {
    pendientes.add("grupos");
    return;
  }
  caja.innerHTML = grupos.length
    ? grupos.map(htmlGrupo).join("")
    : '<p class="grupo-vacio">Todavía no hay grupos. Creá uno con el botón +.</p>';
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
  } catch (e) {
    avisoGrupo[g.nombre] = e.message;
  }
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

function htmlMood(m, i) {
  const aplicando = moodAplicando === m.nombre;
  const clases = ["mood", moodActivo === m.nombre ? "activo" : "", aplicando ? "aplicando" : ""].join(" ");
  let estado = "";
  if (aplicando) estado = '<span class="mood-estado">Aplicando…</span>';
  else if (m.faltan.length) estado = `<span class="mood-estado falta">Falta: ${esc(m.faltan.join(", "))}</span>`;
  return `
    <article class="${clases}" data-mood="${i}">
      <button class="mood-boton" data-accion="mood-aplicar" ${moodAplicando ? "disabled" : ""}
              aria-label="Aplicar el mood ${esc(m.nombre)}">
        <span class="mood-circulo" style="background: ${fondoCirculo(m)}" aria-hidden="true"></span>
        <span class="mood-nombre">${esc(m.nombre)}</span>
        ${estado}
      </button>
      <button class="redondo mood-mas" data-accion="mood-editar" title="Renombrar o borrar"
              aria-label="Editar el mood ${esc(m.nombre)}">${ICONO_MAS}</button>
    </article>`;
}

function dibujarMoods() {
  const nuevo = `
    <article class="mood nuevo">
      <button class="mood-boton" data-accion="mood-nuevo" ${leyendoParaMood ? "disabled" : ""}>
        <span class="mood-circulo" aria-hidden="true">${ICONO_SUMAR}</span>
        <span class="mood-nombre">${leyendoParaMood ? "Leyendo luces…" : "Guardar mood"}</span>
      </button>
    </article>`;
  document.getElementById("moods").innerHTML = moods.map(htmlMood).join("") + nuevo;
}

function resultadoMoods(texto) {
  document.getElementById("resultado-moods").textContent = texto;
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
  dibujarMoods();
}

async function aplicarMood(m) {
  moodAplicando = m.nombre;
  moodActivo = null;
  resultadoMoods("");
  dibujarMoods();
  // Las tarjetas de sus luces muestran enseguida los valores del mood
  const afectadas = luces.filter((l) => m.luces[l.nombre]);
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
  } catch (e) {
    resultadoMoods(`${m.nombre}: ${e.message}`);
  }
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
    case "elegir-color":
      tarjeta.querySelector('input[data-accion="color"]').click();
      break;
    case "modo":
      if (el.getAttribute("aria-pressed") !== "true") ordenLuz(luz, "modo", { valor: el.dataset.valor });
      break;
    case "grupo-interruptor":
      ordenGrupo(grupo, el.getAttribute("aria-checked") === "true" ? "apagar" : "encender");
      break;
    case "grupo-elegir-color":
      tarjeta.querySelector('input[data-accion="grupo-color"]').click();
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
    case "brillo":
      ordenLuz(luz, "brillo", { valor: Number(el.value) });
      break;
    case "temperatura":
      ordenLuz(luz, "temperatura", { valor: Number(el.value) });
      break;
    case "color":
      ordenLuz(luz, "color", { color: el.value });
      break;
    case "grupo-brillo":
      ordenGrupo(grupo, "brillo", { valor: Number(el.value) });
      break;
    case "grupo-color":
      ordenGrupo(grupo, "color", { color: el.value });
      break;
  }
});

// Mientras movés un deslizante, el número se actualiza sin mandar nada
document.addEventListener("input", (e) => {
  if (e.target.dataset.accion !== "brillo") return;
  const valor = e.target.closest("[data-luz]").querySelector("[data-valor-brillo]");
  if (valor) valor.textContent = e.target.value + "%";
});

document.addEventListener("pointerdown", (e) => {
  if (e.target.matches('input[type="range"]')) arrastrando = e.target;
});
document.addEventListener("pointerup", () => {
  if (!arrastrando) return;
  // Esperamos al "change" del deslizante antes de redibujar lo que quedó pendiente
  setTimeout(() => {
    arrastrando = null;
    for (const p of pendientes) {
      if (p === "grupos") dibujarGrupos();
      else dibujarLuz(luces.find((l) => "luz:" + l.id === p));
    }
    pendientes.clear();
  }, 0);
});

// ---------- arranque ----------

async function iniciar() {
  let lista;
  try {
    lista = await api("/api/luces");
  } catch (e) {
    document.getElementById("resumen").textContent =
      e.estado === 403 ? "Abrí la app con python app.py" : "No se pudo conectar con la app";
    return;
  }
  for (const l of lista) {
    luces.push({ id: l.id, nombre: l.nombre, blanco: l.blanco, tieneColor: l.tiene_color,
                 controles: null, pedido: {}, estado: "consultando", aviso: "", version: 0 });
  }
  luces.forEach(dibujarLuz);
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
