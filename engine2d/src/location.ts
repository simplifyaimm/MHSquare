// Parametric location backgrounds in the flat storybook style: far / mid / near layers for parallax,
// a floor line the characters stand on, time-of-day tint and festival dressing.

import type { Dressing, LocationSpec, TimeOfDay } from "./types.ts";
import { TIME_TINT, shade } from "./palette.ts";
import { rand } from "./rng.ts";

export interface BuiltLocation {
  worldW: number;
  H: number;
  floorY: number;
  far: string;
  mid: string;
  near: string;
  tint: { color: string; opacity: number };
  night: boolean;
}

const r1 = (v: number) => Math.round(v * 10) / 10;
const rect = (x: number, y: number, w: number, h: number, fill: string, extra = "") =>
  `<rect x="${r1(x)}" y="${r1(y)}" width="${r1(w)}" height="${r1(h)}" fill="${fill}"${extra}/>`;
const P = (d: string, fill: string, extra = "") => `<path d="${d}" fill="${fill}"${extra}/>`;
const circle = (x: number, y: number, r: number, fill: string, extra = "") =>
  `<circle cx="${r1(x)}" cy="${r1(y)}" r="${r1(r)}" fill="${fill}"${extra}/>`;
const line = (x1: number, y1: number, x2: number, y2: number, c: string, w: number, extra = "") =>
  `<line x1="${r1(x1)}" y1="${r1(y1)}" x2="${r1(x2)}" y2="${r1(y2)}" stroke="${c}" stroke-width="${w}" stroke-linecap="round"${extra}/>`;

/** A painted backdrop: one image wider than the frame, in the characters' layer (no parallax, so the floor they
 * stand on never slides under them); the time of day is the usual tint. */
function painted(spec: LocationSpec, W: number, H: number, time: TimeOfDay): BuiltLocation {
  const worldW = W * 1.25;
  const href = spec.image!.replace(/&/g, "&amp;").replace(/"/g, "&quot;");
  const mid = `<image href="${href}" x="0" y="0" width="${r1(worldW)}" height="${r1(H)}" preserveAspectRatio="xMidYMid slice"/>` +
    `<rect x="0" y="0" width="${r1(worldW)}" height="${r1(H)}" fill="url(#e2d-vignette)"/>`;
  return { worldW, H, floorY: H * (spec.floor ?? 0.87), far: "", mid, near: "", tint: TIME_TINT[time], night: time === "night" };
}

const SKY: Record<TimeOfDay, string> = { morning: "#bfe1f2", noon: "#9fd3ee", evening: "#f4b26b", night: "#1b2550" };

function sky(worldW: number, H: number, time: TimeOfDay): string {
  let s = rect(0, 0, worldW, H, SKY[time]);
  s += rect(0, H * 0.32, worldW, H * 0.2, shade(SKY[time], 0.12));
  if (time === "night") {
    s += circle(worldW * 0.78, H * 0.13, 42, "#f4efd6");
    for (let i = 0; i < 40; i++) s += circle(rand("star", i) * worldW, rand("stary", i) * H * 0.4, 1.6 + rand("sr", i) * 1.6, "#f4efd6", ' opacity="0.8"');
  } else if (time === "evening") s += circle(worldW * 0.2, H * 0.3, 70, "#f9d98a");
  else s += circle(worldW * 0.82, H * 0.12, 54, "#fff3c4");
  return s;
}

function tree(x: number, base: number, h: number, c: string): string {
  return rect(x - h * 0.05, base - h * 0.45, h * 0.1, h * 0.45, shade(c, -0.45)) +
    circle(x, base - h * 0.62, h * 0.3, c) + circle(x - h * 0.22, base - h * 0.5, h * 0.22, shade(c, -0.06)) + circle(x + h * 0.24, base - h * 0.52, h * 0.24, shade(c, 0.05));
}

function plantPot(x: number, base: number, k: number, pot: string, leaf: string): string {
  let s = "";
  for (let i = 0; i < 7; i++) {
    const a = -Math.PI / 2 + (i - 3) * 0.32;
    s += P(`M ${r1(x)} ${r1(base - 70 * k)} Q ${r1(x + Math.cos(a) * 60 * k)} ${r1(base - 70 * k + Math.sin(a) * 120 * k)} ${r1(x + Math.cos(a) * 110 * k)} ${r1(base - 70 * k + Math.sin(a) * 160 * k)} Q ${r1(x + Math.cos(a) * 40 * k)} ${r1(base - 70 * k + Math.sin(a) * 60 * k)} ${r1(x)} ${r1(base - 70 * k)} Z`, i % 2 ? leaf : shade(leaf, -0.12));
  }
  s += P(`M ${r1(x - 46 * k)} ${r1(base - 80 * k)} L ${r1(x + 46 * k)} ${r1(base - 80 * k)} L ${r1(x + 34 * k)} ${r1(base)} L ${r1(x - 34 * k)} ${r1(base)} Z`, pot);
  s += rect(x - 52 * k, base - 92 * k, 104 * k, 16 * k, shade(pot, -0.12));
  return s;
}

function windowGrill(x: number, y: number, w: number, h: number, frame: string, glass: string, night: boolean): string {
  let s = rect(x - 10, y - 10, w + 20, h + 20, frame) + rect(x, y, w, h, night ? "#f6c766" : glass);
  for (let i = 1; i < 4; i++) s += line(x + (w * i) / 4, y, x + (w * i) / 4, y + h, shade(frame, -0.25), 4);
  s += line(x, y + h / 2, x + w, y + h / 2, shade(frame, -0.25), 4);
  return s;
}

function door(x: number, base: number, w: number, h: number, wood: string): string {
  let s = rect(x - 14, base - h - 14, w + 28, h + 14, shade(wood, -0.3)) + rect(x, base - h, w, h, wood);
  s += line(x + w / 2, base - h, x + w / 2, base, shade(wood, -0.3), 4);
  for (const yy of [0.22, 0.5, 0.78]) {
    s += rect(x + 14, base - h * yy - 30, w / 2 - 28, 56, shade(wood, -0.1)) + rect(x + w / 2 + 14, base - h * yy - 30, w / 2 - 28, 56, shade(wood, -0.1));
  }
  s += circle(x + w / 2 - 14, base - h * 0.5, 6, "#d6a64a") + circle(x + w / 2 + 14, base - h * 0.5, 6, "#d6a64a");
  return s;
}

function garland(x1: number, x2: number, y: number, sag: number): string {
  let s = "";
  const n = Math.max(6, Math.round((x2 - x1) / 26));
  for (let i = 0; i <= n; i++) {
    const k = i / n;
    const x = x1 + (x2 - x1) * k;
    const yy = y + Math.sin(Math.PI * k) * sag;
    s += circle(x, yy, 10, i % 2 ? "#f2a72e" : "#e8833a");
  }
  return s;
}

function lights(x1: number, x2: number, y: number, sag: number, seed: string): string {
  const cols = ["#ffd54a", "#ff7a59", "#7be0ff", "#9bff8a", "#ff8ad8"];
  let s = `<path d="M ${r1(x1)} ${r1(y)} Q ${r1((x1 + x2) / 2)} ${r1(y + sag * 2)} ${r1(x2)} ${r1(y)}" fill="none" stroke="#3a2a22" stroke-width="2"/>`;
  const n = Math.round((x2 - x1) / 40);
  for (let i = 1; i < n; i++) {
    const k = i / n;
    const x = x1 + (x2 - x1) * k;
    const yy = y + 4 * k * (1 - k) * sag;
    const c = cols[Math.floor(rand(seed, i) * cols.length)];
    s += circle(x, yy + 8, 12, c, ' opacity="0.35"') + circle(x, yy + 8, 6, c);
  }
  return s;
}

function diya(x: number, base: number): string {
  return P(`M ${r1(x - 22)} ${r1(base - 14)} Q ${r1(x)} ${r1(base + 8)} ${r1(x + 22)} ${r1(base - 14)} Z`, "#b5532a") +
    P(`M ${r1(x)} ${r1(base - 40)} Q ${r1(x + 9)} ${r1(base - 24)} ${r1(x)} ${r1(base - 14)} Q ${r1(x - 9)} ${r1(base - 24)} ${r1(x)} ${r1(base - 40)} Z`, "#ffcc33") +
    circle(x, base - 26, 26, "#ffcc33", ' opacity="0.22"');
}

function rangoli(cx: number, cy: number, r: number): string {
  const cols = ["#e8833a", "#c2307a", "#f2d23a", "#1f8a8a", "#f6f3ec"];
  let s = "";
  for (let ring = 4; ring >= 0; ring--) {
    s += `<ellipse cx="${r1(cx)}" cy="${r1(cy)}" rx="${r1(r * (ring + 1) / 5)}" ry="${r1((r * (ring + 1)) / 5 * 0.32)}" fill="${cols[ring]}"/>`;
  }
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2;
    s += `<ellipse cx="${r1(cx + Math.cos(a) * r * 0.7)}" cy="${r1(cy + Math.sin(a) * r * 0.7 * 0.32)}" rx="${r1(r * 0.16)}" ry="${r1(r * 0.06)}" fill="#f6f3ec"/>`;
  }
  return s;
}

// --------------------------------------------------------------------------------------------- templates

function villageCourtyard(W: number, H: number, time: TimeOfDay, dress: Dressing[], pal: Record<string, string>): BuiltLocation {
  const worldW = W * 1.3,
    floorY = H * 0.88;
  const night = time === "night";
  const wall = pal.wall ?? "#d9a46c",
    wallTop = pal.wallTop ?? "#b9814f",
    ground = pal.ground ?? "#c99a63",
    wood = pal.wood ?? "#7a4a2a";
  let far = sky(worldW, H, time);
  for (let i = 0; i < 7; i++) far += tree(worldW * (0.05 + i * 0.15) + rand("tr", i) * 60, H * 0.5, 260 + rand("th", i) * 120, night ? "#1f3b2c" : "#5d9a4a");
  let mid = "";
  // the house: a long mud wall with a tiled roof edge
  const wy = H * 0.3;
  mid += rect(0, wy, worldW, floorY - wy, wall);
  mid += rect(0, wy - 40, worldW, 46, wallTop);
  for (let x = 0; x < worldW; x += 46) mid += P(`M ${r1(x)} ${r1(wy - 40)} Q ${r1(x + 23)} ${r1(wy - 64)} ${r1(x + 46)} ${r1(wy - 40)} Z`, "#a5432c");
  mid += rect(0, floorY - 70, worldW, 70, shade(wall, -0.12)); // plinth
  // wall texture: a few dabs of the shadow tone
  for (let i = 0; i < 26; i++) mid += `<ellipse cx="${r1(rand("wx", i) * worldW)}" cy="${r1(wy + 40 + rand("wy", i) * (floorY - wy - 140))}" rx="${r1(24 + rand("wr", i) * 30)}" ry="9" fill="${shade(wall, -0.07)}"/>`;
  const dx = worldW * 0.5 - 110;
  mid += door(dx, floorY - 70, 220, 330, wood);
  if (dress.includes("marigold") || dress.includes("diwali_lights")) mid += garland(dx - 20, dx + 240, floorY - 418, 40);
  mid += windowGrill(worldW * 0.2, wy + 90, 190, 150, wood, "#30404f", night);
  mid += windowGrill(worldW * 0.72, wy + 90, 190, 150, wood, "#30404f", night);
  // niche with a lamp
  mid += P(`M ${r1(worldW * 0.36)} ${r1(wy + 260)} L ${r1(worldW * 0.36)} ${r1(wy + 180)} Q ${r1(worldW * 0.36 + 40)} ${r1(wy + 140)} ${r1(worldW * 0.36 + 80)} ${r1(wy + 180)} L ${r1(worldW * 0.36 + 80)} ${r1(wy + 260)} Z`, shade(wall, -0.25));
  mid += diya(worldW * 0.36 + 40, wy + 258);
  // the courtyard floor
  mid += rect(0, floorY - 6, worldW, H - floorY + 6, ground);
  mid += rect(0, floorY - 6, worldW, 10, shade(ground, -0.15));
  for (let i = 0; i < 18; i++) mid += `<ellipse cx="${r1(rand("gx", i) * worldW)}" cy="${r1(floorY + 30 + rand("gy", i) * (H - floorY - 40))}" rx="${r1(30 + rand("gr", i) * 50)}" ry="6" fill="${shade(ground, -0.08)}"/>`;
  // tulsi platform
  const tx = worldW * 0.12;
  mid += rect(tx - 70, floorY - 150, 140, 150, "#e9d9bf") + rect(tx - 82, floorY - 168, 164, 22, "#d8c4a3");
  mid += plantPot(tx, floorY - 168, 0.55, "#e9d9bf", "#3f8a3a");
  // water pots
  mid += circle(worldW * 0.86, floorY - 36, 40, "#b5532a") + circle(worldW * 0.86 + 70, floorY - 30, 32, "#a34a25") + rect(worldW * 0.86 - 14, floorY - 86, 28, 18, "#8f3f1f");
  if (dress.includes("diwali_lights")) {
    mid += lights(0, worldW, wy - 30, 50, "dl");
    for (let i = 0; i < 6; i++) mid += diya(worldW * (0.3 + i * 0.07), floorY + 6);
  }
  if (dress.includes("diwali_lights") || dress.includes("holi_colours")) mid += rangoli(worldW * 0.5, floorY + 70, 150);
  if (dress.includes("holi_colours"))
    for (let i = 0; i < 14; i++) mid += `<ellipse cx="${r1(rand("hx", i) * worldW)}" cy="${r1(floorY + 20 + rand("hy", i) * 90)}" rx="${r1(30 + rand("hr", i) * 40)}" ry="10" fill="${["#e0457b", "#f2d23a", "#3fb56b", "#3f7be0"][i % 4]}" opacity="0.8"/>`;
  let near = plantPot(worldW * 0.02, H + 10, 1.25, "#b5532a", "#2f7a34") + plantPot(worldW * 0.98, H + 10, 1.15, "#a34a25", "#367d33");
  void near;
  near = plantPot(60, H + 20, 1.3, "#b5532a", "#2f7a34") + plantPot(worldW - 60, H + 20, 1.2, "#a34a25", "#367d33");
  return { worldW, H, floorY, far, mid, near, tint: TIME_TINT[time], night };
}

function livingRoom(W: number, H: number, time: TimeOfDay, dress: Dressing[], pal: Record<string, string>): BuiltLocation {
  const worldW = W * 1.25,
    floorY = H * 0.88;
  const night = time === "night";
  const wall = pal.wall ?? "#e9d6a8",
    trim = pal.trim ?? "#b98a52",
    floor = pal.floor ?? "#c9a27a",
    sofa = pal.sofa ?? "#8c1c2b";
  let far = rect(0, 0, worldW, H, wall);
  for (let x = 40; x < worldW; x += 120) far += rect(x, 0, 6, floorY, shade(wall, -0.05)); // subtle wallpaper stripes
  far += rect(0, H * 0.06, worldW, 18, trim);
  // window with curtains
  const wx = worldW * 0.66;
  far += rect(wx, H * 0.18, 300, 260, time === "night" ? "#1b2550" : SKY[time]);
  if (!night) far += tree(wx + 220, H * 0.18 + 300, 220, "#6aa84f");
  else far += circle(wx + 220, H * 0.27, 26, "#f4efd6");
  far += rect(wx - 12, H * 0.18 - 12, 324, 14, trim) + rect(wx - 12, H * 0.18 + 260, 324, 16, trim) + rect(wx + 145, H * 0.18, 10, 260, trim);
  far += P(`M ${r1(wx - 40)} ${r1(H * 0.16)} L ${r1(wx + 60)} ${r1(H * 0.16)} Q ${r1(wx + 30)} ${r1(H * 0.35)} ${r1(wx + 50)} ${r1(H * 0.55)} L ${r1(wx - 40)} ${r1(H * 0.55)} Z`, "#c7362f");
  far += P(`M ${r1(wx + 340)} ${r1(H * 0.16)} L ${r1(wx + 240)} ${r1(H * 0.16)} Q ${r1(wx + 270)} ${r1(H * 0.35)} ${r1(wx + 250)} ${r1(H * 0.55)} L ${r1(wx + 340)} ${r1(H * 0.55)} Z`, "#c7362f");
  // framed family photo and a wall clock
  far += rect(worldW * 0.3, H * 0.2, 200, 150, trim) + rect(worldW * 0.3 + 12, H * 0.2 + 12, 176, 126, "#f1e6cf");
  far += circle(worldW * 0.3 + 70, H * 0.2 + 60, 22, "#8a5a3a") + circle(worldW * 0.3 + 130, H * 0.2 + 64, 20, "#5a3720") + rect(worldW * 0.3 + 46, H * 0.2 + 84, 48, 50, "#c7362f") + rect(worldW * 0.3 + 108, H * 0.2 + 86, 44, 48, "#1f5e45");
  if (dress.includes("marigold")) far += garland(worldW * 0.3 - 10, worldW * 0.3 + 210, H * 0.2 - 4, 30);
  far += circle(worldW * 0.15, H * 0.24, 50, trim) + circle(worldW * 0.15, H * 0.24, 42, "#fbf6ee") + line(worldW * 0.15, H * 0.24, worldW * 0.15, H * 0.24 - 30, "#2a1d18", 5) + line(worldW * 0.15, H * 0.24, worldW * 0.15 + 20, H * 0.24 + 8, "#2a1d18", 5);
  let mid = rect(0, floorY - 20, worldW, 20, trim); // skirting
  mid += rect(0, floorY, worldW, H - floorY, floor);
  for (let x = 0; x < worldW; x += 160) mid += line(x, floorY, x - 60, H, shade(floor, -0.12), 3);
  mid += line(0, floorY + 60, worldW, floorY + 60, shade(floor, -0.12), 3);
  // sofa against the back wall
  const sx = worldW * 0.42;
  mid += rect(sx, floorY - 230, 460, 120, sofa) + rect(sx - 30, floorY - 170, 520, 100, shade(sofa, 0.08));
  mid += rect(sx - 50, floorY - 200, 60, 150, shade(sofa, -0.12)) + rect(sx + 450, floorY - 200, 60, 150, shade(sofa, -0.12));
  mid += rect(sx - 30, floorY - 70, 18, 70, "#4a2f1f") + rect(sx + 472, floorY - 70, 18, 70, "#4a2f1f");
  mid += rect(sx + 60, floorY - 215, 90, 70, "#f2a72e", ' rx="14"') + rect(sx + 310, floorY - 215, 90, 70, "#1f8a8a", ' rx="14"');
  // side table with a lamp
  const lx = worldW * 0.86;
  mid += rect(lx - 50, floorY - 120, 100, 14, "#6b4426") + rect(lx - 40, floorY - 106, 10, 106, "#6b4426") + rect(lx + 30, floorY - 106, 10, 106, "#6b4426");
  mid += rect(lx - 6, floorY - 210, 12, 90, "#3a2a22") + P(`M ${r1(lx - 50)} ${r1(floorY - 200)} L ${r1(lx + 50)} ${r1(floorY - 200)} L ${r1(lx + 34)} ${r1(floorY - 270)} L ${r1(lx - 34)} ${r1(floorY - 270)} Z`, night ? "#ffd780" : "#f1e6cf");
  if (night) mid += circle(lx, floorY - 230, 140, "#ffd780", ' opacity="0.18"');
  // rug
  mid += `<ellipse cx="${r1(worldW * 0.5)}" cy="${r1(floorY + 80)}" rx="420" ry="60" fill="#8c1c2b"/><ellipse cx="${r1(worldW * 0.5)}" cy="${r1(floorY + 80)}" rx="370" ry="46" fill="#c7362f"/><ellipse cx="${r1(worldW * 0.5)}" cy="${r1(floorY + 80)}" rx="200" ry="24" fill="#f2a72e"/>`;
  if (dress.includes("diwali_lights")) {
    mid += lights(0, worldW, H * 0.1, 40, "lr");
    for (let i = 0; i < 4; i++) mid += diya(worldW * (0.2 + i * 0.05), floorY - 4);
  }
  const near = plantPot(70, H + 20, 1.2, "#2f6f8f", "#3f8a3a");
  return { worldW, H, floorY, far, mid, near, tint: TIME_TINT[time], night };
}

function mansionHall(W: number, H: number, time: TimeOfDay, dress: Dressing[], pal: Record<string, string>): BuiltLocation {
  const worldW = W * 1.35,
    floorY = H * 0.88;
  const night = time === "night";
  const wall = pal.wall ?? "#efe3c8",
    gold = pal.gold ?? "#c9a24a",
    marble = pal.marble ?? "#f3eee6",
    carpet = pal.carpet ?? "#7a1424";
  let far = rect(0, 0, worldW, H, wall);
  // arches between pillars
  for (let i = 0; i < 5; i++) {
    const ax = worldW * (0.1 + i * 0.2);
    far += P(`M ${r1(ax - 110)} ${r1(floorY)} L ${r1(ax - 110)} ${r1(H * 0.32)} Q ${r1(ax)} ${r1(H * 0.12)} ${r1(ax + 110)} ${r1(H * 0.32)} L ${r1(ax + 110)} ${r1(floorY)} Z`, shade(wall, -0.08));
    far += P(`M ${r1(ax - 90)} ${r1(floorY)} L ${r1(ax - 90)} ${r1(H * 0.34)} Q ${r1(ax)} ${r1(H * 0.17)} ${r1(ax + 90)} ${r1(H * 0.34)} L ${r1(ax + 90)} ${r1(floorY)} Z`, i === 2 ? (night ? "#1b2550" : "#9fd3ee") : shade(wall, -0.14));
  }
  // staircase silhouette at the back right
  for (let k = 0; k < 9; k++) far += rect(worldW * 0.7 + k * 40, floorY - 30 - k * 34, 420 - k * 40, 34, shade(wall, -0.18 - k * 0.006));
  far += line(worldW * 0.7, floorY - 60, worldW * 0.7 + 360, floorY - 340, gold, 8);
  // a large painting
  far += rect(worldW * 0.28, H * 0.14, 260, 190, gold) + rect(worldW * 0.28 + 14, H * 0.14 + 14, 232, 162, "#3f6a4f");
  far += circle(worldW * 0.28 + 130, H * 0.14 + 95, 50, "#e8b04a");
  let mid = "";
  // pillars
  for (let i = 0; i < 6; i++) {
    const px = worldW * (0.0 + i * 0.2);
    mid += rect(px - 34, H * 0.1, 68, floorY - H * 0.1, "#f7f0df") + rect(px - 44, H * 0.1, 88, 30, gold) + rect(px - 44, floorY - 40, 88, 40, gold);
    mid += rect(px - 20, H * 0.1 + 30, 8, floorY - H * 0.1 - 70, shade("#f7f0df", -0.08));
  }
  // marble floor with a carpet runner
  mid += rect(0, floorY, worldW, H - floorY, marble);
  for (let x = 0; x < worldW; x += 140) mid += line(x, floorY, x - 80, H, shade(marble, -0.08), 3);
  mid += rect(0, floorY + 50, worldW, 4, shade(marble, -0.1));
  mid += P(`M ${r1(worldW * 0.3)} ${r1(floorY + 10)} L ${r1(worldW * 0.7)} ${r1(floorY + 10)} L ${r1(worldW * 0.76)} ${r1(H)} L ${r1(worldW * 0.24)} ${r1(H)} Z`, carpet);
  mid += P(`M ${r1(worldW * 0.32)} ${r1(floorY + 20)} L ${r1(worldW * 0.68)} ${r1(floorY + 20)} L ${r1(worldW * 0.73)} ${r1(H)} L ${r1(worldW * 0.27)} ${r1(H)} Z`, "none", ` stroke="${gold}" stroke-width="5"`);
  // chandelier
  const cx = worldW * 0.5;
  mid += line(cx, 0, cx, H * 0.1, gold, 5) + P(`M ${r1(cx - 120)} ${r1(H * 0.12)} Q ${r1(cx)} ${r1(H * 0.22)} ${r1(cx + 120)} ${r1(H * 0.12)} Z`, gold);
  for (let k = -3; k <= 3; k++) mid += circle(cx + k * 38, H * 0.13 + Math.abs(k) * -4 + 8, 9, night ? "#ffe08a" : "#fff6d8") + (night ? circle(cx + k * 38, H * 0.13 + 8, 24, "#ffe08a", ' opacity="0.25"') : "");
  // a grand sofa
  const sx = worldW * 0.12;
  mid += rect(sx, floorY - 210, 360, 110, "#5a1220") + rect(sx - 26, floorY - 150, 412, 90, "#7a1424") + rect(sx - 40, floorY - 190, 46, 130, gold) + rect(sx + 354, floorY - 190, 46, 130, gold);
  mid += rect(sx - 20, floorY - 60, 14, 60, gold) + rect(sx + 366, floorY - 60, 14, 60, gold);
  if (dress.includes("diwali_lights")) mid += lights(0, worldW, H * 0.08, 60, "mh");
  if (dress.includes("marigold")) for (let i = 0; i < 6; i++) mid += garland(worldW * i * 0.2 - 80, worldW * i * 0.2 + 80, H * 0.12, 40);
  const near = rect(worldW * 0.95, 0, 90, H, "#f7f0df") + rect(worldW * 0.95 - 10, 0, 110, 40, gold);
  return { worldW, H, floorY, far, mid, near, tint: TIME_TINT[time], night };
}

function car(x: number, base: number, body: string, night: boolean): string {
  // a big sedan, side view, facing right
  let s = P(`M ${r1(x)} ${r1(base - 40)} L ${r1(x)} ${r1(base - 110)} Q ${r1(x + 10)} ${r1(base - 130)} ${r1(x + 70)} ${r1(base - 134)} L ${r1(x + 150)} ${r1(base - 200)} Q ${r1(x + 250)} ${r1(base - 220)} ${r1(x + 360)} ${r1(base - 200)} L ${r1(x + 440)} ${r1(base - 140)} Q ${r1(x + 520)} ${r1(base - 130)} ${r1(x + 530)} ${r1(base - 100)} L ${r1(x + 530)} ${r1(base - 40)} Z`, body);
  s += P(`M ${r1(x + 165)} ${r1(base - 140)} L ${r1(x + 190)} ${r1(base - 190)} Q ${r1(x + 250)} ${r1(base - 202)} ${r1(x + 290)} ${r1(base - 192)} L ${r1(x + 290)} ${r1(base - 140)} Z`, night ? "#2b3b5c" : "#9cc9e2");
  s += P(`M ${r1(x + 305)} ${r1(base - 140)} L ${r1(x + 305)} ${r1(base - 190)} Q ${r1(x + 350)} ${r1(base - 188)} ${r1(x + 410)} ${r1(base - 140)} Z`, night ? "#2b3b5c" : "#9cc9e2");
  s += line(x + 20, base - 100, x + 510, base - 100, shade(body, 0.25), 3);
  s += rect(x + 505, base - 110, 25, 16, night ? "#ffe08a" : "#f4efd6", ' rx="4"');
  for (const wx of [x + 110, x + 420]) s += circle(wx, base - 38, 40, "#1a1a1a") + circle(wx, base - 38, 18, "#b8b8b8");
  return s;
}

function kitchen(W: number, H: number, time: TimeOfDay, dress: Dressing[], pal: Record<string, string>): BuiltLocation {
  const worldW = W * 1.2,
    floorY = H * 0.88;
  const night = time === "night";
  const wall = pal.wall ?? "#f1e3c4",
    tile = pal.tile ?? "#d8ecec",
    counter = pal.counter ?? "#7a7f86",
    wood = pal.wood ?? "#8a5a34";
  let far = rect(0, 0, worldW, H, wall);
  // tiled splash-back behind the counter
  const cy = floorY - 330;
  far += rect(0, cy - 230, worldW, 230, tile);
  for (let x = 0; x < worldW; x += 60) far += line(x, cy - 230, x, cy, shade(tile, -0.1), 2);
  for (let y = cy - 230; y < cy; y += 60) far += line(0, y, worldW, y, shade(tile, -0.1), 2);
  // window
  const wx = worldW * 0.55;
  far += windowGrill(wx, H * 0.08, 240, 180, wood, night ? "#1b2550" : SKY[time], night);
  // open shelf with steel utensils
  far += rect(worldW * 0.12, H * 0.14, 380, 14, wood) + rect(worldW * 0.12, H * 0.27, 380, 14, wood);
  for (let i = 0; i < 6; i++) far += P(`M ${r1(worldW * 0.12 + 20 + i * 60)} ${r1(H * 0.14)} q 22 -60 44 0 Z`, i % 2 ? "#c9cdd2" : "#aab0b6");
  for (let i = 0; i < 7; i++) far += rect(worldW * 0.12 + 16 + i * 52, H * 0.27 - 56, 36, 56, ["#e8b04a", "#c7362f", "#f1e6cf"][i % 3], ' rx="6"');
  let mid = rect(0, floorY, worldW, H - floorY, "#b9a184");
  for (let x = 0; x < worldW; x += 120) mid += line(x, floorY, x - 50, H, shade("#b9a184", -0.12), 3);
  // counter along the back
  mid += rect(0, cy, worldW * 0.8, 24, counter) + rect(0, cy + 24, worldW * 0.8, floorY - cy - 24, wood);
  for (let x = 40; x < worldW * 0.8; x += 200) mid += rect(x, cy + 50, 170, floorY - cy - 80, shade(wood, 0.08), ' rx="6"') + circle(x + 150, cy + 130, 6, "#d9c39a");
  // gas stove with a pressure cooker and a kadhai
  const sx = worldW * 0.3;
  mid += rect(sx, cy - 30, 260, 30, "#2b2b2b", ' rx="6"') + rect(sx + 40, cy - 110, 80, 80, "#c9cdd2", ' rx="10"') + rect(sx + 70, cy - 130, 20, 22, "#3a3a3a");
  mid += P(`M ${r1(sx + 150)} ${r1(cy - 30)} Q ${r1(sx + 200)} ${r1(cy - 90)} ${r1(sx + 250)} ${r1(cy - 30)} Z`, "#3a3a3a");
  // gas cylinder under the counter end and a fridge at the right
  mid += rect(worldW * 0.82, floorY - 520, 170, 520, "#e9edf0", ' rx="14"') + line(worldW * 0.82 + 24, floorY - 470, worldW * 0.82 + 24, floorY - 380, "#9aa3a8", 6);
  mid += line(worldW * 0.82, floorY - 330, worldW * 0.82 + 170, floorY - 330, "#c9cdd2", 3);
  if (dress.includes("diwali_lights")) mid += lights(0, worldW, H * 0.04, 30, "kt");
  const near = plantPot(worldW - 60, H + 30, 1, "#a0522d", "#3f8a3a");
  return { worldW, H, floorY, far, mid, near, tint: TIME_TINT[time], night };
}

function cityStreet(W: number, H: number, time: TimeOfDay, dress: Dressing[], pal: Record<string, string>): BuiltLocation {
  const worldW = W * 1.4,
    floorY = H * 0.86;
  const night = time === "night";
  let far = sky(worldW, H, time);
  // distant towers
  for (let i = 0; i < 9; i++) {
    const bx = worldW * (i / 9), bh = H * (0.35 + rand("tw", i) * 0.25), bw = 150 + rand("tww", i) * 80;
    far += rect(bx, floorY - 260 - bh, bw, bh + 260, shade(night ? "#2c3550" : "#9db0c4", -0.05 * (i % 3)));
    for (let y = floorY - 240 - bh; y < floorY - 300; y += 46)
      for (let x = bx + 18; x < bx + bw - 24; x += 38) far += rect(x, y, 20, 24, night ? (rand("lw", x * y) > 0.5 ? "#ffe08a" : "#3a4566") : "#d8e6f2");
  }
  // shop fronts
  const shops = ["#c7362f", "#1f8a8a", "#e8b04a", "#5a3720", "#3f6a4f"];
  let mid = "";
  for (let i = 0; i < 5; i++) {
    const x = worldW * (i * 0.2) + 10, w = worldW * 0.2 - 20;
    mid += rect(x, floorY - 420, w, 420, shade(shops[i], 0.35)) + rect(x, floorY - 420, w, 70, shops[i]);
    mid += rect(x + 30, floorY - 330, w - 60, 250, night ? "#ffe9a8" : "#cfe3ee") + rect(x + 30, floorY - 80, w - 60, 10, shade(shops[i], -0.2));
    mid += P(`M ${r1(x)} ${r1(floorY - 350)} L ${r1(x + w)} ${r1(floorY - 350)} L ${r1(x + w - 20)} ${r1(floorY - 300)} L ${r1(x + 20)} ${r1(floorY - 300)} Z`, i % 2 ? "#f2a72e" : "#f6f3ec");
  }
  // footpath and road
  mid += rect(0, floorY - 10, worldW, 40, "#bdb5a8") + rect(0, floorY + 30, worldW, H - floorY - 30, "#4a4a4f");
  for (let x = 40; x < worldW; x += 220) mid += rect(x, floorY + 100, 120, 10, "#f2f2f2");
  mid += car(worldW * 0.58, floorY + 90, pal.car ?? "#15171c", night);
  const near = rect(worldW * 0.08, floorY - 640, 16, 670, "#3a3f47") + P(`M ${r1(worldW * 0.08 + 8)} ${r1(floorY - 640)} q 80 -10 110 30`, "none", ' stroke="#3a3f47" stroke-width="12" fill="none"') +
    rect(worldW * 0.08 + 96, floorY - 616, 50, 18, night ? "#ffe08a" : "#d8d8d8", ' rx="6"') + (night ? circle(worldW * 0.08 + 121, floorY - 560, 120, "#ffe08a", ' opacity="0.15"') : "");
  if (dress.includes("diwali_lights")) mid += lights(0, worldW, floorY - 430, 30, "cs");
  return { worldW, H, floorY, far, mid, near, tint: TIME_TINT[time], night };
}

function villageStreet(W: number, H: number, time: TimeOfDay, dress: Dressing[], pal: Record<string, string>): BuiltLocation {
  const worldW = W * 1.4,
    floorY = H * 0.86;
  const night = time === "night";
  const mud = pal.wall ?? "#d9a46a";
  let far = sky(worldW, H, time);
  for (let i = 0; i < 8; i++) far += tree(worldW * (0.04 + i * 0.13) + rand("vt", i) * 40, floorY - 300, 280 + rand("vth", i) * 120, night ? "#1f3b2c" : "#5d9a4a");
  let mid = "";
  for (let i = 0; i < 4; i++) {
    const x = worldW * (0.03 + i * 0.25), w = 360;
    mid += rect(x, floorY - 330, w, 330, shade(mud, -0.06 * (i % 2)));
    mid += P(`M ${r1(x - 40)} ${r1(floorY - 320)} L ${r1(x + w / 2)} ${r1(floorY - 470)} L ${r1(x + w + 40)} ${r1(floorY - 320)} Z`, "#b88a3e");
    for (let k = 0; k < 8; k++) mid += line(x - 20 + k * 52, floorY - 330, x + w / 2, floorY - 460, "#8d6a2c", 3);
    mid += door(x + w * 0.62, floorY, 90, 190, "#6b4426") + windowGrill(x + 50, floorY - 250, 80, 80, "#6b4426", "#3a2a22", night);
  }
  // dirt lane with a hand pump
  mid += rect(0, floorY, worldW, H - floorY, pal.ground ?? "#c99a62");
  for (let i = 0; i < 30; i++) mid += circle(rand("pb", i) * worldW, floorY + 20 + rand("pby", i) * (H - floorY - 30), 4 + rand("pbr", i) * 5, "#a8794a");
  const hx = worldW * 0.48;
  mid += rect(hx - 12, floorY - 150, 24, 150, "#4a5a6a") + rect(hx - 40, floorY - 160, 80, 20, "#4a5a6a") + line(hx + 30, floorY - 150, hx + 110, floorY - 190, "#4a5a6a", 10);
  if (dress.includes("marigold")) mid += garland(worldW * 0.05, worldW * 0.3, floorY - 330, 40);
  const near = tree(worldW * 0.96, H + 40, 420, night ? "#1f3b2c" : "#4f8a3e");
  return { worldW, H, floorY, far, mid, near, tint: TIME_TINT[time], night };
}

function bedroom(W: number, H: number, time: TimeOfDay, dress: Dressing[], pal: Record<string, string>): BuiltLocation {
  const worldW = W * 1.2,
    floorY = H * 0.88;
  const night = time === "night";
  const wall = pal.wall ?? "#dfe5f0",
    wood = pal.wood ?? "#7a4a2a",
    sheet = pal.sheet ?? "#c94f6d";
  let far = rect(0, 0, worldW, H, wall) + rect(0, H * 0.06, worldW, 14, shade(wall, -0.12));
  far += windowGrill(worldW * 0.12, H * 0.16, 240, 220, wood, night ? "#1b2550" : SKY[time], night);
  if (night) far += circle(worldW * 0.12 + 180, H * 0.16 + 60, 22, "#f4efd6");
  far += rect(worldW * 0.5, H * 0.18, 150, 110, wood) + rect(worldW * 0.5 + 10, H * 0.18 + 10, 130, 90, "#f1e6cf") + circle(worldW * 0.5 + 75, H * 0.18 + 50, 24, "#8a5a3a");
  let mid = rect(0, floorY, worldW, H - floorY, pal.floor ?? "#b58d68");
  for (let x = 0; x < worldW; x += 150) mid += line(x, floorY, x - 60, H, shade("#b58d68", -0.12), 3);
  // double bed against the back wall
  const bx = worldW * 0.38;
  mid += rect(bx, floorY - 330, 520, 200, wood, ' rx="18"') + rect(bx - 20, floorY - 170, 560, 110, sheet) + rect(bx - 20, floorY - 180, 560, 24, shade(sheet, 0.2));
  mid += rect(bx + 40, floorY - 230, 150, 60, "#f6f3ec", ' rx="20"') + rect(bx + 330, floorY - 230, 150, 60, "#f6f3ec", ' rx="20"');
  mid += rect(bx - 20, floorY - 60, 24, 60, wood) + rect(bx + 516, floorY - 60, 24, 60, wood);
  // wardrobe and a bedside lamp
  mid += rect(worldW * 0.82, floorY - 560, 230, 560, wood) + line(worldW * 0.82 + 115, floorY - 540, worldW * 0.82 + 115, floorY - 20, shade(wood, -0.25), 4);
  mid += circle(worldW * 0.82 + 100, floorY - 300, 7, "#d9c39a") + circle(worldW * 0.82 + 130, floorY - 300, 7, "#d9c39a");
  const lx = bx - 90;
  mid += rect(lx - 50, floorY - 110, 100, 110, shade(wood, 0.1)) + rect(lx - 5, floorY - 190, 10, 80, "#3a2a22") + P(`M ${r1(lx - 40)} ${r1(floorY - 180)} L ${r1(lx + 40)} ${r1(floorY - 180)} L ${r1(lx + 26)} ${r1(floorY - 240)} L ${r1(lx - 26)} ${r1(floorY - 240)} Z`, night ? "#ffd780" : "#f1e6cf");
  if (night) mid += circle(lx, floorY - 210, 120, "#ffd780", ' opacity="0.18"');
  if (dress.includes("diwali_lights")) mid += lights(0, worldW, H * 0.1, 30, "bd");
  return { worldW, H, floorY, far, mid, near: "", tint: TIME_TINT[time], night };
}

function office(W: number, H: number, time: TimeOfDay, dress: Dressing[], pal: Record<string, string>): BuiltLocation {
  const worldW = W * 1.3,
    floorY = H * 0.88;
  const night = time === "night";
  const wall = pal.wall ?? "#e6e2da",
    glassTint = night ? "#1b2550" : SKY[time],
    wood = pal.wood ?? "#5a3a24";
  let far = rect(0, 0, worldW, H, wall);
  // a glass wall with the city behind it
  const gx = worldW * 0.08, gw = worldW * 0.5, gy = H * 0.08, gh = floorY - H * 0.08 - 260;
  far += rect(gx, gy, gw, gh, glassTint);
  for (let i = 0; i < 8; i++) {
    const bx = gx + (gw / 8) * i, bh = gh * (0.35 + rand("ob", i) * 0.4);
    far += rect(bx + 6, gy + gh - bh, gw / 8 - 12, bh, night ? "#2c3550" : "#a9bacb");
    for (let y = gy + gh - bh + 14; y < gy + gh - 20; y += 34) far += rect(bx + 18, y, gw / 8 - 36, 14, night ? "#ffe08a" : "#e3edf5", ' opacity="0.8"');
  }
  for (let i = 0; i <= 4; i++) far += rect(gx + (gw / 4) * i - 6, gy, 12, gh, "#8b8f96");
  far += rect(gx - 6, gy - 6, gw + 12, 12, "#8b8f96") + rect(gx - 6, gy + gh, gw + 12, 12, "#8b8f96");
  // the cabin door with a nameplate (reveals)
  const dx = worldW * 0.74;
  far += rect(dx, floorY - 470, 200, 470, wood) + rect(dx + 30, floorY - 400, 140, 40, "#c9a24a", ' rx="4"') + line(dx + 50, floorY - 380, dx + 150, floorY - 380, "#3a2a1a", 4);
  far += circle(dx + 170, floorY - 230, 9, "#c9a24a");
  // company logo panel (fictional, no text)
  far += circle(worldW * 0.66, H * 0.22, 54, pal.brand ?? "#1f5e8a") + P(`M ${r1(worldW * 0.66 - 30)} ${r1(H * 0.22 + 20)} L ${r1(worldW * 0.66)} ${r1(H * 0.22 - 30)} L ${r1(worldW * 0.66 + 30)} ${r1(H * 0.22 + 20)} Z`, "#f6f3ec");
  let mid = rect(0, floorY, worldW, H - floorY, pal.floor ?? "#9aa0a6");
  for (let x = 0; x < worldW; x += 180) mid += line(x, floorY, x - 70, H, shade("#9aa0a6", -0.1), 3);
  // executive desk with a monitor, a chair behind it
  const ex = worldW * 0.3;
  mid += rect(ex + 160, floorY - 330, 120, 140, "#1f1f24", ' rx="16"') + rect(ex + 150, floorY - 200, 140, 30, "#1f1f24", ' rx="10"');
  mid += rect(ex, floorY - 190, 460, 26, wood) + rect(ex + 20, floorY - 164, 420, 164, shade(wood, 0.08));
  mid += rect(ex + 60, floorY - 290, 150, 96, "#2b2f36", ' rx="6"') + rect(ex + 68, floorY - 282, 134, 78, night ? "#4a6a9a" : "#9cc9e2") + rect(ex + 125, floorY - 194, 20, 6, "#2b2f36");
  mid += rect(ex + 300, floorY - 214, 70, 24, "#f6f3ec") + rect(ex + 380, floorY - 220, 40, 30, "#c9a24a");
  mid += plantPot(worldW * 0.95, floorY, 1, "#f6f3ec", "#3f8a3a");
  if (dress.includes("diwali_lights")) mid += lights(0, worldW, H * 0.04, 30, "of");
  return { worldW, H, floorY, far, mid, near: "", tint: TIME_TINT[time], night };
}

const TEMPLATES: Record<string, typeof villageCourtyard> = {
  village_courtyard: villageCourtyard,
  living_room: livingRoom,
  mansion_hall: mansionHall,
  kitchen,
  village_street: villageStreet,
  city_street: cityStreet,
  bedroom,
  office,
};

export const LOCATION_TEMPLATES = Object.keys(TEMPLATES);

export function buildLocation(spec: LocationSpec, W: number, H: number, time: TimeOfDay, dressing: Dressing[] = []): BuiltLocation {
  if (spec.image) return painted(spec, W, H, time);
  const fn = TEMPLATES[spec.template];
  if (!fn) throw new Error(`unknown location template ${spec.template}`);
  return fn(W, H, time, dressing, spec.palette ?? {});
}
