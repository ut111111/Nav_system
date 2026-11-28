/* Google Maps-Inspired NIT Kurukshetra & Place-Agnostic Navigation UI */

const state = {
  places: [],
  currentPlaceId: "nit_kurukshetra",
  place: null,
  originId: "",
  destId: "",
  mode: "walk",
  avoidConstruction: false,
  route: null,
  activeView: "directions", // 'directions' | 'events' | 'roads'
  panelOpen: true,
  selectedPopup: null,
  view: { x: 0, y: 0, scale: 1 },
  pan: { active: false, startX: 0, startY: 0, origX: 0, origY: 0 },
};

const els = {
  mainPanel: document.getElementById("mainPanel"),
  togglePanelBtn: document.getElementById("togglePanelBtn"),
  openDirectionsBtn: document.getElementById("openDirectionsBtn"),
  placeTitle: document.getElementById("placeTitle"),
  placeSubtitle: document.getElementById("placeSubtitle"),
  placeSwitcher: document.getElementById("placeSwitcher"),
  originSelect: document.getElementById("originSelect"),
  destSelect: document.getElementById("destSelect"),
  swapBtn: document.getElementById("swapBtn"),
  avoidConstructionChk: document.getElementById("avoidConstructionChk"),
  etaText: document.getElementById("etaText"),
  distanceArrivalText: document.getElementById("distanceArrivalText"),
  summaryBadges: document.getElementById("summaryBadges"),
  routeComparison: document.getElementById("routeComparison"),
  routeWarnings: document.getElementById("routeWarnings"),
  stepsList: document.getElementById("stepsList"),
  eventsList: document.getElementById("eventsList"),
  roadsList: document.getElementById("roadsList"),
  eventsTabCount: document.getElementById("eventsTabCount"),
  roadsTabCount: document.getElementById("roadsTabCount"),
  roadsCountLabel: document.getElementById("roadsCountLabel"),
  roadSearchInput: document.getElementById("roadSearchInput"),
  quickSearchInput: document.getElementById("quickSearchInput"),
  quickSearchResults: document.getElementById("quickSearchResults"),
  campusSvg: document.getElementById("campusSvg"),
  viewportGroup: document.getElementById("viewportGroup"),
  layerZones: document.getElementById("layerZones"),
  layerEdges: document.getElementById("layerEdges"),
  layerRoute: document.getElementById("layerRoute"),
  layerBuildings: document.getElementById("layerBuildings"),
  layerPins: document.getElementById("layerPins"),
  mapPopup: document.getElementById("mapPopup"),
  popupContent: document.getElementById("popupContent"),
  closePopupBtn: document.getElementById("closePopupBtn"),
  chipDirections: document.getElementById("chipDirections"),
  chipEvents: document.getElementById("chipEvents"),
  chipRoads: document.getElementById("chipRoads"),
  backFromEventsBtn: document.getElementById("backFromEventsBtn"),
  backFromRoadsBtn: document.getElementById("backFromRoadsBtn"),
  toggleAddEventBtn: document.getElementById("toggleAddEventBtn"),
  addEventForm: document.getElementById("addEventForm"),
  cancelAddEventBtn: document.getElementById("cancelAddEventBtn"),
  evTitle: document.getElementById("evTitle"),
  evNode: document.getElementById("evNode"),
  evTime: document.getElementById("evTime"),
  evCategory: document.getElementById("evCategory"),
  evNotes: document.getElementById("evNotes"),
  importModal: document.getElementById("importModal"),
  openImportModalBtn: document.getElementById("openImportModalBtn"),
  closeImportModalBtn: document.getElementById("closeImportModalBtn"),
  cancelImportBtn: document.getElementById("cancelImportBtn"),
  submitImportBtn: document.getElementById("submitImportBtn"),
  placeFileInput: document.getElementById("placeFileInput"),
  placeJsonInput: document.getElementById("placeJsonInput"),
  importError: document.getElementById("importError"),
};

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}, text = null) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v !== undefined && v !== null) el.setAttribute(k, String(v));
  }
  if (text !== null) el.textContent = text;
  return el;
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function getAllNamedNodes() {
  if (!state.place) return [];
  return state.place.nodes.filter((n) => !n.hidden);
}

/* Google Maps-inspired subtle architectural tints */
function categoryColors(node) {
  const cat = (node.category || "").toLowerCase();
  if (cat.includes("hostel")) return { fill: "#fef3c7", stroke: "#d97706" };
  if (cat.includes("admin")) return { fill: "#ffedd5", stroke: "#ea580c" };
  if (cat.includes("department") || cat.includes("academic")) return { fill: "#e8f0fe", stroke: "#4285f4" };
  if (cat.includes("medical")) return { fill: "#fce8e6", stroke: "#d93025" };
  if (cat.includes("parking")) return { fill: "#e8eaed", stroke: "#80868b" };
  if (cat.includes("gate")) return { fill: "#e6f4ea", stroke: "#188038" };
  if (cat.includes("landmark") || cat.includes("auditorium")) return { fill: "#fef7e0", stroke: "#f29900" };
  if (cat.includes("sports")) return { fill: "#e6f4ea", stroke: "#188038" };
  return { fill: "#f3e8fd", stroke: "#8430ce" };
}

async function init() {
  bindEvents();
  const listData = await apiFetch("/api/places");
  state.places = listData.places;
  renderPlaceSwitcher();
  await loadPlace(state.currentPlaceId);
}

function renderPlaceSwitcher() {
  els.placeSwitcher.innerHTML = "";
  for (const p of state.places) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.name;
    if (p.id === state.currentPlaceId) opt.selected = true;
    els.placeSwitcher.appendChild(opt);
  }
}

async function loadPlace(placeId, preserveSelections = false) {
  state.currentPlaceId = placeId;
  state.place = await apiFetch(`/api/places/${encodeURIComponent(placeId)}`);

  els.placeTitle.textContent = state.place.place.name;
  els.placeSubtitle.textContent = state.place.place.subtitle || "";

  const named = getAllNamedNodes();
  if (!preserveSelections || !named.some((n) => n.id === state.originId)) {
    state.originId = state.place.place.defaultOriginId || (named[0]?.id ?? "");
  }
  if (!preserveSelections || !named.some((n) => n.id === state.destId)) {
    const activeEvent = state.place.events.find((e) => e.active);
    state.destId = activeEvent ? activeEvent.node_id : (named[1]?.id ?? state.originId);
  }

  populateLocationSelects();
  updateStatusCounters();
  renderEventsList();
  renderRoadsList();
  if (!preserveSelections) fitMapToBounds();
  await refreshRoute();
}

function populateLocationSelects() {
  const nodes = getAllNamedNodes().sort((a, b) => a.label.localeCompare(b.label));
  const fillSelect = (selectEl, selectedVal) => {
    selectEl.innerHTML = "";
    for (const n of nodes) {
      const opt = document.createElement("option");
      opt.value = n.id;
      opt.textContent = `${n.label} (${n.category})`;
      if (n.id === selectedVal) opt.selected = true;
      selectEl.appendChild(opt);
    }
  };
  fillSelect(els.originSelect, state.originId);
  fillSelect(els.destSelect, state.destId);
  fillSelect(els.evNode, state.destId);
}

function updateStatusCounters() {
  const activeEvents = state.place.events.filter((e) => e.active).length;
  const closedCount = state.place.edges.filter((e) => e.status === "closed").length;
  const conCount = state.place.edges.filter((e) => e.status === "under_construction").length;
  els.eventsTabCount.textContent = String(activeEvents);
  els.roadsTabCount.textContent = String(closedCount + conCount);
  els.roadsCountLabel.textContent = `${state.place.edges.length} segments`;
}

async function refreshRoute() {
  if (!state.originId || !state.destId) return;
  const qs = new URLSearchParams({
    place_id: state.currentPlaceId,
    from: state.originId,
    to: state.destId,
    mode: state.mode,
    avoid_construction: String(state.avoidConstruction),
  });
  state.route = await apiFetch(`/api/route?${qs.toString()}`);
  renderRouteSummary();
  renderStepsList();
  renderMap();
}

function renderRouteSummary() {
  const r = state.route;
  if (!r) return;

  if (!r.reachable) {
    els.etaText.textContent = "Blocked";
    els.etaText.style.color = "var(--gmap-red)";
    els.distanceArrivalText.textContent = "No open route available";
    els.summaryBadges.innerHTML = `<span class="pill pill-closed">Closed</span>`;
    els.routeComparison.classList.add("hidden");
    els.routeWarnings.classList.remove("hidden");
    els.routeWarnings.innerHTML = r.warnings
      .map((w) => `<div class="warning-item blocked">⛔ ${escapeHtml(w)}</div>`)
      .join("");
    return;
  }

  const etaArrival = new Date(Date.now() + r.estimated_time_seconds * 1000);
  const arrivalStr = etaArrival.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  els.etaText.textContent = r.estimated_time_text;
  els.etaText.style.color = "var(--gmap-green)";
  els.distanceArrivalText.textContent = `(${r.total_distance_m} m) • ETA ${arrivalStr}`;

  els.summaryBadges.innerHTML = r.accessible_verified
    ? `<span class="pill pill-ok">♿ Step-Free</span>`
    : `<span class="pill pill-warn">Has Stairs</span>`;

  if (r.comparison) {
    els.routeComparison.classList.remove("hidden");
    els.routeComparison.textContent = `♿ Step-free detour (+${r.comparison.detour_m} m vs standard ${r.comparison.baseline_time_text} walk): ${r.comparison.reason}`;
  } else {
    els.routeComparison.classList.add("hidden");
  }

  if (r.warnings.length > 0) {
    els.routeWarnings.classList.remove("hidden");
    els.routeWarnings.innerHTML = r.warnings
      .map((w) => `<div class="warning-item">⚠️ ${escapeHtml(w)}</div>`)
      .join("");
  } else {
    els.routeWarnings.classList.add("hidden");
  }
}

function renderStepsList() {
  const r = state.route;
  if (!r || !r.reachable) {
    els.stepsList.innerHTML = `<li class="step-item">Reopen a blocked road in <strong>Road Status</strong> or switch travel mode.</li>`;
    return;
  }

  els.stepsList.innerHTML = r.steps
    .map((s) => {
      const badge = s.status === "under_construction"
        ? `<span class="step-badge-warn">🚧 Construction</span>`
        : s.step_free
        ? `<span class="step-badge-ok">✓ Step-free</span>`
        : `<span class="step-badge-warn">🪜 Stairs</span>`;
      return `
        <li class="step-item">
          <div><strong>${escapeHtml(s.instruction)}</strong></div>
          <div class="step-meta">
            <span>${s.distance_m} m</span>
            <span>•</span>
            <span>${escapeHtml(s.time_text)}</span>
            <span>•</span>
            ${badge}
          </div>
        </li>
      `;
    })
    .join("");
}

function renderEventsList() {
  const nodesById = Object.fromEntries(state.place.nodes.map((n) => [n.id, n]));
  const events = state.place.events;
  if (!events.length) {
    els.eventsList.innerHTML = `<p class="muted-text">No campus events scheduled.</p>`;
    return;
  }

  els.eventsList.innerHTML = events
    .map((ev) => {
      const venue = nodesById[ev.node_id]?.label || ev.node_id;
      return `
        <div class="item-card">
          <div class="item-card-head">
            <div>
              <p class="item-title">${escapeHtml(ev.title)}</p>
              <div class="item-sub">📍 ${escapeHtml(venue)} • ${escapeHtml(ev.date_time || "Scheduled")}</div>
            </div>
            <span class="pill ${ev.active ? "pill-event" : "pill-neutral"}">${escapeHtml(ev.category)}</span>
          </div>
          ${ev.notes ? `<div class="item-sub">${escapeHtml(ev.notes)}</div>` : ""}
          <div class="item-actions">
            <button class="btn btn-primary btn-xs" onclick="navigateToEvent('${ev.node_id}')">🧭 Directions</button>
            <button class="btn btn-ghost btn-xs" onclick="toggleEvent('${ev.id}', ${!ev.active})">
              ${ev.active ? "End Event" : "Reactivate"}
            </button>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderRoadsList() {
  const q = (els.roadSearchInput.value || "").trim().toLowerCase();
  const nodesById = Object.fromEntries(state.place.nodes.map((n) => [n.id, n]));
  const edges = state.place.edges
    .filter((e) => {
      if (!q) return true;
      const fromName = (nodesById[e.from]?.label || "").toLowerCase();
      const toName = (nodesById[e.to]?.label || "").toLowerCase();
      return (e.name || "").toLowerCase().includes(q) || e.id.toLowerCase().includes(q) || fromName.includes(q) || toName.includes(q);
    })
    .sort((a, b) => {
      const rank = { closed: 0, under_construction: 1, open: 2 };
      return rank[a.status] - rank[b.status] || (a.name || "").localeCompare(b.name || "");
    });

  els.roadsList.innerHTML = edges
    .map((e) => {
      const statusPill =
        e.status === "closed"
          ? `<span class="pill pill-closed">Closed (Not Open)</span>`
          : e.status === "under_construction"
          ? `<span class="pill pill-warn">Under Construction</span>`
          : `<span class="pill pill-ok">Open</span>`;

      const fromLabel = nodesById[e.from]?.shortLabel || nodesById[e.from]?.label || e.from;
      const toLabel = nodesById[e.to]?.shortLabel || nodesById[e.to]?.label || e.to;
      const reasonLine = e.closure_reason ? `<div class="item-sub">Note: ${escapeHtml(e.closure_reason)}</div>` : "";
      return `
        <div class="item-card">
          <div class="item-card-head">
            <div>
              <p class="item-title">${escapeHtml(e.name || e.id)}</p>
              <div class="item-sub">${escapeHtml(fromLabel)} ↔ ${escapeHtml(toLabel)} • ${e.surface === "stairs" ? "🪜 Stairs" : "🛤️ Paved"}</div>
            </div>
            ${statusPill}
          </div>
          ${reasonLine}
          <div class="item-actions">
            <button class="btn btn-ok btn-xs" onclick="quickSetEdgeStatus('${e.id}', 'open')">Open</button>
            <button class="btn btn-warn btn-xs" onclick="quickSetEdgeStatus('${e.id}', 'under_construction')">Construction</button>
            <button class="btn btn-danger btn-xs" onclick="quickSetEdgeStatus('${e.id}', 'closed')">Close Route</button>
          </div>
        </div>
      `;
    })
    .join("");
}

window.navigateToEvent = async function (nodeId) {
  state.destId = nodeId;
  els.destSelect.value = nodeId;
  switchView("directions");
  await refreshRoute();
  fitMapToBounds();
};

window.toggleEvent = async function (eventId, active) {
  await apiFetch(`/api/events/${encodeURIComponent(eventId)}`, {
    method: "PATCH",
    body: JSON.stringify({ place_id: state.currentPlaceId, active }),
  });
  await loadPlace(state.currentPlaceId, true);
};

window.quickSetEdgeStatus = async function (edgeId, status) {
  let reason = "";
  if (status === "closed") {
    reason = window.prompt("Optional closure reason (e.g. Under construction):", "Under construction — route closed") || "Flagged closed";
  } else if (status === "under_construction") {
    reason = window.prompt("Optional construction note:", "Maintenance work in progress") || "Active maintenance";
  }
  await apiFetch(`/api/edges/${encodeURIComponent(edgeId)}/status`, {
    method: "PATCH",
    body: JSON.stringify({
      place_id: state.currentPlaceId,
      status,
      closure_reason: reason,
    }),
  });
  await loadPlace(state.currentPlaceId, true);
  if (state.selectedPopup?.kind === "edge" && state.selectedPopup.id === edgeId) {
    openEdgePopup(edgeId);
  }
};

function renderMap() {
  if (!state.place) return;
  const nodesById = Object.fromEntries(state.place.nodes.map((n) => [n.id, n]));
  const activeRouteEdges = new Set(state.route?.path_edge_ids || []);
  const activeEventNodes = new Set(state.place.events.filter((e) => e.active).map((e) => e.node_id));

  // 1. Zones (Google Maps soft terrain & parks)
  els.layerZones.innerHTML = "";
  for (const z of state.place.zones || []) {
    const fillMap = {
      campus: "#f8f7f3",
      sports: "#ccebc5",
      lawn: "#c8e6c9",
      external: "#eaedef",
      external_green: "#dcedc8",
    };
    const strokeMap = {
      campus: "#d2c8b0",
      sports: "#81c784",
      lawn: "#81c784",
      external: "#dadce0",
      external_green: "#aed581",
    };
    els.layerZones.appendChild(
      svgEl("rect", {
        x: z.x,
        y: z.y,
        width: z.width,
        height: z.height,
        rx: 10,
        fill: fillMap[z.type] || "#f8f9fa",
        stroke: strokeMap[z.type] || "#dadce0",
        "stroke-width": z.type === "campus" ? 2.2 : 1.2,
      })
    );
    if (z.label) {
      const tx = z.labelAlign === "left" ? z.x + 16 : z.x + z.width / 2;
      const ty = z.type === "campus" ? z.y + 22 : z.y + z.height / 2 + 4;
      const textAttrs = {
        x: tx,
        y: ty,
        "text-anchor": z.labelAlign === "left" ? "start" : "middle",
        "font-size": z.type === "campus" ? 12.5 : 10.5,
        "font-weight": 600,
        fill: z.type === "campus" ? "#795548" : "#2e7d32",
        opacity: 0.85,
      };
      if (z.vertical) {
        textAttrs.transform = `rotate(-90 ${tx} ${ty - 3})`;
      }
      els.layerZones.appendChild(svgEl("text", textAttrs, z.label));
    }
  }

  // 2. Google Maps Road Casing + Inner Road Fill
  els.layerEdges.innerHTML = "";
  for (const edge of state.place.edges) {
    const a = nodesById[edge.from];
    const b = nodesById[edge.to];
    if (!a || !b) continue;

    // Road outer casing
    els.layerEdges.appendChild(
      svgEl("line", {
        x1: a.x,
        y1: a.y,
        x2: b.x,
        y2: b.y,
        stroke: "#dadce0",
        "stroke-width": edge.motorable ? 8.5 : 5.5,
        "stroke-linecap": "round",
      })
    );

    let innerStroke = "#ffffff";
    let innerWidth = edge.motorable ? 5.5 : 3.2;
    let dash = edge.surface === "stairs" ? "4 4" : null;
    if (edge.surface === "stairs") innerStroke = "#9aa0a6";

    if (edge.status === "closed") {
      innerStroke = "#d93025";
      innerWidth = 4.5;
      dash = "6 4";
    } else if (edge.status === "under_construction") {
      innerStroke = "#f9ab00";
      innerWidth = 4.5;
      dash = "7 4";
    }

    els.layerEdges.appendChild(
      svgEl("line", {
        x1: a.x,
        y1: a.y,
        x2: b.x,
        y2: b.y,
        stroke: innerStroke,
        "stroke-width": innerWidth,
        "stroke-linecap": "round",
        "stroke-dasharray": dash,
        opacity: activeRouteEdges.has(edge.id) ? 0.5 : 1,
      })
    );

    const hit = svgEl("line", {
      x1: a.x,
      y1: a.y,
      x2: b.x,
      y2: b.y,
      stroke: "transparent",
      "stroke-width": 16,
      class: "svg-edge-hit",
    });
    hit.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openEdgePopup(edge.id);
    });
    els.layerEdges.appendChild(hit);

    if (edge.status === "closed" || edge.status === "under_construction") {
      const mx = (a.x + b.x) / 2;
      const my = (a.y + b.y) / 2;
      els.layerEdges.appendChild(
        svgEl("circle", {
          cx: mx,
          cy: my,
          r: 8.5,
          fill: edge.status === "closed" ? "#d93025" : "#f9ab00",
          stroke: "#fff",
          "stroke-width": 1.8,
          "pointer-events": "none",
        })
      );
      els.layerEdges.appendChild(
        svgEl(
          "text",
          {
            x: mx,
            y: my + 3.5,
            "text-anchor": "middle",
            "font-size": 10,
            "font-weight": 700,
            fill: "#fff",
            "pointer-events": "none",
          },
          edge.status === "closed" ? "✕" : "!"
        )
      );
    }
  }

  // 3. Google Blue Route Polyline (outer #1557b0 border + inner #4285f4 fill)
  els.layerRoute.innerHTML = "";
  if (state.route?.reachable && state.route.coordinates.length > 1) {
    const pts = state.route.coordinates.map((c) => `${c.x},${c.y}`).join(" ");
    els.layerRoute.appendChild(
      svgEl("polyline", {
        points: pts,
        fill: "none",
        stroke: "#1557b0",
        "stroke-width": 8.5,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        filter: "url(#routeShadow)",
      })
    );
    els.layerRoute.appendChild(
      svgEl("polyline", {
        points: pts,
        fill: "none",
        stroke: "#4285f4",
        "stroke-width": 5.2,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        "stroke-dasharray": state.mode === "walk" || state.mode === "accessible" ? "2 10" : null,
      })
    );
  }

  // 4. Buildings
  els.layerBuildings.innerHTML = "";
  for (const node of state.place.nodes) {
    if (node.hidden) continue;
    const g = svgEl("g", { class: "svg-building" });
    g.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openNodePopup(node.id);
    });

    const colors = categoryColors(node);
    const fp = node.footprint;

    if (fp && fp.shape === "oat") {
      g.appendChild(
        svgEl("circle", {
          cx: fp.cx,
          cy: fp.cy,
          r: fp.r,
          fill: "#fef08a",
          stroke: "#ea580c",
          "stroke-width": 2.5,
        })
      );
      g.appendChild(
        svgEl("circle", {
          cx: fp.cx,
          cy: fp.cy,
          r: fp.r * 0.52,
          fill: "#fffbeb",
          stroke: "#f59e0b",
          "stroke-width": 1.6,
        })
      );
    } else if (fp && fp.shape === "rect") {
      g.appendChild(
        svgEl("rect", {
          x: fp.x,
          y: fp.y,
          width: fp.w,
          height: fp.h,
          rx: 5,
          fill: colors.fill,
          stroke: colors.stroke,
          "stroke-width": 1.3,
        })
      );
    } else {
      g.appendChild(
        svgEl("circle", {
          cx: node.x,
          cy: node.y,
          r: 8.5,
          fill: colors.fill,
          stroke: colors.stroke,
          "stroke-width": 1.8,
        })
      );
    }

    const labelText = node.shortLabel || node.label;
    if (labelText) {
      const isNarrowTall = fp?.shape === "rect" && fp.w <= 48 && fp.h >= fp.w * 2;
      const lx = node.x;
      const ly = fp?.shape === "rect" ? node.y + 4 : node.y + (fp?.shape === "oat" ? 4 : -14);
      const attrs = {
        x: lx,
        y: ly,
        "text-anchor": "middle",
        "font-size": fp?.shape === "oat" ? 12.5 : isNarrowTall ? 9.5 : 10,
        "font-weight": 600,
        fill: "#202124",
        "pointer-events": "none",
      };
      if (!fp) {
        attrs.style = "paint-order: stroke; stroke: #ffffff; stroke-width: 3.5px; stroke-linejoin: round;";
      }
      if (isNarrowTall) {
        attrs.transform = `rotate(-90 ${lx} ${ly - 3})`;
      }
      g.appendChild(svgEl("text", attrs, labelText));
    }

    if (activeEventNodes.has(node.id)) {
      const ex = node.x + (fp?.w ? fp.w / 2 - 4 : 13);
      const ey = node.y - (fp?.h ? fp.h / 2 - 4 : 13);
      g.appendChild(
        svgEl("circle", {
          cx: ex,
          cy: ey,
          r: 6,
          fill: "none",
          stroke: "#7c3aed",
          "stroke-width": 2,
          class: "event-pulse",
        })
      );
      g.appendChild(
        svgEl("circle", {
          cx: ex,
          cy: ey,
          r: 5.5,
          fill: "#7c3aed",
          stroke: "#fff",
          "stroke-width": 1.5,
        })
      );
    }

    els.layerBuildings.appendChild(g);
  }

  // 5. Google Maps Origin Dot & Red Destination Teardrop Pin
  els.layerPins.innerHTML = "";
  const originNode = nodesById[state.originId];
  if (originNode) {
    els.layerPins.appendChild(
      svgEl("circle", {
        cx: originNode.x,
        cy: originNode.y,
        r: 8,
        fill: "#1a73e8",
        stroke: "#ffffff",
        "stroke-width": 3,
        "pointer-events": "none",
      })
    );
  }
  const destNode = nodesById[state.destId];
  if (destNode) {
    const g = svgEl("g", { "pointer-events": "none", transform: `translate(${destNode.x}, ${destNode.y})` });
    g.appendChild(
      svgEl("path", {
        d: "M 0 0 C -8 -10 -12 -16 -12 -22 A 12 12 0 1 1 12 -22 C 12 -16 8 -10 0 0 Z",
        fill: "#ea4335",
        stroke: "#ffffff",
        "stroke-width": 2,
      })
    );
    g.appendChild(
      svgEl("circle", {
        cx: 0,
        cy: -22,
        r: 4.5,
        fill: "#ffffff",
      })
    );
    els.layerPins.appendChild(g);
  }
}

function openNodePopup(nodeId) {
  const node = state.place.nodes.find((n) => n.id === nodeId);
  if (!node) return;
  state.selectedPopup = { kind: "node", id: nodeId };

  const nodeEvents = state.place.events.filter((e) => e.node_id === nodeId && e.active);
  const accTags = [];
  if (node.accessible_entrance !== false) accTags.push(`<span class="pill pill-ok">♿ Step-Free</span>`);
  if (node.has_ramp) accTags.push(`<span class="pill pill-ok">Ramp</span>`);
  if (node.has_elevator) accTags.push(`<span class="pill pill-ok">Elevator</span>`);
  if (node.hours) accTags.push(`<span class="pill pill-neutral">🕒 ${escapeHtml(node.hours)}</span>`);

  const evHtml = nodeEvents.length
    ? `<div class="warning-item" style="background:#f3e8ff;color:#5b21b6;margin-top:6px;">🎉 Event: <strong>${escapeHtml(nodeEvents[0].title)}</strong> (${escapeHtml(nodeEvents[0].date_time)})</div>`
    : "";

  els.popupContent.innerHTML = `
    <h3 class="popup-title">${escapeHtml(node.label)}</h3>
    <p class="popup-meta">${escapeHtml(node.category)} ${node.description ? "• " + escapeHtml(node.description) : ""}</p>
    <div class="popup-tags">${accTags.join("")}</div>
    ${evHtml}
    <div class="popup-actions">
      <button class="btn btn-primary btn-xs" id="popSetDest">🧭 Directions Here</button>
      <button class="btn btn-ghost btn-xs" id="popSetStart">Set as Start</button>
    </div>
  `;
  els.mapPopup.classList.remove("hidden");

  document.getElementById("popSetStart").onclick = async () => {
    state.originId = node.id;
    els.originSelect.value = node.id;
    switchView("directions");
    await refreshRoute();
  };
  document.getElementById("popSetDest").onclick = async () => {
    state.destId = node.id;
    els.destSelect.value = node.id;
    switchView("directions");
    await refreshRoute();
  };
}

function openEdgePopup(edgeId) {
  const edge = state.place.edges.find((e) => e.id === edgeId);
  if (!edge) return;
  state.selectedPopup = { kind: "edge", id: edgeId };

  const statusTag =
    edge.status === "closed"
      ? `<span class="pill pill-closed">Closed (Not Open)</span>`
      : edge.status === "under_construction"
      ? `<span class="pill pill-warn">Under Construction</span>`
      : `<span class="pill pill-ok">Open</span>`;

  els.popupContent.innerHTML = `
    <h3 class="popup-title">🛤️ ${escapeHtml(edge.name || edge.id)}</h3>
    <p class="popup-meta">${edge.surface === "stairs" ? "Stairs (not step-free)" : "Step-free paved path"} ${edge.motorable ? "• Motorable" : "• Pedestrian"}</p>
    <div class="popup-tags">${statusTag}</div>
    <input type="text" id="popupEdgeReason" class="popup-input" placeholder="Closure / construction note (optional)" value="${escapeHtml(edge.closure_reason || "")}" />
    <div class="popup-actions">
      <button class="btn btn-ok btn-xs" id="popEdgeOpen">Open</button>
      <button class="btn btn-warn btn-xs" id="popEdgeCon">Under Construction</button>
      <button class="btn btn-danger btn-xs" id="popEdgeClose">Flag Closed</button>
    </div>
  `;
  els.mapPopup.classList.remove("hidden");

  const applyStatus = async (status) => {
    const reason = document.getElementById("popupEdgeReason").value;
    await apiFetch(`/api/edges/${encodeURIComponent(edge.id)}/status`, {
      method: "PATCH",
      body: JSON.stringify({
        place_id: state.currentPlaceId,
        status,
        closure_reason: reason,
      }),
    });
    await loadPlace(state.currentPlaceId, true);
    openEdgePopup(edge.id);
  };

  document.getElementById("popEdgeOpen").onclick = () => applyStatus("open");
  document.getElementById("popEdgeCon").onclick = () => applyStatus("under_construction");
  document.getElementById("popEdgeClose").onclick = () => applyStatus("closed");
}

function applyTransform() {
  const { x, y, scale } = state.view;
  els.viewportGroup.setAttribute("transform", `translate(${x}, ${y}) scale(${scale})`);
}

function fitMapToBounds() {
  if (!state.place) return;
  const rect = els.campusSvg.getBoundingClientRect();
  const bounds = state.place.place.bounds;
  const leftOffset = window.innerWidth > 900 && state.panelOpen ? 415 : 24;
  const topOffset = window.innerWidth > 900 ? 64 : 24;
  const availW = Math.max(200, rect.width - leftOffset - 30);
  const availH = Math.max(200, rect.height - topOffset - 50);
  const scale = Math.max(0.42, Math.min(availW / bounds.width, availH / bounds.height, 1.35));
  state.view.scale = scale;
  state.view.x = leftOffset + (availW - bounds.width * scale) / 2;
  state.view.y = topOffset + (availH - bounds.height * scale) / 2;
  applyTransform();
}

function focusNodeOnMap(nodeId) {
  const node = state.place.nodes.find((n) => n.id === nodeId);
  if (!node) return;
  const rect = els.campusSvg.getBoundingClientRect();
  const leftOffset = window.innerWidth > 900 && state.panelOpen ? 410 : 0;
  state.view.x = leftOffset + (rect.width - leftOffset) / 2 - node.x * state.view.scale;
  state.view.y = rect.height / 2 - node.y * state.view.scale;
  applyTransform();
}

function switchView(viewName) {
  state.activeView = viewName;
  state.panelOpen = true;
  els.mainPanel.classList.remove("hidden");
  document.querySelectorAll(".gmap-view").forEach((v) => {
    v.classList.toggle("active", v.id === `view-${viewName}`);
  });
  els.chipDirections.classList.toggle("active", viewName === "directions");
  els.chipEvents.classList.toggle("active", viewName === "events");
  els.chipRoads.classList.toggle("active", viewName === "roads");
}

function bindEvents() {
  els.placeSwitcher.addEventListener("change", () => loadPlace(els.placeSwitcher.value));

  els.togglePanelBtn.addEventListener("click", () => {
    state.panelOpen = !state.panelOpen;
    els.mainPanel.classList.toggle("hidden", !state.panelOpen);
    fitMapToBounds();
  });
  els.openDirectionsBtn.addEventListener("click", () => switchView("directions"));
  els.chipDirections.addEventListener("click", () => switchView("directions"));
  els.chipEvents.addEventListener("click", () => switchView("events"));
  els.chipRoads.addEventListener("click", () => switchView("roads"));
  els.backFromEventsBtn.addEventListener("click", () => switchView("directions"));
  els.backFromRoadsBtn.addEventListener("click", () => switchView("directions"));

  els.originSelect.addEventListener("change", () => {
    state.originId = els.originSelect.value;
    refreshRoute();
  });
  els.destSelect.addEventListener("change", () => {
    state.destId = els.destSelect.value;
    refreshRoute();
  });

  els.swapBtn.addEventListener("click", () => {
    const tmp = state.originId;
    state.originId = state.destId;
    state.destId = tmp;
    els.originSelect.value = state.originId;
    els.destSelect.value = state.destId;
    refreshRoute();
  });

  document.querySelectorAll(".gmap-mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".gmap-mode-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.mode = btn.dataset.mode;
      refreshRoute();
    });
  });

  els.avoidConstructionChk.addEventListener("change", () => {
    state.avoidConstruction = els.avoidConstructionChk.checked;
    refreshRoute();
  });

  els.roadSearchInput.addEventListener("input", renderRoadsList);
  els.closePopupBtn.addEventListener("click", () => els.mapPopup.classList.add("hidden"));
  els.campusSvg.addEventListener("click", () => els.mapPopup.classList.add("hidden"));

  els.quickSearchInput.addEventListener("input", () => {
    const q = els.quickSearchInput.value.trim().toLowerCase();
    if (!q) {
      els.quickSearchResults.classList.add("hidden");
      return;
    }
    const matches = getAllNamedNodes()
      .filter((n) => n.label.toLowerCase().includes(q) || (n.shortLabel || "").toLowerCase().includes(q))
      .slice(0, 8);
    if (!matches.length) {
      els.quickSearchResults.classList.add("hidden");
      return;
    }
    els.quickSearchResults.innerHTML = matches
      .map(
        (m) => `<div class="quick-result-item" data-id="${m.id}"><span>${escapeHtml(m.label)}</span><span class="item-sub">${escapeHtml(m.category)}</span></div>`
      )
      .join("");
    els.quickSearchResults.classList.remove("hidden");
    els.quickSearchResults.querySelectorAll(".quick-result-item").forEach((item) => {
      item.addEventListener("click", () => {
        const nid = item.dataset.id;
        els.quickSearchResults.classList.add("hidden");
        els.quickSearchInput.value = "";
        focusNodeOnMap(nid);
        openNodePopup(nid);
      });
    });
  });

  document.getElementById("zoomInBtn").onclick = () => zoomAtCenter(1.2);
  document.getElementById("zoomOutBtn").onclick = () => zoomAtCenter(0.82);
  document.getElementById("resetViewBtn").onclick = fitMapToBounds;

  els.campusSvg.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const factor = ev.deltaY < 0 ? 1.12 : 0.89;
    const rect = els.campusSvg.getBoundingClientRect();
    const cx = ev.clientX - rect.left;
    const cy = ev.clientY - rect.top;
    const nextScale = Math.max(0.4, Math.min(3.0, state.view.scale * factor));
    const ratio = nextScale / state.view.scale;
    state.view.x = cx - (cx - state.view.x) * ratio;
    state.view.y = cy - (cy - state.view.y) * ratio;
    state.view.scale = nextScale;
    applyTransform();
  });

  els.campusSvg.addEventListener("mousedown", (ev) => {
    state.pan = {
      active: true,
      startX: ev.clientX,
      startY: ev.clientY,
      origX: state.view.x,
      origY: state.view.y,
    };
  });
  window.addEventListener("mousemove", (ev) => {
    if (!state.pan.active) return;
    state.view.x = state.pan.origX + (ev.clientX - state.pan.startX);
    state.view.y = state.pan.origY + (ev.clientY - state.pan.startY);
    applyTransform();
  });
  window.addEventListener("mouseup", () => {
    state.pan.active = false;
  });

  els.toggleAddEventBtn.onclick = () => els.addEventForm.classList.toggle("hidden");
  els.cancelAddEventBtn.onclick = () => els.addEventForm.classList.add("hidden");
  els.addEventForm.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    await apiFetch("/api/events", {
      method: "POST",
      body: JSON.stringify({
        place_id: state.currentPlaceId,
        title: els.evTitle.value,
        node_id: els.evNode.value,
        date_time: els.evTime.value || "Today",
        category: els.evCategory.value || "Campus Event",
        notes: els.evNotes.value,
      }),
    });
    els.addEventForm.reset();
    els.addEventForm.classList.add("hidden");
    await loadPlace(state.currentPlaceId, true);
  });

  const closeModal = () => {
    els.importModal.classList.add("hidden");
    els.importError.classList.add("hidden");
  };
  els.openImportModalBtn.onclick = () => els.importModal.classList.remove("hidden");
  els.closeImportModalBtn.onclick = closeModal;
  els.cancelImportBtn.onclick = closeModal;
  els.placeFileInput.addEventListener("change", async () => {
    const file = els.placeFileInput.files?.[0];
    if (!file) return;
    els.placeJsonInput.value = await file.text();
  });
  els.submitImportBtn.onclick = async () => {
    try {
      els.importError.classList.add("hidden");
      const parsed = JSON.parse(els.placeJsonInput.value);
      const imported = await apiFetch("/api/places/import", {
        method: "POST",
        body: JSON.stringify(parsed),
      });
      const listData = await apiFetch("/api/places");
      state.places = listData.places;
      state.currentPlaceId = imported.place.id;
      renderPlaceSwitcher();
      await loadPlace(imported.place.id);
      closeModal();
    } catch (err) {
      els.importError.textContent = err.message;
      els.importError.classList.remove("hidden");
    }
  };
}

function zoomAtCenter(factor) {
  const rect = els.campusSvg.getBoundingClientRect();
  const cx = rect.width / 2;
  const cy = rect.height / 2;
  const nextScale = Math.max(0.4, Math.min(3.0, state.view.scale * factor));
  const ratio = nextScale / state.view.scale;
  state.view.x = cx - (cx - state.view.x) * ratio;
  state.view.y = cy - (cy - state.view.y) * ratio;
  state.view.scale = nextScale;
  applyTransform();
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

window.addEventListener("resize", fitMapToBounds);
switchView("directions");
init().catch((err) => {
  console.error(err);
  els.etaText.textContent = "Error";
  els.distanceArrivalText.textContent = err.message;
});
