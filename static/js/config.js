export const BASEMAP_ATTRIBUTION =
  'Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';

export const BASEMAP_URLS = {
  lightBase:
    "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
  lightRef:
    "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
  darkBase:
    "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
  darkRef:
    "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
};

// Map/UI labels: "Median" in Settings is labelled "Motherland Capital" on the map
export const CENTER_META = {
  centroid: {
    name: "Centroid",
    mapLabel: "Centroid",
    desc: "Geographic mean of all active coordinates on Earth's surface — balances positions equally, though distant outliers pull it.",
    cssVar: "--crimson",
    labelPos: "bottom",
    glyph: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="6"/><circle cx="10" cy="10" r="2" fill="currentColor" stroke="none"/></svg>`,
  },
  median: {
    name: "Motherland Capital",
    mapLabel: "Motherland Capital",
    desc: "Geometric median minimizing total travel distance across the group — resists outliers and anchors Motherland Capital.",
    cssVar: "--gold",
    labelPos: "top",
    glyph: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><polygon points="10,2.5 17.5,10 10,17.5 2.5,10"/><circle cx="10" cy="10" r="2" fill="currentColor" stroke="none"/></svg>`,
  },
  minimax: {
    name: "Minimax",
    mapLabel: "Minimax",
    desc: "Center of the smallest circle enclosing everyone — minimizes the longest commute for the farthest member.",
    cssVar: "--cyan",
    labelPos: "left",
    glyph: `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="7" stroke-dasharray="3.2 2.2"/><circle cx="10" cy="10" r="2.3" fill="currentColor" stroke="none"/></svg>`,
  },
};

export const fmtCoords = (lat, lon) => `${lat.toFixed(6)}, ${lon.toFixed(6)}`;
export const fmtKm = (km) => `${km.toFixed(2)} km`;
export const gmapsUrl = (lat, lon) =>
  `https://www.google.com/maps?q=${lat.toFixed(6)},${lon.toFixed(6)}`;
export const cssColor = (varName) =>
  getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
