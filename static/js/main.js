import { CENTER_META } from "./config.js";
import { buildEraSnapshots } from "./geo.js";
import { createMapEngine } from "./map.js";
import { createDockUI } from "./ui.js";

const savedTheme = (() => {
  try {
    return localStorage.getItem("motherland-theme");
  } catch {
    return null;
  }
})();

const state = {
  theme: savedTheme === "dark" ? "dark" : "light",
  baseMembers: [],
  eras: [],
  enabledIds: new Set(),
  activeCenter: "median",
  eraIndex: 0,
  inspectedMemberId: null,
  expanded: false,
  optionsOpen: false,
  showHistory: true,
  showSpokes: true,
  showCircle: true,
  showLabels: true,
  showMapLabels: true,
  eraSnapshots: [],
};

const ui = createDockUI({
  onSelectEra: (idx) => setEra(idx),
  onToggleMember: (id) => toggleMember(id),
  onInspectMember: (member) => {
    state.inspectedMemberId = member.id;
    setExpanded(false);
    ui.render(state);
    mapEngine.syncMemberPins();
    mapEngine.flyToMember(member);
  },
});

const mapEngine = createMapEngine({
  containerId: "map",
  getState: () => state,
  onSelectMember: (id) => {
    state.inspectedMemberId = id;
    ui.render(state);
    mapEngine.syncMemberPins();
  },
  onSelectCenter: (kind) => setActiveCenter(kind),
  onSelectEra: (idx) => setEra(idx),
  onMapBackgroundClick: () => {
    setOptionsOpen(false);
    if (state.expanded) setExpanded(false);
    if (state.inspectedMemberId) {
      state.inspectedMemberId = null;
      ui.render(state);
      mapEngine.syncMemberPins();
    }
  },
});

function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.dataset.theme = theme;
  document
    .getElementById("meta-theme-color")
    .setAttribute("content", theme === "dark" ? "#0b0b0d" : "#f5f5f3");
  try {
    localStorage.setItem("motherland-theme", theme);
  } catch {}
  mapEngine.syncBaseLayers();
  if (state.eraSnapshots.length) mapEngine.render();
}

function recalculateAllEras() {
  state.eraSnapshots = buildEraSnapshots(state.baseMembers, state.eras, state.enabledIds);
  ui.render(state);
  mapEngine.render();
}

function setEra(idx) {
  state.eraIndex = Math.max(0, Math.min(state.eras.length - 1, idx));
  ui.render(state);
  mapEngine.render();
}

function setActiveCenter(kind) {
  state.activeCenter = kind;
  state.inspectedMemberId = null;
  ui.render(state);
  mapEngine.render();
}

function setExpanded(open) {
  state.expanded = open;
  ui.setExpanded(open);
}

function setOptionsOpen(open) {
  state.optionsOpen = open;
  ui.setOptionsOpen(open);
}

function toggleMember(id) {
  if (state.enabledIds.has(id)) {
    if (state.enabledIds.size <= 1) {
      ui.showToast("Keep at least 1 friend active");
      ui.render(state);
      return;
    }
    state.enabledIds.delete(id);
  } else {
    state.enabledIds.add(id);
  }
  recalculateAllEras();
}

// Wire UI events
document.getElementById("btn-theme").addEventListener("click", () => {
  applyTheme(state.theme === "dark" ? "light" : "dark");
});

document.getElementById("btn-fit").addEventListener("click", () => {
  setOptionsOpen(false);
  mapEngine.fitAllBounds();
});

ui.els.btnOptions.addEventListener("click", (e) => {
  e.stopPropagation();
  setOptionsOpen(!state.optionsOpen);
});

document.getElementById("brand-pill").addEventListener("click", () => {
  setOptionsOpen(false);
  setExpanded(!state.expanded);
});

document.getElementById("sheet-handle").addEventListener("click", () => setExpanded(!state.expanded));
ui.els.btnExpand.addEventListener("click", () => setExpanded(!state.expanded));
document.getElementById("summary-info").addEventListener("click", () => setExpanded(!state.expanded));

document.querySelectorAll(".method-tab").forEach((tab) => {
  tab.addEventListener("click", () => setActiveCenter(tab.dataset.center));
});

ui.els.timelineRange.addEventListener("input", (e) => {
  setEra(Number(e.target.value));
});

document.getElementById("btn-copy").addEventListener("click", () => {
  const label = state.inspectedMemberId
    ? state.baseMembers.find((x) => x.id === state.inspectedMemberId)?.name
    : CENTER_META[state.activeCenter].mapLabel;
  ui.copyText(ui.els.sheetCoords.textContent, label);
});

document.getElementById("opt-history").addEventListener("click", (e) => {
  state.showHistory = !state.showHistory;
  e.currentTarget.setAttribute("aria-pressed", String(state.showHistory));
  mapEngine.render();
});

document.getElementById("opt-spokes").addEventListener("click", (e) => {
  state.showSpokes = !state.showSpokes;
  e.currentTarget.setAttribute("aria-pressed", String(state.showSpokes));
  mapEngine.render();
});

document.getElementById("opt-circle").addEventListener("click", (e) => {
  state.showCircle = !state.showCircle;
  e.currentTarget.setAttribute("aria-pressed", String(state.showCircle));
  mapEngine.render();
});

document.getElementById("opt-labels").addEventListener("click", (e) => {
  state.showLabels = !state.showLabels;
  document.body.dataset.labels = String(state.showLabels);
  e.currentTarget.setAttribute("aria-pressed", String(state.showLabels));
});

document.getElementById("opt-map-labels").addEventListener("click", (e) => {
  state.showMapLabels = !state.showMapLabels;
  e.currentTarget.setAttribute("aria-pressed", String(state.showMapLabels));
  mapEngine.syncBaseLayers();
});

ui.els.optReset.addEventListener("click", () => {
  state.enabledIds = new Set(state.baseMembers.map((m) => m.id));
  state.inspectedMemberId = null;
  setOptionsOpen(false);
  recalculateAllEras();
  mapEngine.fitAllBounds();
});

document.addEventListener("click", (e) => {
  if (
    state.optionsOpen &&
    !ui.els.popover.contains(e.target) &&
    !ui.els.btnOptions.contains(e.target)
  ) {
    setOptionsOpen(false);
  }
});

// Bootstrap
async function loadLocations() {
  const resp = await fetch("/api/locations", { credentials: "same-origin" });
  if (resp.status === 401) {
    location.replace("/login");
    return;
  }
  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status}`);
  }
  const payload = await resp.json();
  state.baseMembers = payload.members || [];
  state.eras = (payload.eras || []).map((e, i) => ({ ...e, idx: i }));
  if (!state.baseMembers.length || !state.eras.length) {
    throw new Error("Empty dataset");
  }
  state.enabledIds = new Set(state.baseMembers.map((m) => m.id));
  state.eraIndex = state.eras.length - 1;
  recalculateAllEras();
  if (mapEngine.hasLeaflet) mapEngine.fitAllBounds(false);
}

if (location.protocol.startsWith("http")) {
  document.getElementById("opt-logout-div").hidden = false;
  document.getElementById("opt-logout-form").hidden = false;
}

applyTheme(state.theme);
mapEngine.init();
loadLocations().catch((err) => {
  console.error("Failed to load locations:", err);
  ui.els.summarySub.textContent = "Failed to load locations";
  ui.showToast("Could not load locations");
});
