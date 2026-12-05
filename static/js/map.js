import { BASEMAP_ATTRIBUTION, BASEMAP_URLS, CENTER_META, cssColor } from "./config.js";
import { RAD } from "./geo.js";

export function createMapEngine({
  containerId,
  getState,
  onSelectMember,
  onSelectCenter,
  onSelectEra,
  onMapBackgroundClick,
}) {
  const hasLeaflet = typeof window.L !== "undefined";
  let map = null;
  let layers = null;
  let baseLayers = null;
  const memberMarkers = new Map();

  function syncBaseLayers() {
    if (!map || !baseLayers) return;
    const { theme, showMapLabels } = getState();
    const isDark = theme === "dark";
    const wantBase = isDark ? baseLayers.darkBase : baseLayers.lightBase;
    const wantRef = isDark ? baseLayers.darkRef : baseLayers.lightRef;

    for (const lyr of [baseLayers.lightBase, baseLayers.darkBase]) {
      if (lyr === wantBase) {
        if (!map.hasLayer(lyr)) lyr.addTo(map);
      } else if (map.hasLayer(lyr)) {
        map.removeLayer(lyr);
      }
    }

    for (const lyr of [baseLayers.lightRef, baseLayers.darkRef]) {
      if (showMapLabels && lyr === wantRef) {
        if (!map.hasLayer(lyr)) lyr.addTo(map);
      } else if (map.hasLayer(lyr)) {
        map.removeLayer(lyr);
      }
    }
  }

  function init() {
    if (!hasLeaflet) return;
    map = L.map(containerId, {
      center: [0, 0],
      zoom: 2,
      zoomControl: false,
    });

    baseLayers = {
      lightBase: L.tileLayer(BASEMAP_URLS.lightBase, {
        attribution: BASEMAP_ATTRIBUTION,
        maxNativeZoom: 16,
        maxZoom: 18,
        referrerPolicy: "strict-origin-when-cross-origin",
      }),
      lightRef: L.tileLayer(BASEMAP_URLS.lightRef, {
        maxNativeZoom: 16,
        maxZoom: 18,
        opacity: 0.65,
        pane: "tilePane",
        zIndex: 2,
        referrerPolicy: "strict-origin-when-cross-origin",
      }),
      darkBase: L.tileLayer(BASEMAP_URLS.darkBase, {
        attribution: BASEMAP_ATTRIBUTION,
        maxNativeZoom: 16,
        maxZoom: 18,
        referrerPolicy: "strict-origin-when-cross-origin",
      }),
      darkRef: L.tileLayer(BASEMAP_URLS.darkRef, {
        maxNativeZoom: 16,
        maxZoom: 18,
        opacity: 0.6,
        pane: "tilePane",
        zIndex: 2,
        referrerPolicy: "strict-origin-when-cross-origin",
      }),
    };
    syncBaseLayers();

    layers = {
      circle: L.layerGroup().addTo(map),
      spokes: L.layerGroup().addTo(map),
      history: L.layerGroup().addTo(map),
      members: L.layerGroup().addTo(map),
      centers: L.layerGroup().addTo(map),
    };

    map.on("click", () => onMapBackgroundClick());
  }

  function fitAllBounds(animate = true) {
    const state = getState();
    if (!map || !state.eraSnapshots.length) return;
    const snap = state.eraSnapshots[state.eraIndex];
    const activePts = snap.members.filter((m) => state.enabledIds.has(m.id));
    const pts = activePts.length ? activePts : snap.members;
    const bounds = L.latLngBounds(pts.map((p) => [p.lat, p.lon]));
    for (const s of state.eraSnapshots) {
      const c = s.centers[state.activeCenter];
      bounds.extend([c.lat, c.lon]);
    }
    map.fitBounds(bounds, {
      paddingTopLeft: [28, 74],
      paddingBottomRight: [28, state.expanded ? 340 : 178],
      maxZoom: 14,
      animate,
    });
  }

  function flyToMember(member) {
    if (!map) return;
    map.flyTo([member.lat, member.lon], Math.max(map.getZoom(), 14), { duration: 0.45 });
  }

  function syncMemberPins() {
    const state = getState();
    for (const [id, marker] of memberMarkers) {
      const selected = state.inspectedMemberId === id;
      const enabled = state.enabledIds.has(id);
      marker
        .getElement()
        ?.querySelector(".pin-member")
        ?.setAttribute("data-selected", String(selected));
      marker.setZIndexOffset(selected ? 600 : enabled ? 200 : 50);
    }
  }

  function renderOfflineFallback(state) {
    const container = document.getElementById(containerId);
    const snap = state.eraSnapshots[state.eraIndex];
    const all = [...snap.members, ...Object.values(snap.centers)];
    const minLat = Math.min(...all.map((p) => p.lat)) - 0.02;
    const maxLat = Math.max(...all.map((p) => p.lat)) + 0.02;
    const minLon = Math.min(...all.map((p) => p.lon)) - 0.025;
    const maxLon = Math.max(...all.map((p) => p.lon)) + 0.025;
    const cosLat = Math.cos(((minLat + maxLat) / 2) * RAD);
    const W = 800;
    const H = 800;
    const pad = 90;
    const s = Math.min(
      (W - pad * 2) / ((maxLon - minLon) * cosLat),
      (H - pad * 2) / (maxLat - minLat)
    );
    const px = (lon) => pad + (lon - minLon) * cosLat * s;
    const py = (lat) => pad + (maxLat - lat) * s;
    const fc = snap.centers[state.activeCenter];
    const fcol = cssColor(CENTER_META[state.activeCenter].cssVar);

    const trailPts = state.eraSnapshots.map((sn) => sn.centers[state.activeCenter]);
    const trailPath = trailPts
      .map((p, i) => `${i === 0 ? "M" : "L"}${px(p.lon).toFixed(1)},${py(p.lat).toFixed(1)}`)
      .join(" ");

    container.innerHTML = `
      <svg class="fallback-svg" viewBox="0 0 ${W} ${H}">
        ${state.showHistory ? `<path d="${trailPath}" fill="none" stroke="${fcol}" stroke-width="3" opacity="0.8"/>` : ""}
        ${state.showSpokes ? snap.members.filter((m) => state.enabledIds.has(m.id)).map((m) => `<line x1="${px(m.lon)}" y1="${py(m.lat)}" x2="${px(fc.lon)}" y2="${py(fc.lat)}" stroke="${fcol}" stroke-width="1.5" stroke-dasharray="4 4" opacity="0.5"/>`).join("") : ""}
        ${snap.members.map((m) => `<g opacity="${state.enabledIds.has(m.id) ? 1 : 0.35}"><circle cx="${px(m.lon)}" cy="${py(m.lat)}" r="5.5" fill="var(--pin-fill)" stroke="var(--pin-stroke)" stroke-width="2"/><text x="${px(m.lon)}" y="${py(m.lat) - 10}" text-anchor="middle" fill="var(--ink)" font-size="12" font-weight="600">${m.name}</text></g>`).join("")}
        <circle cx="${px(fc.lon)}" cy="${py(fc.lat)}" r="8.5" fill="${fcol}" stroke="var(--center-badge-bg)" stroke-width="2.5"/>
      </svg>
    `;
  }

  function render() {
    const state = getState();
    if (!state.eraSnapshots.length) return;
    if (!hasLeaflet) {
      renderOfflineFallback(state);
      return;
    }

    layers.circle.clearLayers();
    layers.spokes.clearLayers();
    layers.history.clearLayers();
    layers.members.clearLayers();
    layers.centers.clearLayers();
    memberMarkers.clear();

    const snap = state.eraSnapshots[state.eraIndex];
    const era = state.eras[state.eraIndex];
    const activePts = snap.members.filter((m) => state.enabledIds.has(m.id));
    const focusCenter = snap.centers[state.activeCenter];
    const focusColor = cssColor(CENTER_META[state.activeCenter].cssVar);
    const cyanColor = cssColor("--cyan");
    const mm = snap.centers.minimax;

    // 1. Minimax enclosing circle
    if (state.showCircle && mm.radiusKm > 0) {
      const isMm = state.activeCenter === "minimax";
      L.circle([mm.lat, mm.lon], {
        radius: mm.radiusKm * 1000,
        color: cyanColor,
        weight: isMm ? 2.2 : 1.3,
        opacity: isMm ? 0.9 : 0.4,
        dashArray: "6 6",
        fillColor: cyanColor,
        fillOpacity: isMm ? 0.09 : 0.025,
        interactive: false,
      }).addTo(layers.circle);
    }

    // 2. Spokes from active members to active center
    if (state.showSpokes) {
      for (const m of activePts) {
        const isEdge = state.activeCenter === "minimax" && mm.boundaryIds.includes(m.id);
        L.polyline(
          [[m.lat, m.lon], [focusCenter.lat, focusCenter.lon]],
          {
            color: focusColor,
            weight: isEdge ? 1.8 : 1.1,
            opacity: isEdge ? 0.82 : 0.34,
            dashArray: isEdge ? null : "3 5",
            interactive: false,
          }
        ).addTo(layers.spokes);
      }
    }

    // 3. Historical center-shift trail & mover relocation arc
    if (state.showHistory) {
      const trailCoords = state.eraSnapshots.map((s) => {
        const c = s.centers[state.activeCenter];
        return [c.lat, c.lon];
      });

      if (state.eraIndex > 0) {
        L.polyline(trailCoords.slice(0, state.eraIndex + 1), {
          color: focusColor,
          weight: 2.6,
          opacity: 0.88,
          lineCap: "round",
          lineJoin: "round",
          interactive: false,
        }).addTo(layers.history);
      }

      if (state.eraIndex < state.eras.length - 1) {
        L.polyline(trailCoords.slice(state.eraIndex), {
          color: focusColor,
          weight: 1.8,
          opacity: 0.34,
          dashArray: "3 5",
          interactive: false,
        }).addTo(layers.history);
      }

      for (let i = 0; i < state.eras.length; i++) {
        if (i === state.eraIndex) continue;
        const [lat, lon] = trailCoords[i];
        const isFuture = i > state.eraIndex;
        const dotIcon = L.divIcon({
          className: "",
          iconSize: [10, 10],
          iconAnchor: [5, 5],
          html: `<div class="pin-trail-dot" data-future="${isFuture}" style="--c-col:${focusColor}" title="${state.eras[i].dateLabel}: ${state.eras[i].event}"></div>`,
        });
        const dot = L.marker([lat, lon], { icon: dotIcon, zIndexOffset: 760 });
        dot.on("click", (e) => {
          L.DomEvent.stopPropagation(e);
          onSelectEra(i);
        });
        dot.addTo(layers.history);
      }

      if (era.moverId && era.from) {
        const mover = snap.members.find((m) => m.id === era.moverId);
        if (mover && state.enabledIds.has(mover.id)) {
          L.polyline(
            [[era.from.lat, era.from.lon], [mover.lat, mover.lon]],
            {
              color: focusColor,
              weight: 1.6,
              opacity: 0.65,
              dashArray: "5 4",
              interactive: false,
            }
          ).addTo(layers.history);

          const ghostIcon = L.divIcon({
            className: "",
            iconSize: [10, 10],
            iconAnchor: [5, 5],
            html: `<div class="pin-ghost" title="${mover.name}'s previous location"></div>`,
          });
          L.marker([era.from.lat, era.from.lon], {
            icon: ghostIcon,
            interactive: false,
            zIndexOffset: 150,
          }).addTo(layers.history);
        }
      }
    }

    // 4. Member pins
    for (const m of snap.members) {
      const enabled = state.enabledIds.has(m.id);
      const selected = state.inspectedMemberId === m.id;
      const isMover = state.showHistory && era.moverId === m.id;
      const icon = L.divIcon({
        className: "",
        iconSize: [14, 14],
        iconAnchor: [7, 7],
        html: `
          <div class="pin-member" data-enabled="${enabled}" data-selected="${selected}" data-mover="${isMover}" style="--active-accent:${focusColor}">
            <div class="pin-member-dot"></div>
            <span class="pin-label" data-pos="${m.labelPos}">${m.name}</span>
          </div>
        `,
      });
      const marker = L.marker([m.lat, m.lon], {
        icon,
        zIndexOffset: selected ? 600 : isMover ? 450 : enabled ? 200 : 50,
      });
      marker.on("click", (e) => {
        L.DomEvent.stopPropagation(e);
        onSelectMember(m.id);
      });
      marker.addTo(layers.members);
      memberMarkers.set(m.id, marker);
    }

    // 5. Three centers
    for (const kind of ["minimax", "centroid", "median"]) {
      const meta = CENTER_META[kind];
      const data = snap.centers[kind];
      const isActive = state.activeCenter === kind;
      const col = cssColor(meta.cssVar);

      const icon = L.divIcon({
        className: "",
        iconSize: [28, 28],
        iconAnchor: [14, 14],
        html: `
          <div class="pin-center" data-active="${isActive}" style="--c-col:${col}">
            <span class="pin-pulse"></span>
            <span class="pin-center-badge">${meta.glyph}</span>
            <span class="pin-label" data-pos="${meta.labelPos}">${meta.mapLabel}</span>
          </div>
        `,
      });

      const marker = L.marker([data.lat, data.lon], {
        icon,
        zIndexOffset: isActive ? 950 : 680,
      });
      marker.on("click", (e) => {
        L.DomEvent.stopPropagation(e);
        onSelectCenter(kind);
      });
      marker.addTo(layers.centers);
    }
  }

  return {
    hasLeaflet,
    init,
    syncBaseLayers,
    fitAllBounds,
    flyToMember,
    syncMemberPins,
    render,
  };
}
