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

const TEMPLATES: Record<string, typeof villageCourtyard> = {
  village_courtyard: villageCourtyard,
  living_room: livingRoom,
  mansion_hall: mansionHall,
};

export const LOCATION_TEMPLATES = Object.keys(TEMPLATES);

export function buildLocation(spec: LocationSpec, W: number, H: number, time: TimeOfDay, dressing: Dressing[] = []): BuiltLocation {
  const fn = TEMPLATES[spec.template];
  if (!fn) throw new Error(`unknown location template ${spec.template}`);
  return fn(W, H, time, dressing, spec.palette ?? {});
}
