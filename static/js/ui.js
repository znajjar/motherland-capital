import { CENTER_META, fmtCoords, fmtKm, gmapsUrl } from "./config.js";
import { haversineKm } from "./geo.js";

export function createDockUI({ onSelectEra, onToggleMember, onInspectMember }) {
  const els = {
    dock: document.getElementById("dock"),
    brandCount: document.getElementById("brand-count"),
    expandLabel: document.getElementById("expand-label"),
    btnExpand: document.getElementById("btn-expand"),
    btnOptions: document.getElementById("btn-options"),
    popover: document.getElementById("options-popover"),
    methodDesc: document.getElementById("method-desc"),
    timelineBox: document.getElementById("timeline-box"),
    timelineRange: document.getElementById("timeline-range"),
    timelineTicks: document.getElementById("timeline-ticks"),
    summaryPrimary: document.getElementById("summary-primary"),
    eventChip: document.getElementById("event-chip"),
    summarySub: document.getElementById("summary-sub"),
    summaryMaps: document.getElementById("summary-maps"),
    moveBanner: document.getElementById("move-banner"),
    sheetCoords: document.getElementById("sheet-coords"),
    statsStrip: document.getElementById("stats-strip"),
    sortOrigin: document.getElementById("sort-origin"),
    membersList: document.getElementById("members-list"),
    optReset: document.getElementById("opt-reset"),
    optResetDiv: document.getElementById("opt-reset-div"),
    toast: document.getElementById("toast"),
  };

  let toastTimer = null;

  function showToast(msg) {
    els.toast.textContent = msg;
    els.toast.dataset.open = "true";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      els.toast.dataset.open = "false";
    }, 1800);
  }

  async function copyText(text, label) {
    try {
      await navigator.clipboard.writeText(text);
      showToast(`Copied ${label}`);
    } catch {
      showToast(text);
    }
  }

  function setExpanded(open) {
    els.dock.dataset.expanded = String(open);
    els.btnExpand.setAttribute("aria-expanded", String(open));
  }

  function setOptionsOpen(open) {
    els.popover.hidden = !open;
    els.btnOptions.setAttribute("aria-expanded", String(open));
  }

  function renderTimelineTicks(state) {
    const steps = Math.max(1, state.eras.length - 1);
    els.timelineBox.hidden = state.eras.length <= 1;
    els.timelineRange.max = String(state.eras.length - 1);
    els.timelineTicks.style.setProperty("--steps", String(steps));
    els.timelineTicks.innerHTML = "";

    for (const era of state.eras) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "tick-btn";
      btn.style.setProperty("--pos", String(era.idx));
      btn.dataset.active = String(era.idx === state.eraIndex);
      btn.setAttribute("aria-label", `${era.fullDate}: ${era.event}`);
      btn.innerHTML = `<span class="tick-day">${era.tickDay}</span><span class="tick-yr">${era.tickYr}</span>`;
      btn.addEventListener("click", () => onSelectEra(era.idx));
      els.timelineTicks.appendChild(btn);
    }
  }

  function render(state) {
    if (!state.eraSnapshots.length) return;
    const snap = state.eraSnapshots[state.eraIndex];
    const era = state.eras[state.eraIndex];
    const activePts = snap.members.filter((m) => state.enabledIds.has(m.id));
    const center = snap.centers[state.activeCenter];
    const meta = CENTER_META[state.activeCenter];
    const accentVar = `var(${meta.cssVar})`;

    els.dock.style.setProperty("--active-accent", accentVar);
    els.brandCount.textContent = String(activePts.length);
    els.expandLabel.textContent = String(activePts.length);
    els.optReset.textContent = `Reset all ${state.baseMembers.length} friends`;
    const filtered = activePts.length < state.baseMembers.length;
    els.optReset.hidden = !filtered;
    els.optResetDiv.hidden = !filtered;

    document.querySelectorAll(".method-tab").forEach((tab) => {
      tab.setAttribute("aria-checked", String(tab.dataset.center === state.activeCenter));
    });
    els.methodDesc.textContent = meta.desc;

    els.timelineRange.value = String(state.eraIndex);
    renderTimelineTicks(state);

    const prevCenter =
      state.eraIndex > 0
        ? state.eraSnapshots[state.eraIndex - 1].centers[state.activeCenter]
        : null;
    const originCenter = state.eraSnapshots[0].centers[state.activeCenter];
    const stepShiftKm = prevCenter
      ? haversineKm(prevCenter.lat, prevCenter.lon, center.lat, center.lon)
      : 0;
    const netShiftKm = haversineKm(originCenter.lat, originCenter.lon, center.lat, center.lon);

    if (state.inspectedMemberId) {
      const m = snap.members.find((x) => x.id === state.inspectedMemberId);
      const dist = haversineKm(m.lat, m.lon, center.lat, center.lon);
      els.summaryPrimary.textContent = `${m.name} · ${fmtKm(dist)}`;
      els.eventChip.textContent = era.fullDate;
      els.summarySub.textContent = `${m.area} · ${fmtCoords(m.lat, m.lon)}`;
      els.summaryMaps.href = gmapsUrl(m.lat, m.lon);
      els.sheetCoords.textContent = fmtCoords(m.lat, m.lon);
      const dC = haversineKm(m.lat, m.lon, snap.centers.centroid.lat, snap.centers.centroid.lon);
      const dM = haversineKm(m.lat, m.lon, snap.centers.median.lat, snap.centers.median.lon);
      const dX = haversineKm(m.lat, m.lon, snap.centers.minimax.lat, snap.centers.minimax.lon);
      els.statsStrip.innerHTML = `
        <div class="stat-cell"><div class="k">Centroid</div><div class="v">${fmtKm(dC)}</div></div>
        <div class="stat-cell"><div class="k">Motherland Capital</div><div class="v">${fmtKm(dM)}</div></div>
        <div class="stat-cell"><div class="k">Minimax</div><div class="v">${fmtKm(dX)}</div></div>
      `;
    } else {
      els.summaryPrimary.textContent = meta.mapLabel;
      els.eventChip.textContent = era.event;
      els.summarySub.textContent =
        state.eraIndex > 0
          ? `Avg ${fmtKm(center.stats.avg)} · Shifted ${fmtKm(stepShiftKm)}`
          : `Avg ${fmtKm(center.stats.avg)} · Max ${fmtKm(center.stats.maxItem.km)}`;
      els.summaryMaps.href = gmapsUrl(center.lat, center.lon);
      els.sheetCoords.textContent = fmtCoords(center.lat, center.lon);
      els.statsStrip.innerHTML = `
        <div class="stat-cell"><div class="k">Average</div><div class="v">${fmtKm(center.stats.avg)}</div></div>
        <div class="stat-cell"><div class="k">Max (${center.stats.maxItem.name})</div><div class="v">${fmtKm(center.stats.maxItem.km)}</div></div>
        <div class="stat-cell"><div class="k">Net Shift</div><div class="v">${fmtKm(netShiftKm)}</div></div>
      `;
    }

    if (era.moverId && era.from) {
      const mover = snap.members.find((m) => m.id === era.moverId);
      const moveKm = haversineKm(era.from.lat, era.from.lon, mover.lat, mover.lon);
      els.moveBanner.innerHTML = `
        <span><strong>${era.fullDate}:</strong> ${mover.name} moved ${fmtKm(moveKm)}</span>
        <span class="shift-val">Δ ${fmtKm(stepShiftKm)}</span>
      `;
    } else {
      const subtitle = era.subtitle || "Starting positions before recorded moves";
      els.moveBanner.innerHTML = `
        <span><strong>${era.fullDate}:</strong> ${subtitle}</span>
        <span class="shift-val">Origin</span>
      `;
    }

    els.sortOrigin.textContent = meta.mapLabel;
    const boundaryIds =
      state.activeCenter === "minimax" ? snap.centers.minimax.boundaryIds : [];

    const rows = snap.members
      .map((m) => ({
        member: m,
        enabled: state.enabledIds.has(m.id),
        km: haversineKm(m.lat, m.lon, center.lat, center.lon),
      }))
      .sort((a, b) => (a.enabled !== b.enabled ? (a.enabled ? -1 : 1) : a.km - b.km));

    const maxKm = Math.max(0.1, ...rows.map((r) => r.km));
    els.membersList.innerHTML = "";

    for (const { member, enabled, km } of rows) {
      const isEdge = enabled && boundaryIds.includes(member.id);
      const isMover = era.moverId === member.id;
      const row = document.createElement("div");
      row.className = "member-row";
      row.dataset.enabled = String(enabled);
      row.dataset.selected = String(state.inspectedMemberId === member.id);

      const moverBadge = isMover
        ? `<span class="tag-pill" style="color:${accentVar}; background:color-mix(in oklch, ${accentVar} 15%, transparent);">Moved</span>`
        : "";
      const edgeBadge = isEdge
        ? `<span class="tag-pill" style="color:var(--cyan); background:color-mix(in oklch, var(--cyan) 14%, transparent);">Edge</span>`
        : "";

      row.innerHTML = `
        <input class="member-check" type="checkbox" ${enabled ? "checked" : ""} aria-label="Include ${member.name}" />
        <div class="member-main">
          <div class="member-name-line">
            <span class="member-name">${member.name}</span>
            ${moverBadge}${edgeBadge}
            <span class="member-area">${member.area}</span>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, (km / maxKm) * 100).toFixed(1)}%"></div></div>
        </div>
        <span class="member-km">${fmtKm(km)}</span>
      `;

      row.querySelector(".member-check").addEventListener("change", () => onToggleMember(member.id));
      const pick = () => onInspectMember(member);
      row.querySelector(".member-main").addEventListener("click", pick);
      row.querySelector(".member-km").addEventListener("click", pick);
      els.membersList.appendChild(row);
    }
  }

  return {
    els,
    render,
    setExpanded,
    setOptionsOpen,
    showToast,
    copyText,
  };
}
