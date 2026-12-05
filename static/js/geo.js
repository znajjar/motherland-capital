const EARTH_R = 6371.0088;
export const RAD = Math.PI / 180;
const DEG = 180 / Math.PI;

export function haversineKm(lat1, lon1, lat2, lon2) {
  const p1 = lat1 * RAD;
  const p2 = lat2 * RAD;
  const dp = (lat2 - lat1) * RAD;
  const dl = (lon2 - lon1) * RAD;
  const a =
    Math.sin(dp / 2) ** 2 +
    Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * EARTH_R * Math.asin(Math.min(1, Math.sqrt(a)));
}

export function computeCentroid(pts) {
  if (pts.length === 1) return { lat: pts[0].lat, lon: pts[0].lon };
  let x = 0;
  let y = 0;
  let z = 0;
  for (const p of pts) {
    const rl = p.lat * RAD;
    const rlo = p.lon * RAD;
    x += Math.cos(rl) * Math.cos(rlo);
    y += Math.cos(rl) * Math.sin(rlo);
    z += Math.sin(rl);
  }
  return {
    lat: Math.atan2(z / pts.length, Math.hypot(x / pts.length, y / pts.length)) * DEG,
    lon: Math.atan2(y / pts.length, x / pts.length) * DEG,
  };
}

function makeTangent(origin) {
  const kmLat = (Math.PI * EARTH_R) / 180;
  const kmLon = kmLat * Math.cos(origin.lat * RAD);
  return {
    toXY: (lat, lon) => [(lon - origin.lon) * kmLon, (lat - origin.lat) * kmLat],
    toLL: (x, y) => ({ lat: origin.lat + y / kmLat, lon: origin.lon + x / kmLon }),
  };
}

function refine(lat0, lon0, fn, initStep) {
  let bestLat = lat0;
  let bestLon = lon0;
  let bestVal = fn(lat0, lon0);
  let step = initStep;
  const dirs = [
    [1, 0], [-1, 0], [0, 1], [0, -1],
    [1, 1], [1, -1], [-1, 1], [-1, -1],
  ];
  for (let it = 0; it < 36; it++) {
    let improved = true;
    let guard = 0;
    while (improved && guard++ < 64) {
      improved = false;
      for (const [dy, dx] of dirs) {
        const v = fn(bestLat + dy * step, bestLon + dx * step);
        if (v < bestVal - 1e-12) {
          bestVal = v;
          bestLat += dy * step;
          bestLon += dx * step;
          improved = true;
        }
      }
    }
    step *= 0.5;
  }
  return { lat: bestLat, lon: bestLon, value: bestVal };
}

export function computeGeometricMedian(pts, centroid) {
  if (pts.length <= 2) return { ...centroid };
  const proj = makeTangent(centroid);
  const xy = pts.map((p) => proj.toXY(p.lat, p.lon));
  let gx = 0;
  let gy = 0;

  for (let i = 0; i < 4000; i++) {
    let numX = 0;
    let numY = 0;
    let den = 0;
    let cIdx = -1;
    for (let k = 0; k < xy.length; k++) {
      const d = Math.hypot(gx - xy[k][0], gy - xy[k][1]);
      if (d < 1e-9) {
        cIdx = k;
        continue;
      }
      const w = 1 / d;
      numX += xy[k][0] * w;
      numY += xy[k][1] * w;
      den += w;
    }
    if (cIdx !== -1) {
      let rx = 0;
      let ry = 0;
      for (let k = 0; k < xy.length; k++) {
        if (k === cIdx) continue;
        const d = Math.hypot(xy[cIdx][0] - xy[k][0], xy[cIdx][1] - xy[k][1]);
        rx += (xy[k][0] - xy[cIdx][0]) / d;
        ry += (xy[k][1] - xy[cIdx][1]) / d;
      }
      if (Math.hypot(rx, ry) <= 1) break;
    }
    if (den === 0) break;
    const nx = numX / den;
    const ny = numY / den;
    if (Math.hypot(nx - gx, ny - gy) < 1e-11) {
      gx = nx;
      gy = ny;
      break;
    }
    gx = nx;
    gy = ny;
  }

  const seed = proj.toLL(gx, gy);
  const res = refine(
    seed.lat,
    seed.lon,
    (lat, lon) => pts.reduce((s, p) => s + haversineKm(lat, lon, p.lat, p.lon), 0),
    1e-4
  );
  return { lat: res.lat, lon: res.lon };
}

export function computeMinimaxCenter(pts, centroid) {
  if (pts.length === 1) {
    return { lat: pts[0].lat, lon: pts[0].lon, radiusKm: 0, boundaryIds: [pts[0].id] };
  }
  if (pts.length === 2) {
    return {
      lat: centroid.lat,
      lon: centroid.lon,
      radiusKm: haversineKm(centroid.lat, centroid.lon, pts[0].lat, pts[0].lon),
      boundaryIds: pts.map((p) => p.id),
    };
  }

  const proj = makeTangent(centroid);
  const xy = pts.map((p) => proj.toXY(p.lat, p.lon));
  const n = xy.length;

  const c2 = (a, b) => [
    (a[0] + b[0]) / 2,
    (a[1] + b[1]) / 2,
    Math.hypot(a[0] - b[0], a[1] - b[1]) / 2,
  ];
  const c3 = (a, b, c) => {
    const [ax, ay] = a;
    const [bx, by] = b;
    const [cx, cy] = c;
    const d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by));
    if (Math.abs(d) < 1e-12) return null;
    const a2 = ax * ax + ay * ay;
    const b2 = bx * bx + by * by;
    const c2v = cx * cx + cy * cy;
    const ux = (a2 * (by - cy) + b2 * (cy - ay) + c2v * (ay - by)) / d;
    const uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2v * (bx - ax)) / d;
    return [ux, uy, Math.hypot(ux - ax, uy - ay)];
  };
  const coversAll = (c) =>
    xy.every((p) => Math.hypot(p[0] - c[0], p[1] - c[1]) <= c[2] + 1e-8);

  let best = [0, 0, Infinity];
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const c = c2(xy[i], xy[j]);
      if (c[2] < best[2] && coversAll(c)) best = c;
    }
  }
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      for (let k = j + 1; k < n; k++) {
        const c = c3(xy[i], xy[j], xy[k]);
        if (c && c[2] < best[2] && coversAll(c)) best = c;
      }
    }
  }

  const seed = proj.toLL(best[0], best[1]);
  const res = refine(
    seed.lat,
    seed.lon,
    (lat, lon) => Math.max(...pts.map((p) => haversineKm(lat, lon, p.lat, p.lon))),
    1e-3
  );
  const boundaryIds = pts
    .filter((p) => Math.abs(haversineKm(res.lat, res.lon, p.lat, p.lon) - res.value) < 0.03)
    .map((p) => p.id);
  return { lat: res.lat, lon: res.lon, radiusKm: res.value, boundaryIds };
}

export function computeStats(center, pts) {
  const dists = pts.map((p) => ({
    id: p.id,
    name: p.name,
    km: haversineKm(center.lat, center.lon, p.lat, p.lon),
  }));
  const total = dists.reduce((s, d) => s + d.km, 0);
  const avg = total / dists.length;
  const maxItem = dists.reduce((a, b) => (b.km > a.km ? b : a), dists[0]);
  return { total, avg, maxItem };
}

export function membersAtEra(baseMembers, eras, eraIdx) {
  const byId = new Map(baseMembers.map((m) => [m.id, { ...m }]));
  for (let i = eras.length - 1; i > eraIdx; i--) {
    const era = eras[i];
    if (era.moverId && era.from && byId.has(era.moverId)) {
      const target = byId.get(era.moverId);
      target.lat = era.from.lat;
      target.lon = era.from.lon;
    }
  }
  return [...byId.values()];
}

export function buildEraSnapshots(baseMembers, eras, enabledIds) {
  return eras.map((era) => {
    const members = membersAtEra(baseMembers, eras, era.idx);
    const activePts = members.filter((m) => enabledIds.has(m.id));
    const centroid = computeCentroid(activePts);
    const median = computeGeometricMedian(activePts, centroid);
    const minimax = computeMinimaxCenter(activePts, centroid);
    return {
      eraIdx: era.idx,
      members,
      centers: {
        centroid: { ...centroid, stats: computeStats(centroid, activePts) },
        median: { ...median, stats: computeStats(median, activePts) },
        minimax: { ...minimax, stats: computeStats(minimax, activePts) },
      },
    };
  });
}
