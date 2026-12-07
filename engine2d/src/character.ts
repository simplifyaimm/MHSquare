// Parametric character builder: traits → a rigged flat-storybook SVG puppet.
//
// Coordinates: the character is drawn facing RIGHT (the player mirrors it to face left), feet at (0,0), up is -y.
// Joints (each a <g> whose transform the player sets every frame):
//   {id}-root   breathing / bob, whole body
//   {id}-hips   at the hip line; moves down when sitting
//   {id}-legB / {id}-legF  thigh (pivot at the hip), with {id}-kneeB/F (pivot at the knee)
//   {id}-lower  skirt / saree / lungi (hip space), squashed when sitting
//   {id}-torso  pivot at the hip: lean
//   {id}-armB / {id}-armF  upper arm (pivot at the shoulder), with {id}-elbowB/F (pivot at the elbow)
//   {id}-head   pivot at the neck: tilt
// Face variants are sibling <g>s shown one at a time: {id}-eyes-{open,half,closed,happy,wide},
// {id}-brows-{neutral,raised,angry,sad,worried}, {id}-mouth-{closed,small,open,wide,o,smile,frown,smirk,laugh,cry},
// plus {id}-tears and {id}-blush.

import type { CharacterTraits, Outfit } from "./types.ts";
import {
  BINDI,
  BLUSH,
  EYE_WHITE,
  INK,
  IRIS,
  LIPS,
  MOUTH_IN,
  TEAR,
  TEETH,
  TONGUE,
  shade,
} from "./palette.ts";

export interface Metrics {
  H: number;
  hipY: number; // feet → hip (negative)
  torsoH: number; // hip → shoulder
  neck: number;
  headW: number;
  headH: number;
  shoulderW: number;
  waistW: number;
  hipW: number;
  thigh: number;
  shin: number;
  upperArm: number;
  foreArm: number;
  armW: number;
  legW: number;
  handR: number;
  stoop: number; // resting forward lean (degrees), elders
  shoulderX: number; // shoulder pivot x (half width minus the arm's own radius)
  shoulderY: number; // in torso space
}

export const EYES = ["open", "half", "closed", "happy", "wide"] as const;
export const BROWS = ["neutral", "raised", "angry", "sad", "worried"] as const;
export const MOUTHS = ["closed", "small", "open", "wide", "o", "smile", "frown", "smirk", "laugh", "cry"] as const;
export type EyeShape = (typeof EYES)[number];
export type BrowShape = (typeof BROWS)[number];
export type MouthShape = (typeof MOUTHS)[number];

export function metrics(t: CharacterTraits): Metrics {
  const f = t.gender === "female";
  let m: Omit<Metrics, "shoulderX" | "shoulderY" | "H">;
  if (t.age === "child") {
    m = { hipY: -178, torsoH: 114, neck: 9, headW: 90, headH: 104, shoulderW: 98, waistW: 84, hipW: 86,
          thigh: 90, shin: 84, upperArm: 80, foreArm: 72, armW: 20, legW: 23, handR: 10, stoop: 0 }; // prettier-ignore
  } else if (f) {
    m = { hipY: -306, torsoH: 166, neck: 16, headW: 80, headH: 96, shoulderW: 122, waistW: 92, hipW: 124,
          thigh: 154, shin: 145, upperArm: 124, foreArm: 110, armW: 24, legW: 29, handR: 12, stoop: 0 }; // prettier-ignore
  } else {
    m = { hipY: -322, torsoH: 180, neck: 17, headW: 84, headH: 100, shoulderW: 150, waistW: 116, hipW: 116,
          thigh: 162, shin: 152, upperArm: 134, foreArm: 120, armW: 29, legW: 34, handR: 14, stoop: 0 }; // prettier-ignore
  }
  if (t.age === "teen") {
    const k = 0.88;
    m = { ...m, hipY: m.hipY * k, torsoH: m.torsoH * k, thigh: m.thigh * k, shin: m.shin * k,
          upperArm: m.upperArm * k, foreArm: m.foreArm * k, shoulderW: m.shoulderW * 0.9, waistW: m.waistW * 0.9,
          hipW: m.hipW * 0.9, headW: m.headW * 0.97, headH: m.headH * 0.97, armW: m.armW * 0.9, legW: m.legW * 0.9 }; // prettier-ignore
  }
  if (t.age === "elder") {
    m = { ...m, hipY: m.hipY * 0.96, torsoH: m.torsoH * 0.97, stoop: 5, waistW: m.waistW * 1.08 };
  }
  if (t.build === "heavy") {
    m = { ...m, shoulderW: m.shoulderW * 1.1, waistW: m.waistW * 1.42, hipW: m.hipW * 1.22, armW: m.armW * 1.22,
          legW: m.legW * 1.15, headW: m.headW * 1.05 }; // prettier-ignore
  } else if (t.build === "slim") {
    m = { ...m, shoulderW: m.shoulderW * 0.95, waistW: m.waistW * 0.88, hipW: m.hipW * 0.92, armW: m.armW * 0.9 };
  }
  const H = -m.hipY + m.torsoH + m.neck + m.headH;
  return { ...m, H, shoulderX: m.shoulderW / 2 - m.armW * 0.55, shoulderY: -m.torsoH + m.armW * 0.5 };
}

const r1 = (v: number) => Math.round(v * 10) / 10;
const P = (d: string, fill: string, extra = "") => `<path d="${d}" fill="${fill}"${extra}/>`;
const line = (x1: number, y1: number, x2: number, y2: number, color: string, w: number, extra = "") =>
  `<line x1="${r1(x1)}" y1="${r1(y1)}" x2="${r1(x2)}" y2="${r1(y2)}" stroke="${color}" stroke-width="${r1(w)}" stroke-linecap="round"${extra}/>`;
const circle = (x: number, y: number, r: number, fill: string, extra = "") =>
  `<circle cx="${r1(x)}" cy="${r1(y)}" r="${r1(r)}" fill="${fill}"${extra}/>`;
const ellipse = (x: number, y: number, rx: number, ry: number, fill: string, extra = "") =>
  `<ellipse cx="${r1(x)}" cy="${r1(y)}" rx="${r1(rx)}" ry="${r1(ry)}" fill="${fill}"${extra}/>`;
const g = (id: string, body: string, transform = "", extra = "") =>
  `<g id="${id}"${transform ? ` transform="${transform}"` : ""}${extra}>${body}</g>`;
const hidden = ' style="display:none"';
const INK_F = ' filter="url(#e2d-ink)"'; // the ink outline (defined once per scene by the player)
/** The far-side shadow along a limb drawn as a thick vertical line of width w and length L. */
const limbShade = (L: number, w: number) => line(-w * 0.24, 0, -w * 0.24, L, "#000", w * 0.4, ' opacity="0.13"');

type SleeveLen = "none" | "short" | "half" | "three_quarter" | "full";

interface Dress {
  top: string; // torso colour
  sleeve: SleeveLen;
  sleeveColour: string;
  legs: "trousers" | "pyjama" | "salwar" | "churidar" | "shorts" | "bare" | "hidden";
  legColour: string;
  skirt?: { kind: "saree" | "lehenga" | "lungi" | "school_skirt"; colour: string; border?: string; hemTo: number };
  longTop?: number; // kurta / sherwani / suit length below the hip (fraction of the thigh)
  feet: string;
}

function dress(t: CharacterTraits, m: Metrics): Dress {
  const c = t.outfit.color,
    c2 = t.outfit.color2,
    b = t.outfit.border;
  const f = t.gender === "female";
  const shoe = t.age === "elder" || t.outfit.type === "lungi" ? "#6b4a32" : "#3a2a22";
  const map: Record<Outfit, Dress> = {
    saree: { top: c2, sleeve: "short", sleeveColour: c2, legs: "hidden", legColour: c, feet: "#7a4a2e",
             skirt: { kind: "saree", colour: c, border: b ?? shade(c, -0.35), hemTo: 1 } }, // prettier-ignore
    lehenga: { top: c2, sleeve: "short", sleeveColour: c2, legs: "hidden", legColour: c, feet: "#7a4a2e",
               skirt: { kind: "lehenga", colour: c, border: b ?? "#e0b44a", hemTo: 1 } }, // prettier-ignore
    salwar_kurta: { top: c, sleeve: "three_quarter", sleeveColour: c, legs: "salwar", legColour: c2, feet: "#7a4a2e", longTop: 0.85 },
    kurta_pyjama: { top: c, sleeve: "full", sleeveColour: c, legs: "pyjama", legColour: c2, feet: shoe, longTop: 0.8 },
    shirt_trousers: { top: c, sleeve: f ? "half" : "full", sleeveColour: c, legs: "trousers", legColour: c2, feet: shoe },
    school_uniform: f
      ? { top: c, sleeve: "half", sleeveColour: c, legs: "bare", legColour: c2, feet: "#1d1d22",
          skirt: { kind: "school_skirt", colour: c2, hemTo: 0.45 } } // prettier-ignore
      : { top: c, sleeve: "half", sleeveColour: c, legs: "shorts", legColour: c2, feet: "#1d1d22" },
    suit: { top: c, sleeve: "full", sleeveColour: c, legs: "trousers", legColour: c, feet: "#1d1d22", longTop: 0.18 },
    lungi: { top: c2, sleeve: "half", sleeveColour: c2, legs: "hidden", legColour: c, feet: shoe,
             skirt: { kind: "lungi", colour: c, border: b, hemTo: 0.97 } }, // prettier-ignore
    sherwani: { top: c, sleeve: "full", sleeveColour: c, legs: "churidar", legColour: c2, feet: "#8a5a2a", longTop: 0.95 },
    office_wear: { top: c, sleeve: "full", sleeveColour: c, legs: "trousers", legColour: c2, feet: "#1d1d22" },
    apron: { top: c2, sleeve: "half", sleeveColour: c2, legs: "trousers", legColour: "#4a4f5a", feet: shoe },
  };
  const d = map[t.outfit.type];
  void m;
  return d;
}

// ---------------------------------------------------------------------------------------------- body parts

/** A tapered limb segment hanging down from (0,0): width w0 at the joint, w1 at the far end, rounded ends. */
function limb(L: number, w0: number, w1: number, fill: string): string {
  const a = w0 / 2,
    b = w1 / 2;
  return P(`M ${r1(-a)} 0 A ${r1(a)} ${r1(a)} 0 0 1 ${r1(a)} 0 L ${r1(b)} ${r1(L)} A ${r1(b)} ${r1(b)} 0 0 1 ${r1(-b)} ${r1(L)} Z`, fill);
}

/** A hand at the end of the forearm: palm, four-finger block and a thumb on the front side. */
function handShape(y: number, r: number, sk: string, back: boolean): string {
  const palm = P(`M ${r1(-r * 0.8)} ${r1(y - r * 0.4)} Q ${r1(-r * 0.95)} ${r1(y + r * 1.15)} ${r1(-r * 0.2)} ${r1(y + r * 1.45)} Q ${r1(r * 0.5)} ${r1(y + r * 1.55)} ${r1(r * 0.75)} ${r1(y + r * 1.05)} L ${r1(r * 0.8)} ${r1(y - r * 0.4)} Z`, sk);
  const knuckle = line(-r * 0.5, y + r * 1.05, r * 0.45, y + r * 1.1, shade(sk, -0.18), r * 0.14);
  const thumb = back ? "" : P(`M ${r1(r * 0.6)} ${r1(y - r * 0.1)} Q ${r1(r * 1.35)} ${r1(y + r * 0.2)} ${r1(r * 1.15)} ${r1(y + r * 0.85)} Q ${r1(r * 0.85)} ${r1(y + r * 0.7)} ${r1(r * 0.55)} ${r1(y + r * 0.45)} Z`, sk);
  return palm + knuckle + thumb;
}

function arm(id: string, side: "B" | "F", t: CharacterTraits, m: Metrics, d: Dress, skin: string): string {
  const back = side === "B";
  const sk = back ? shade(skin, -0.12) : skin;
  const cloth = back ? shade(d.sleeveColour, -0.14) : d.sleeveColour;
  const cover: Record<SleeveLen, [number, number]> = {
    none: [0, 0],
    short: [0.45, 0],
    half: [0.85, 0],
    three_quarter: [1, 0.55],
    full: [1, 0.92],
  };
  const [cu, cf] = cover[d.sleeve];
  const w = m.armW;
  // upper arm: shoulder → elbow, forearm: elbow → wrist, tapering like a real arm
  let upper = limb(m.upperArm, w, w * 0.84, sk);
  if (cu > 0) upper += limb(m.upperArm * cu, w + 6, (w + 6) * (1 - 0.14 * cu), cloth);
  let fore = limb(m.foreArm, w * 0.84, w * 0.62, sk);
  if (cf > 0) fore += limb(m.foreArm * cf, w * 0.84 + 6, (w * 0.84 + 6) * (1 - 0.2 * cf), cloth);
  upper += limbShade(m.upperArm, w + (cu > 0 ? 6 : 0));
  fore += limbShade(m.foreArm, w * 0.84 + (cf > 0 ? 6 : 0));
  if (t.accessories.includes("watch") && !back) fore += line(-w * 0.36, m.foreArm * 0.9, w * 0.36, m.foreArm * 0.9, "#c9a24a", w * 0.22);
  const hand = handShape(m.foreArm, m.handR, sk, back);
  // the walking stick hangs from the grip point; the player keeps it upright and hides it when the hand is raised
  const stick =
    back && t.accessories.includes("walking_stick")
      ? g(`${id}-stick`, line(0, 0, 0, -m.hipY + m.torsoH - m.armW * 0.5 - m.upperArm - m.foreArm - m.handR * 0.4, "#6b4426", 9) + line(-m.handR * 0.9, 0, m.handR * 0.4, 0, "#6b4426", 9),
          `translate(0,${r1(m.foreArm + m.handR * 0.4)})`)
      : "";
  const elbow = g(`${id}-elbow${side}`, fore + hand + stick, `translate(0,${r1(m.upperArm)})`);
  return g(`${id}-arm${side}`, upper + elbow, `translate(${r1(back ? -m.shoulderX : m.shoulderX)},${r1(m.shoulderY)})`, INK_F);
}

function leg(id: string, side: "B" | "F", m: Metrics, d: Dress, skin: string): string {
  const back = side === "B";
  const x = (back ? -1 : 1) * m.hipW * 0.24;
  const legC = back ? shade(d.legColour, -0.15) : d.legColour;
  const sk = back ? shade(skin, -0.12) : skin;
  const w = m.legW;
  let thigh = "",
    shin = "";
  switch (d.legs) {
    case "trousers":
    case "pyjama":
      thigh = limb(m.thigh, w * 1.08, w * 0.94, legC);
      shin = limb(m.shin, w * 0.94, w * 0.86, legC);
      break;
    case "salwar":
      thigh = limb(m.thigh, w * 1.45, w * 1.4, legC);
      shin = limb(m.shin * 0.8, w * 1.4, w * 1.1, legC) + limb(m.shin, w * 0.7, w * 0.62, legC);
      break;
    case "churidar":
      thigh = limb(m.thigh, w, w * 0.82, legC);
      shin = limb(m.shin, w * 0.82, w * 0.62, legC);
      for (let k = 0; k < 4; k++) shin += line(-w * 0.32, m.shin * (0.62 + k * 0.09), w * 0.32, m.shin * (0.66 + k * 0.09), shade(legC, -0.18), 2);
      break;
    case "shorts":
      thigh = limb(m.thigh, w * 0.9, w * 0.75, sk) + limb(m.thigh * 0.6, w * 1.2, w * 1.12, legC);
      shin = limb(m.shin, w * 0.75, w * 0.55, sk) + line(0, m.shin * 0.72, 0, m.shin * 0.95, "#f2f2f2", w * 0.62);
      break;
    case "bare":
      thigh = limb(m.thigh, w * 0.88, w * 0.72, sk);
      shin = limb(m.shin, w * 0.72, w * 0.52, sk) + line(0, m.shin * 0.72, 0, m.shin * 0.95, "#f2f2f2", w * 0.62);
      break;
    case "hidden":
      thigh = limb(m.thigh, w * 0.8, w * 0.7, sk);
      shin = limb(m.shin, w * 0.7, w * 0.5, sk);
      break;
  }
  const fw = w * 0.62;
  const foot = P(`M ${r1(-fw * 0.6)} ${r1(m.shin - 4)} Q ${r1(-fw * 0.75)} ${r1(m.shin + fw * 0.55)} ${r1(fw * 0.1)} ${r1(m.shin + fw * 0.55)} L ${r1(fw * 1.75)} ${r1(m.shin + fw * 0.55)} Q ${r1(fw * 2.05)} ${r1(m.shin + fw * 0.1)} ${r1(fw * 0.8)} ${r1(m.shin - 6)} Z`,
    back ? shade(d.feet, -0.15) : d.feet); // prettier-ignore
  if (d.legs !== "hidden") {
    thigh += limbShade(m.thigh, w);
    shin += limbShade(m.shin, w * 0.9);
  }
  const knee = g(`${id}-knee${side}`, shin + foot, `translate(0,${r1(m.thigh)})`);
  return g(`${id}-leg${side}`, thigh + knee, `translate(${r1(x)},0)`, back ? "" : INK_F);
}

function torsoPath(m: Metrics, below = 0): string {
  const T = m.torsoH,
    sw = m.shoulderW / 2,
    ww = m.waistW / 2,
    hw = m.hipW / 2;
  const by = below; // a long top continues below the hip and flares a little
  const bx = hw + below * 0.18;
  return `M ${r1(-bx)} ${r1(by)} C ${r1(-hw)} ${r1(-T * 0.2)} ${r1(-ww)} ${r1(-T * 0.32)} ${r1(-ww)} ${r1(-T * 0.5)} C ${r1(-ww)} ${r1(-T * 0.72)} ${r1(-sw)} ${r1(-T * 0.76)} ${r1(-sw)} ${r1(-T * 0.9)} Q ${r1(-sw)} ${r1(-T)} ${r1(-sw + 26)} ${r1(-T)} L ${r1(sw - 26)} ${r1(-T)} Q ${r1(sw)} ${r1(-T)} ${r1(sw)} ${r1(-T * 0.9)} C ${r1(sw)} ${r1(-T * 0.76)} ${r1(ww)} ${r1(-T * 0.72)} ${r1(ww)} ${r1(-T * 0.5)} C ${r1(ww)} ${r1(-T * 0.32)} ${r1(hw)} ${r1(-T * 0.2)} ${r1(bx)} ${r1(by)} Z`;
}

function torso(t: CharacterTraits, m: Metrics, d: Dress, skin: string): string {
  const T = m.torsoH;
  const below = (d.longTop ?? 0) * m.thigh;
  const top = d.top;
  const neckW = m.headW * 0.3;
  let s = "";
  // neck (behind the collar)
  s += P(`M ${r1(-neckW / 2)} ${r1(-T - m.neck - 6)} L ${r1(neckW / 2)} ${r1(-T - m.neck - 6)} L ${r1(neckW / 2 + 2)} ${r1(-T + 10)} L ${r1(-neckW / 2 - 2)} ${r1(-T + 10)} Z`, shade(skin, -0.1));
  s += P(torsoPath(m, below), top);
  s += P(torsoPath(m, below), "url(#VOLID)");
  s += ellipse(0, -T - 2, neckW * 0.75, m.neck * 0.5 + 6, "#000", ' opacity="0.12"'); // the chin's shadow
  // one shadow tone down the far side
  s += P(`M ${r1(-m.shoulderW / 2 + 8)} ${r1(-T * 0.86)} C ${r1(-m.waistW / 2 + 6)} ${r1(-T * 0.6)} ${r1(-m.waistW / 2 + 6)} ${r1(-T * 0.3)} ${r1(-m.hipW / 2 + 4)} ${r1(below)} L ${r1(-m.hipW / 2 + 16)} ${r1(below)} C ${r1(-m.waistW / 2 + 18)} ${r1(-T * 0.3)} ${r1(-m.waistW / 2 + 18)} ${r1(-T * 0.6)} ${r1(-m.shoulderW / 2 + 20)} ${r1(-T * 0.86)} Z`, shade(top, -0.12));
  const ty = t.outfit.type;
  const accent = t.outfit.border ?? shade(top, -0.3);
  // necklines and garment details
  if (ty === "saree" || ty === "lehenga") {
    s += P(`M ${r1(-neckW * 0.9)} ${r1(-T)} Q 0 ${r1(-T + 26)} ${r1(neckW * 0.9)} ${r1(-T)} Z`, skin);
    // bare midriff band above the skirt
    s += P(`M ${r1(-m.waistW / 2 + 3)} ${r1(-T * 0.42)} L ${r1(m.waistW / 2 - 3)} ${r1(-T * 0.42)} L ${r1(m.waistW / 2 - 1)} ${r1(-T * 0.3)} L ${r1(-m.waistW / 2 + 1)} ${r1(-T * 0.3)} Z`, skin);
  } else if (ty === "shirt_trousers" || ty === "office_wear" || ty === "school_uniform" || ty === "apron") {
    s += P(`M ${r1(-neckW * 0.55)} ${r1(-T)} L 0 ${r1(-T + 18)} L ${r1(neckW * 0.55)} ${r1(-T)} Z`, skin);
    s += P(`M ${r1(-neckW * 0.75)} ${r1(-T - 2)} L ${r1(-2)} ${r1(-T + 18)} L ${r1(-neckW * 0.2)} ${r1(-T + 22)} L ${r1(-neckW * 0.95)} ${r1(-T + 8)} Z`, shade(top, 0.25));
    s += P(`M ${r1(neckW * 0.75)} ${r1(-T - 2)} L ${r1(2)} ${r1(-T + 18)} L ${r1(neckW * 0.2)} ${r1(-T + 22)} L ${r1(neckW * 0.95)} ${r1(-T + 8)} Z`, shade(top, 0.25));
    for (let k = 1; k <= 3; k++) s += circle(0, -T + 20 + k * T * 0.2, 2.6, shade(top, -0.3));
    if ((ty === "office_wear" && t.gender === "male") || (ty === "school_uniform" && t.gender === "male"))
      s += P(`M -7 ${r1(-T + 18)} L 7 ${r1(-T + 18)} L 9 ${r1(-T * 0.35)} L 0 ${r1(-T * 0.27)} L -9 ${r1(-T * 0.35)} Z`, ty === "school_uniform" ? t.outfit.color2 : "#8c1c2b");
    if (ty !== "school_uniform") s += line(-m.waistW / 2 + 2, -4, m.waistW / 2 - 2, -4, "#3b2b22", 7); // belt
    if (ty === "apron") {
      s += P(`M ${r1(-m.waistW * 0.42)} ${r1(-T * 0.55)} L ${r1(m.waistW * 0.42)} ${r1(-T * 0.55)} L ${r1(m.hipW * 0.5)} ${r1(m.thigh * 0.75)} L ${r1(-m.hipW * 0.5)} ${r1(m.thigh * 0.75)} Z`, t.outfit.color);
      s += line(-m.waistW * 0.32, -T * 0.55, -neckW * 0.5, -T - 2, t.outfit.color, 5) + line(m.waistW * 0.32, -T * 0.55, neckW * 0.5, -T - 2, t.outfit.color, 5);
    }
  } else if (ty === "suit") {
    s += P(`M ${r1(-neckW * 0.6)} ${r1(-T)} L 0 ${r1(-T * 0.45)} L ${r1(neckW * 0.6)} ${r1(-T)} Z`, "#f4f1ea");
    s += P(`M -7 ${r1(-T + 14)} L 7 ${r1(-T + 14)} L 8 ${r1(-T * 0.5)} L 0 ${r1(-T * 0.42)} L -8 ${r1(-T * 0.5)} Z`, t.outfit.color2);
    s += P(`M ${r1(-neckW * 0.62)} ${r1(-T)} L ${r1(-neckW * 0.15)} ${r1(-T * 0.45)} L ${r1(-neckW * 1.35)} ${r1(-T * 0.7)} Z`, shade(top, -0.22));
    s += P(`M ${r1(neckW * 0.62)} ${r1(-T)} L ${r1(neckW * 0.15)} ${r1(-T * 0.45)} L ${r1(neckW * 1.35)} ${r1(-T * 0.7)} Z`, shade(top, -0.22));
    s += circle(0, -T * 0.3, 3, "#111") + circle(0, -T * 0.12, 3, "#111");
  } else {
    // kurta / sherwani / salwar-kurta / lungi top: placket and a round neck
    s += P(`M ${r1(-neckW * 0.6)} ${r1(-T)} Q 0 ${r1(-T + 16)} ${r1(neckW * 0.6)} ${r1(-T)} Z`, skin);
    if (ty === "kurta_pyjama" || ty === "sherwani") {
      s += line(0, -T + 8, 0, -T * 0.55, accent, 5);
      for (let k = 0; k < (ty === "sherwani" ? 6 : 3); k++) s += circle(0, -T + 16 + k * (ty === "sherwani" ? T * 0.17 : 16), 2.8, ty === "sherwani" ? "#e0b44a" : shade(top, -0.35));
      if (ty === "sherwani") s += line(-m.hipW / 2 - 4, below - 6, m.hipW / 2 + 4, below - 6, accent, 7);
    }
    if (ty === "salwar_kurta") {
      s += P(`M ${r1(-neckW * 0.6)} ${r1(-T)} L 0 ${r1(-T + 24)} L ${r1(neckW * 0.6)} ${r1(-T)} Z`, skin);
      s += line(-m.hipW / 2 - 2, below - 5, m.hipW / 2 + 2, below - 5, accent, 6);
    }
  }
  if (t.outfit.pattern === "dots")
    for (let i = 0; i < 9; i++) s += circle(((i % 3) - 1) * m.waistW * 0.28, -T * 0.78 + Math.floor(i / 3) * T * 0.26, 2.6, shade(top, 0.35));
  if (t.outfit.pattern === "stripes")
    for (let i = -2; i <= 2; i++) s += line(i * m.waistW * 0.18, -T * 0.92, i * m.waistW * 0.18, -T * 0.1 + below * 0.8, shade(top, -0.16), 3);
  return s;
}

/** Drapes in front of the torso: saree pallu, dupatta, shawl, bag strap. */
function drapes(t: CharacterTraits, m: Metrics, d: Dress): string {
  const T = m.torsoH;
  let s = "";
  if (t.outfit.type === "saree" && d.skirt) {
    const c = d.skirt.colour,
      b = d.skirt.border ?? shade(c, -0.35);
    // pallu: from the left (far) shoulder diagonally across the chest to the near hip
    s += P(`M ${r1(-m.shoulderW / 2 + 2)} ${r1(-T - 2)} L ${r1(-m.shoulderW / 2 + 40)} ${r1(-T - 4)} L ${r1(m.waistW / 2 + 6)} ${r1(-T * 0.36)} L ${r1(m.waistW / 2 - 18)} ${r1(-T * 0.22)} L ${r1(-m.shoulderW / 2 - 4)} ${r1(-T * 0.7)} Z`, c);
    s += line(-m.shoulderW / 2 + 40, -T - 4, m.waistW / 2 + 6, -T * 0.36, b, 8);
    s += P(`M ${r1(-m.shoulderW / 2 - 6)} ${r1(-T * 0.95)} L ${r1(-m.shoulderW / 2 + 10)} ${r1(-T * 0.98)} L ${r1(-m.shoulderW / 2 + 4)} ${r1(-T * 0.05)} L ${r1(-m.shoulderW / 2 - 16)} ${r1(-T * 0.1)} Z`, shade(c, -0.12));
  }
  if (t.accessories.includes("dupatta") || t.outfit.type === "salwar_kurta" || t.outfit.type === "lehenga") {
    const c = t.outfit.type === "lehenga" ? shade(t.outfit.color, 0.25) : t.outfit.color2 === "#f6f3ec" ? "#e8833a" : t.outfit.color2;
    s += P(`M ${r1(-m.shoulderW / 2 - 2)} ${r1(-T + 4)} Q 0 ${r1(-T + 46)} ${r1(m.shoulderW / 2 + 2)} ${r1(-T + 4)} L ${r1(m.shoulderW / 2 + 2)} ${r1(-T + 20)} Q 0 ${r1(-T + 64)} ${r1(-m.shoulderW / 2 - 2)} ${r1(-T + 20)} Z`, c, ' opacity="0.95"');
    s += P(`M ${r1(m.shoulderW / 2 - 6)} ${r1(-T + 8)} L ${r1(m.shoulderW / 2 + 12)} ${r1(-T + 10)} L ${r1(m.shoulderW / 2 + 16)} ${r1(m.thigh * 0.4)} L ${r1(m.shoulderW / 2 - 4)} ${r1(m.thigh * 0.38)} Z`, shade(c, -0.08));
  }
  if (t.accessories.includes("shawl")) {
    // a woollen shawl over both shoulders: two soft panels hanging down the front, a band behind the neck
    const c = "#9a6a3c",
      edge = "#6e4a24";
    const sw = m.shoulderW / 2,
      nk = m.headW * 0.2;
    for (const k of [-1, 1]) {
      s += P(`M ${r1(k * (nk + 2))} ${r1(-T - 4)} Q ${r1(k * (sw + 14))} ${r1(-T - 6)} ${r1(k * (sw + 10))} ${r1(-T * 0.7)} L ${r1(k * (sw + 4))} ${r1(-T * 0.18)} Q ${r1(k * (sw - 16))} ${r1(-T * 0.12)} ${r1(k * (sw - 34))} ${r1(-T * 0.2)} Q ${r1(k * (nk + 14))} ${r1(-T * 0.55)} ${r1(k * (nk + 2))} ${r1(-T - 4)} Z`, k < 0 ? shade(c, -0.1) : c);
      for (let f = 0; f < 5; f++) s += line(k * (sw - 30 + f * 8), -T * 0.18 + (f % 2) * 2, k * (sw - 30 + f * 8), -T * 0.08, edge, 2.5);
      s += P(`M ${r1(k * (sw + 4))} ${r1(-T * 0.18)} Q ${r1(k * (sw - 16))} ${r1(-T * 0.12)} ${r1(k * (sw - 34))} ${r1(-T * 0.2)}`, "none", ` stroke="${edge}" stroke-width="5"`);
    }
  }
  if (t.accessories.includes("bag")) {
    s += line(-m.shoulderW / 2 + 6, -T + 2, m.waistW / 2 + 4, -T * 0.1, "#5a3a22", 6);
    s += P(`M ${r1(m.waistW / 2 - 8)} ${r1(-T * 0.18)} h 44 v 40 q 0 6 -6 6 h -32 q -6 0 -6 -6 Z`, "#7a4f2d");
  }
  return s;
}

/** Skirts hang from the waist in hip space: saree pleats, lehenga flare, lungi wrap, school skirt. */
function lowerGarment(m: Metrics, d: Dress): string {
  if (!d.skirt) return "";
  const T = m.torsoH;
  const top = -T * 0.32;
  const hem = (-m.hipY - 8) * d.skirt.hemTo;
  const c = d.skirt.colour;
  const ww = m.waistW / 2 + 4;
  const flare = d.skirt.kind === "lehenga" ? m.hipW * 0.85 : d.skirt.kind === "lungi" ? m.hipW * 0.56 : d.skirt.kind === "school_skirt" ? m.hipW * 0.68 : m.hipW * 0.66;
  let s = P(`M ${r1(-ww)} ${r1(top)} C ${r1(-m.hipW / 2 - 6)} ${r1(top + 40)} ${r1(-flare)} ${r1(hem * 0.6)} ${r1(-flare)} ${r1(hem)} L ${r1(flare)} ${r1(hem)} C ${r1(flare)} ${r1(hem * 0.6)} ${r1(m.hipW / 2 + 6)} ${r1(top + 40)} ${r1(ww)} ${r1(top)} Z`, c);
  s += P(`M ${r1(-ww + 4)} ${r1(top + 6)} C ${r1(-m.hipW / 2)} ${r1(top + 40)} ${r1(-flare + 6)} ${r1(hem * 0.6)} ${r1(-flare + 2)} ${r1(hem)} L ${r1(-flare + 26)} ${r1(hem)} C ${r1(-flare + 26)} ${r1(hem * 0.6)} ${r1(-m.hipW / 2 + 18)} ${r1(top + 40)} ${r1(-ww + 18)} ${r1(top + 6)} Z`, shade(c, -0.12));
  if (d.skirt.kind === "saree") {
    // the pleat fan in front: alternating light and shade panels from the tuck to the hem
    const tuck = m.waistW * 0.12;
    for (let k = 0; k < 6; k++) {
      const x0 = tuck - 6 + k * 4,
        x1 = flare * 0.05 + k * (flare * 0.16);
      const x2 = x1 + flare * 0.08;
      s += P(`M ${r1(x0)} ${r1(top + 26)} L ${r1(x1)} ${r1(hem)} L ${r1(x2)} ${r1(hem)} L ${r1(x0 + 3)} ${r1(top + 26)} Z`, shade(c, k % 2 ? -0.16 : 0.06));
    }
    s += P(`M ${r1(-ww)} ${r1(top + 4)} Q 0 ${r1(top + 18)} ${r1(ww)} ${r1(top + 4)}`, "none", ` stroke="${shade(c, -0.25)}" stroke-width="3"`); // the tuck
  }
  if (d.skirt.kind === "school_skirt") for (let k = -2; k <= 2; k++) s += line(k * 14, top + 10, k * 20, hem - 2, shade(c, -0.2), 2.5);
  if (d.skirt.kind === "lungi") s += line(-ww * 0.2, top + 8, flare * 0.3, hem, shade(c, -0.2), 3);
  s += P(`M ${r1(-ww)} ${r1(top)} C ${r1(-m.hipW / 2 - 6)} ${r1(top + 40)} ${r1(-flare)} ${r1(hem * 0.6)} ${r1(-flare)} ${r1(hem)} L ${r1(flare)} ${r1(hem)} C ${r1(flare)} ${r1(hem * 0.6)} ${r1(m.hipW / 2 + 6)} ${r1(top + 40)} ${r1(ww)} ${r1(top)} Z`, "url(#VOLID)");
  if (d.skirt.border) s += P(`M ${r1(-flare)} ${r1(hem - 14)} L ${r1(flare)} ${r1(hem - 14)} L ${r1(flare)} ${r1(hem)} L ${r1(-flare)} ${r1(hem)} Z`, d.skirt.border);
  return s;
}

// ---------------------------------------------------------------------------------------------- head

function hair(t: CharacterTraits, m: Metrics, layer: "back" | "front"): string {
  const hw = m.headW / 2,
    hh = m.headH;
  const c = t.hair.color;
  const dark = shade(c, -0.18);
  const st = t.hair.style;
  const cap = (fringe: number, part = 0.15) =>
    P(`M ${r1(-hw * 1.06)} ${r1(-hh * 0.46)} C ${r1(-hw * 1.16)} ${r1(-hh * 1.3)} ${r1(hw * 1.16)} ${r1(-hh * 1.3)} ${r1(hw * 1.06)} ${r1(-hh * 0.46)} C ${r1(hw * 0.95)} ${r1(-hh * (0.62 + fringe))} ${r1(hw * 0.5)} ${r1(-hh * (0.72 + fringe))} ${r1(hw * part)} ${r1(-hh * (0.8 + fringe * 0.5))} C ${r1(-hw * 0.3)} ${r1(-hh * (0.72 + fringe))} ${r1(-hw * 0.9)} ${r1(-hh * (0.66 + fringe))} ${r1(-hw * 1.06)} ${r1(-hh * 0.46)} Z`, c);
  // hair volume behind the head (long styles): a dome a little larger than the skull, down to the ears
  const volume = P(`M ${r1(-hw * 1.12)} ${r1(-hh * 0.3)} C ${r1(-hw * 1.24)} ${r1(-hh * 1.34)} ${r1(hw * 1.24)} ${r1(-hh * 1.34)} ${r1(hw * 1.12)} ${r1(-hh * 0.3)} Z`, dark);
  if (layer === "back") {
    if (["bun", "braid", "ponytail", "open_long", "bob"].includes(st)) {
      const extra = hairBack(st, hw, hh, c, dark);
      return volume + extra;
    }
    return "";
  }
  return hairFront(st, hw, hh, c, cap);
}

function hairBack(st: string, hw: number, hh: number, c: string, dark: string): string {
  {
    switch (st) {
      case "bun":
        return circle(-hw * 0.1, -hh * 1.0, hw * 0.42, c) + circle(-hw * 0.1, -hh * 1.0, hw * 0.26, dark);
      case "braid": {
        let s = P(`M ${r1(-hw * 1.05)} ${r1(-hh * 0.6)} Q ${r1(-hw * 1.2)} ${r1(-hh * 0.1)} ${r1(-hw * 0.95)} ${r1(hh * 0.05)} L ${r1(-hw * 0.6)} ${r1(-hh * 0.3)} Z`, c);
        for (let k = 0; k < 6; k++) s += ellipse(-hw * 1.02, hh * 0.05 + k * 22, 11 - k * 0.6, 14, k % 2 ? c : dark);
        return s;
      }
      case "ponytail":
        return P(`M ${r1(-hw * 0.7)} ${r1(-hh * 0.95)} C ${r1(-hw * 1.7)} ${r1(-hh * 0.9)} ${r1(-hw * 1.6)} ${r1(-hh * 0.1)} ${r1(-hw * 1.25)} ${r1(hh * 0.15)} C ${r1(-hw * 1.15)} ${r1(-hh * 0.3)} ${r1(-hw * 1.1)} ${r1(-hh * 0.6)} ${r1(-hw * 0.6)} ${r1(-hh * 0.75)} Z`, c);
      case "open_long":
        return P(`M ${r1(-hw * 1.12)} ${r1(-hh * 0.75)} C ${r1(-hw * 1.35)} ${r1(-hh * 0.2)} ${r1(-hw * 1.3)} ${r1(hh * 0.35)} ${r1(-hw * 1.0)} ${r1(hh * 0.45)} L ${r1(hw * 1.0)} ${r1(hh * 0.45)} C ${r1(hw * 1.3)} ${r1(hh * 0.35)} ${r1(hw * 1.35)} ${r1(-hh * 0.2)} ${r1(hw * 1.12)} ${r1(-hh * 0.75)} Z`, dark);
      case "bob":
        return P(`M ${r1(-hw * 1.15)} ${r1(-hh * 0.75)} C ${r1(-hw * 1.3)} ${r1(-hh * 0.3)} ${r1(-hw * 1.2)} ${r1(-hh * 0.08)} ${r1(-hw * 0.95)} ${r1(-hh * 0.1)} L ${r1(hw * 0.95)} ${r1(-hh * 0.1)} C ${r1(hw * 1.2)} ${r1(-hh * 0.08)} ${r1(hw * 1.3)} ${r1(-hh * 0.3)} ${r1(hw * 1.15)} ${r1(-hh * 0.75)} Z`, dark);
      default:
        return "";
    }
  }
}

function hairFront(st: string, hw: number, hh: number, c: string, cap: (fringe: number, part?: number) => string): string {
  const base = hairBase(st, hw, hh, c, cap);
  if (!base || st === "balding" || st === "bald") return base;
  const hi = shade(c, c === "#e8e4dc" || c === "#d8d2c8" ? 0.15 : 0.35);
  const strands = [-0.5, -0.1, 0.3].map((k) => P(`M ${r1(hw * k)} ${r1(-hh * 1.08)} Q ${r1(hw * (k + 0.12))} ${r1(-hh * 0.96)} ${r1(hw * (k + 0.05))} ${r1(-hh * 0.82)}`, "none", ` stroke="${shade(c, -0.3)}" stroke-width="${r1(hw * 0.035)}" stroke-linecap="round" opacity="0.7"`)).join("");
  return base + strands + P(`M ${r1(-hw * 0.55)} ${r1(-hh * 1.06)} Q ${r1(hw * 0.05)} ${r1(-hh * 1.2)} ${r1(hw * 0.6)} ${r1(-hh * 1.02)}`, "none", ` stroke="${hi}" stroke-width="${r1(hw * 0.09)}" stroke-linecap="round" opacity="0.35"`);
}

function hairBase(st: string, hw: number, hh: number, c: string, cap: (fringe: number, part?: number) => string): string {
  const dark = shade(c, -0.18);
  switch (st) {
    case "bun":
    case "braid":
    case "ponytail":
    case "open_long":
      return cap(0.02, -0.05) + line(-hw * 0.04, -hh * 0.98, -hw * 0.02, -hh * 0.84, shade(c, -0.3), 2);
    case "bob":
      return cap(0.12, 0.3);
    case "short":
      return cap(0.06, 0.35);
    case "side_part":
      return cap(0.1, 0.55) + P(`M ${r1(hw * 0.5)} ${r1(-hh * 0.95)} Q ${r1(-hw * 0.2)} ${r1(-hh * 0.98)} ${r1(-hw * 0.9)} ${r1(-hh * 0.66)} L ${r1(-hw * 0.7)} ${r1(-hh * 0.8)} Z`, dark);
    case "curly": {
      let s = cap(0.04, 0.3);
      for (let k = 0; k < 9; k++) {
        const a = Math.PI * (0.05 + (k / 8) * 0.9);
        s += circle(-Math.cos(a) * hw * 1.0, -hh * 0.62 - Math.sin(a) * hh * 0.42, hw * 0.22, c);
      }
      return s;
    }
    case "spiky": {
      let pts = `M ${r1(-hw * 1.08)} ${r1(-hh * 0.5)}`;
      for (let k = 0; k <= 7; k++) {
        const x = -hw * 1.08 + (k / 7) * hw * 2.16;
        pts += ` L ${r1(x - hw * 0.1)} ${r1(-hh * 1.12 + (k % 2) * hh * 0.1)} L ${r1(x + hw * 0.06)} ${r1(-hh * 0.86)}`;
      }
      pts += ` L ${r1(hw * 1.08)} ${r1(-hh * 0.5)} C ${r1(hw * 0.6)} ${r1(-hh * 0.8)} ${r1(-hw * 0.6)} ${r1(-hh * 0.8)} ${r1(-hw * 1.08)} ${r1(-hh * 0.5)} Z`;
      return P(pts, c);
    }
    case "balding":
      return P(`M ${r1(-hw * 1.07)} ${r1(-hh * 0.45)} C ${r1(-hw * 1.12)} ${r1(-hh * 0.75)} ${r1(-hw * 0.9)} ${r1(-hh * 0.85)} ${r1(-hw * 0.7)} ${r1(-hh * 0.8)} L ${r1(-hw * 0.88)} ${r1(-hh * 0.45)} Z`, c) +
        P(`M ${r1(hw * 1.07)} ${r1(-hh * 0.45)} C ${r1(hw * 1.12)} ${r1(-hh * 0.75)} ${r1(hw * 0.9)} ${r1(-hh * 0.85)} ${r1(hw * 0.7)} ${r1(-hh * 0.8)} L ${r1(hw * 0.88)} ${r1(-hh * 0.45)} Z`, c);
    default:
      return "";
  }
}

function eyes(id: string, m: Metrics, t: CharacterTraits, skin: string): string {
  const hw = m.headW / 2,
    hh = m.headH;
  const dx = hw * 0.07;
  const ex = hw * 0.37,
    ey = -hh * 0.46;
  const ew = hw * (t.age === "child" ? 0.2 : 0.185),
    eh = ew * 1.2;
  const fem = t.gender === "female";
  const lash = fem ? 2.8 : 2.2;
  const one = (x: number, shape: (typeof EYES)[number]) => {
    switch (shape) {
      case "open":
      case "wide": {
        const k = shape === "wide" ? 1.18 : 1;
        return ellipse(x, ey, ew * k, eh * k, EYE_WHITE) + circle(x + dx * 0.6, ey + 1.5, ew * 0.7 * (shape === "wide" ? 0.82 : 1), IRIS) +
          circle(x + dx * 0.6, ey + 1, ew * 0.34, "#120a06") + circle(x + dx * 0.6 + ew * 0.25, ey - ew * 0.3, ew * 0.2, "#fff") +
          P(`M ${r1(x - ew * k - 2)} ${r1(ey - eh * 0.2)} Q ${r1(x)} ${r1(ey - eh * k * 1.28)} ${r1(x + ew * k + 2)} ${r1(ey - eh * 0.2)}`, "none", ` stroke="${INK}" stroke-width="${lash}" stroke-linecap="round"`) +
          (fem ? line(x + ew * k, ey - eh * 0.45, x + ew * k + 5, ey - eh * 0.75, INK, 2.4) : "");
      }
      case "half":
        return ellipse(x, ey + eh * 0.25, ew, eh * 0.6, EYE_WHITE) + circle(x + dx * 0.6, ey + eh * 0.3, ew * 0.6, IRIS) +
          P(`M ${r1(x - ew - 3)} ${r1(ey)} Q ${r1(x)} ${r1(ey - eh * 0.25)} ${r1(x + ew + 3)} ${r1(ey)} L ${r1(x + ew + 3)} ${r1(ey - eh - 3)} L ${r1(x - ew - 3)} ${r1(ey - eh - 3)} Z`, skin) +
          P(`M ${r1(x - ew - 2)} ${r1(ey + 1)} Q ${r1(x)} ${r1(ey - eh * 0.22)} ${r1(x + ew + 2)} ${r1(ey + 1)}`, "none", ` stroke="${INK}" stroke-width="${lash}" stroke-linecap="round"`);
      case "closed":
        return P(`M ${r1(x - ew - 1)} ${r1(ey + 2)} Q ${r1(x)} ${r1(ey + eh * 0.55)} ${r1(x + ew + 1)} ${r1(ey + 2)}`, "none", ` stroke="${INK}" stroke-width="${lash}" stroke-linecap="round"`);
      case "happy":
        return P(`M ${r1(x - ew - 1)} ${r1(ey + 4)} Q ${r1(x)} ${r1(ey - eh * 0.7)} ${r1(x + ew + 1)} ${r1(ey + 4)}`, "none", ` stroke="${INK}" stroke-width="${lash + 0.6}" stroke-linecap="round"`);
    }
  };
  return EYES.map((s) => g(`${id}-eyes-${s}`, one(-ex + dx, s) + one(ex + dx, s), "", s === "open" ? "" : hidden)).join("");
}

function brows(id: string, m: Metrics, t: CharacterTraits): string {
  const hw = m.headW / 2,
    hh = m.headH;
  const dx = hw * 0.07;
  const bx = hw * 0.37,
    by = -hh * 0.685;
  const bw = hw * 0.25;
  const c = t.hair.color === "#e8e4dc" || t.hair.color === "#9a9590" ? shade(t.hair.color, -0.25) : shade(t.hair.color, -0.05);
  const th = hw * (t.gender === "female" ? 0.085 : 0.11);
  // (inner dy, outer dy) per brow: negative is up
  const sets: Record<(typeof BROWS)[number], [number, number, number]> = {
    neutral: [0, 2, -5],
    raised: [-9, -7, -5],
    angry: [7, -5, 0],
    sad: [-8, 5, 0],
    worried: [-6, 2, 2],
  };
  const one = (side: -1 | 1, s: (typeof BROWS)[number]) => {
    const [inner, outer, arch] = sets[s];
    const xi = side * bx * 0.45 + dx,
      xo = side * (bx + bw * 0.9) + dx;
    return P(`M ${r1(xi)} ${r1(by + inner)} Q ${r1((xi + xo) / 2)} ${r1(by + (inner + outer) / 2 + arch)} ${r1(xo)} ${r1(by + outer)}`, "none", ` stroke="${c}" stroke-width="${th}" stroke-linecap="round"`);
  };
  return BROWS.map((s) => g(`${id}-brows-${s}`, one(-1, s) + one(1, s), "", s === "neutral" ? "" : hidden)).join("");
}

function mouths(id: string, m: Metrics, t: CharacterTraits): string {
  const hw = m.headW / 2,
    hh = m.headH;
  const cx = hw * 0.1,
    cy = -hh * 0.2;
  const w = hw * 0.36;
  const k = hh / 134;
  const stroke = (d: string, sw = 3.2) => P(d, "none", ` stroke="${LIPS}" stroke-width="${sw}" stroke-linecap="round"`);
  const open = (ow: number, oh: number, teeth = true) =>
    P(`M ${r1(cx - ow)} ${r1(cy)} Q ${r1(cx)} ${r1(cy - oh * 0.35)} ${r1(cx + ow)} ${r1(cy)} Q ${r1(cx)} ${r1(cy + oh * 1.2)} ${r1(cx - ow)} ${r1(cy)} Z`, MOUTH_IN, ` stroke="${LIPS}" stroke-width="2.4"`) +
    (oh > 8 ? ellipse(cx, cy + oh * 0.65, ow * 0.5, oh * 0.28, TONGUE) : "") +
    (teeth && oh > 6 ? P(`M ${r1(cx - ow * 0.75)} ${r1(cy - oh * 0.08)} Q ${r1(cx)} ${r1(cy - oh * 0.2)} ${r1(cx + ow * 0.75)} ${r1(cy - oh * 0.08)} L ${r1(cx + ow * 0.6)} ${r1(cy + oh * 0.12)} Q ${r1(cx)} ${r1(cy + oh * 0.05)} ${r1(cx - ow * 0.6)} ${r1(cy + oh * 0.12)} Z`, TEETH) : "");
  const shapes: Record<(typeof MOUTHS)[number], string> = {
    closed: stroke(`M ${r1(cx - w * 0.55)} ${r1(cy)} Q ${r1(cx)} ${r1(cy + 4)} ${r1(cx + w * 0.55)} ${r1(cy)}`),
    small: open(w * 0.45, 7 * k + 2, false),
    open: open(w * 0.58, 14 * k + 2),
    wide: open(w * 0.75, 22 * k + 2),
    o: ellipse(cx, cy + 4, w * 0.32, w * 0.42, MOUTH_IN, ` stroke="${LIPS}" stroke-width="2.4"`),
    smile: stroke(`M ${r1(cx - w * 0.75)} ${r1(cy - 4)} Q ${r1(cx)} ${r1(cy + 14)} ${r1(cx + w * 0.75)} ${r1(cy - 4)}`, 3.6),
    frown: stroke(`M ${r1(cx - w * 0.6)} ${r1(cy + 6)} Q ${r1(cx)} ${r1(cy - 7)} ${r1(cx + w * 0.6)} ${r1(cy + 6)}`, 3.6),
    smirk: stroke(`M ${r1(cx - w * 0.5)} ${r1(cy + 2)} Q ${r1(cx + w * 0.2)} ${r1(cy + 5)} ${r1(cx + w * 0.7)} ${r1(cy - 7)}`, 3.6),
    laugh: P(`M ${r1(cx - w * 0.85)} ${r1(cy - 4)} Q ${r1(cx)} ${r1(cy + 0)} ${r1(cx + w * 0.85)} ${r1(cy - 4)} Q ${r1(cx)} ${r1(cy + 30)} ${r1(cx - w * 0.85)} ${r1(cy - 4)} Z`, MOUTH_IN, ` stroke="${LIPS}" stroke-width="2.4"`) +
      P(`M ${r1(cx - w * 0.7)} ${r1(cy - 2)} Q ${r1(cx)} ${r1(cy + 2)} ${r1(cx + w * 0.7)} ${r1(cy - 2)} L ${r1(cx + w * 0.55)} ${r1(cy + 5)} Q ${r1(cx)} ${r1(cy + 8)} ${r1(cx - w * 0.55)} ${r1(cy + 5)} Z`, TEETH) +
      ellipse(cx, cy + 17, w * 0.38, 5, TONGUE),
    cry: P(`M ${r1(cx - w * 0.7)} ${r1(cy + 8)} Q ${r1(cx)} ${r1(cy - 12)} ${r1(cx + w * 0.7)} ${r1(cy + 8)} Q ${r1(cx)} ${r1(cy + 4)} ${r1(cx - w * 0.7)} ${r1(cy + 8)} Z`, MOUTH_IN, ` stroke="${LIPS}" stroke-width="2.6"`),
  };
  return MOUTHS.map((s) => g(`${id}-mouth-${s}`, shapes[s], "", s === "closed" ? "" : hidden)).join("");
}

function head(id: string, t: CharacterTraits, m: Metrics, skin: string): { back: string; front: string } {
  const hw = m.headW / 2,
    hh = m.headH;
  const dx = hw * 0.07;
  const f = t.face;
  const back = hair(t, m, "back");
  let s = "";
  // ears
  s += ellipse(-hw * 0.97, -hh * 0.47, hw * 0.18, hh * 0.12, shade(skin, -0.08)) + ellipse(hw * 0.97, -hh * 0.47, hw * 0.18, hh * 0.12, shade(skin, -0.08));
  if (t.gender === "female" && t.age !== "child") s += circle(-hw * 0.97, -hh * 0.36, hw * 0.09, "#e0b44a") + circle(hw * 0.97, -hh * 0.36, hw * 0.09, "#e0b44a");
  // face shape
  const jaw = t.gender === "male" && t.age !== "child" ? 0.5 : 0.36; // chin half-width (fraction of hw)
  const face = `M ${r1(-hw * jaw)} ${r1(-hh * 0.02)} Q 0 ${r1(hh * 0.04)} ${r1(hw * jaw)} ${r1(-hh * 0.02)} C ${r1(hw * (jaw + 0.25))} ${r1(-hh * 0.08)} ${r1(hw * 0.96)} ${r1(-hh * 0.26)} ${r1(hw)} ${r1(-hh * 0.5)} C ${r1(hw * 1.04)} ${r1(-hh * 0.84)} ${r1(hw * 0.62)} ${r1(-hh)} 0 ${r1(-hh)} C ${r1(-hw * 0.62)} ${r1(-hh)} ${r1(-hw * 1.04)} ${r1(-hh * 0.84)} ${r1(-hw)} ${r1(-hh * 0.5)} C ${r1(-hw * 0.96)} ${r1(-hh * 0.26)} ${r1(-hw * (jaw + 0.25))} ${r1(-hh * 0.08)} ${r1(-hw * jaw)} ${r1(-hh * 0.02)} Z`;
  s += P(face, skin);
  s += P(face, `url(#${id}-skinvol)`);
  // cheekbone highlight (near side) and jaw shadow tone (far side)
  s += ellipse(hw * 0.5 + dx, -hh * 0.36, hw * 0.2, hh * 0.08, "#fff", ' opacity="0.10"');
  s += P(`M ${r1(-hw * 0.9)} ${r1(-hh * 0.35)} C ${r1(-hw * 0.8)} ${r1(-hh * 0.1)} ${r1(-hw * 0.45)} ${r1(-hh * 0.02)} 0 0 C ${r1(-hw * 0.35)} ${r1(-hh * 0.06)} ${r1(-hw * 0.7)} ${r1(-hh * 0.18)} ${r1(-hw * 0.9)} ${r1(-hh * 0.35)} Z`, shade(skin, -0.07));
  if (f.wrinkles) {
    s += line(-hw * 0.4 + dx, -hh * 0.75, hw * 0.4 + dx, -hh * 0.75, shade(skin, -0.25), 2) + line(-hw * 0.3 + dx, -hh * 0.79, hw * 0.3 + dx, -hh * 0.79, shade(skin, -0.25), 2);
    s += line(-hw * 0.62 + dx, -hh * 0.42, -hw * 0.7 + dx, -hh * 0.38, shade(skin, -0.25), 2) + line(hw * 0.62 + dx, -hh * 0.42, hw * 0.7 + dx, -hh * 0.38, shade(skin, -0.25), 2);
    s += P(`M ${r1(-hw * 0.32 + dx)} ${r1(-hh * 0.32)} Q ${r1(-hw * 0.42 + dx)} ${r1(-hh * 0.2)} ${r1(-hw * 0.34 + dx)} ${r1(-hh * 0.12)}`, "none", ` stroke="${shade(skin, -0.22)}" stroke-width="2"`);
    s += P(`M ${r1(hw * 0.5 + dx)} ${r1(-hh * 0.32)} Q ${r1(hw * 0.6 + dx)} ${r1(-hh * 0.2)} ${r1(hw * 0.52 + dx)} ${r1(-hh * 0.12)}`, "none", ` stroke="${shade(skin, -0.22)}" stroke-width="2"`);
  }
  s += g(`${id}-blush`, ellipse(-hw * 0.55 + dx, -hh * 0.3, hw * 0.17, hh * 0.05, BLUSH, ' opacity="0.45"') + ellipse(hw * 0.62 + dx, -hh * 0.3, hw * 0.15, hh * 0.05, BLUSH, ' opacity="0.45"'), "", t.gender === "female" || t.age === "child" ? "" : hidden);
  s += eyes(id, m, t, skin);
  s += brows(id, m, t);
  // nose
  s += P(`M ${r1(dx * 2)} ${r1(-hh * 0.5)} L ${r1(dx * 2 + hw * 0.16)} ${r1(-hh * 0.33)} L ${r1(dx * 2 - hw * 0.02)} ${r1(-hh * 0.31)} Z`, shade(skin, -0.12));
  s += P(`M ${r1(dx * 2 - hw * 0.1)} ${r1(-hh * 0.31)} Q ${r1(dx * 2 + hw * 0.04)} ${r1(-hh * 0.27)} ${r1(dx * 2 + hw * 0.17)} ${r1(-hh * 0.32)}`, "none", ` stroke="${shade(skin, -0.35)}" stroke-width="${r1(hw * 0.05)}" stroke-linecap="round"`);
  if (f.moustache) s += P(`M ${r1(dx * 1.4 - hw * 0.34)} ${r1(-hh * 0.24)} Q ${r1(dx * 1.4)} ${r1(-hh * 0.33)} ${r1(dx * 1.4 + hw * 0.34)} ${r1(-hh * 0.24)} Q ${r1(dx * 1.4)} ${r1(-hh * 0.27)} ${r1(dx * 1.4 - hw * 0.34)} ${r1(-hh * 0.24)} Z`, t.hair.color);
  s += mouths(id, m, t);
  if (f.beard) s += P(`M ${r1(-hw * 0.92)} ${r1(-hh * 0.42)} C ${r1(-hw * 0.85)} ${r1(-hh * 0.05)} ${r1(-hw * 0.4)} ${r1(hh * 0.08)} 0 ${r1(hh * 0.08)} C ${r1(hw * 0.4)} ${r1(hh * 0.08)} ${r1(hw * 0.85)} ${r1(-hh * 0.05)} ${r1(hw * 0.92)} ${r1(-hh * 0.42)} C ${r1(hw * 0.7)} ${r1(-hh * 0.2)} ${r1(hw * 0.45)} ${r1(-hh * 0.1)} ${r1(hw * 0.3)} ${r1(-hh * 0.13)} Q ${r1(dx)} ${r1(-hh * 0.02)} ${r1(-hw * 0.3)} ${r1(-hh * 0.13)} C ${r1(-hw * 0.45)} ${r1(-hh * 0.1)} ${r1(-hw * 0.7)} ${r1(-hh * 0.2)} ${r1(-hw * 0.92)} ${r1(-hh * 0.42)} Z`, t.hair.color);
  s += g(`${id}-tears`, P(`M ${r1(-hw * 0.36 + dx)} ${r1(-hh * 0.4)} q -6 22 0 40 q 6 -18 0 -40 Z`, TEAR) + P(`M ${r1(hw * 0.36 + dx)} ${r1(-hh * 0.4)} q -6 22 0 40 q 6 -18 0 -40 Z`, TEAR), "", hidden);
  if (f.bindi) s += circle(dx, -hh * 0.62, 4.2, BINDI);
  if (f.tilak) s += line(dx, -hh * 0.74, dx, -hh * 0.6, BINDI, 4);
  s += hair(t, m, "front");
  if (t.accessories.includes("turban")) {
    s += P(`M ${r1(-hw * 1.12)} ${r1(-hh * 0.6)} C ${r1(-hw * 1.25)} ${r1(-hh * 1.35)} ${r1(hw * 1.25)} ${r1(-hh * 1.35)} ${r1(hw * 1.12)} ${r1(-hh * 0.6)} Q 0 ${r1(-hh * 0.74)} ${r1(-hw * 1.12)} ${r1(-hh * 0.6)} Z`, "#d9822b");
    for (let k = 0; k < 3; k++) s += P(`M ${r1(-hw * 1.08)} ${r1(-hh * (0.68 + k * 0.13))} Q 0 ${r1(-hh * (0.86 + k * 0.12))} ${r1(hw * 1.08)} ${r1(-hh * (0.72 + k * 0.13))}`, "none", ' stroke="#b0611c" stroke-width="3"');
  }
  if (f.glasses || t.accessories.includes("glasses")) {
    const gx = hw * 0.36,
      gy = -hh * 0.47,
      gr = hw * 0.25;
    s += `<g fill="none" stroke="#3a2a22" stroke-width="3.2"><circle cx="${r1(-gx + dx)}" cy="${r1(gy)}" r="${r1(gr)}"/><circle cx="${r1(gx + dx)}" cy="${r1(gy)}" r="${r1(gr)}"/><path d="M ${r1(-gx + gr + dx)} ${r1(gy)} Q ${r1(dx)} ${r1(gy - 6)} ${r1(gx - gr + dx)} ${r1(gy)}"/></g>`;
  }
  return { back, front: s };
}

/** The whole rigged character as an SVG <g> (not yet placed on stage). */
function volumeDefs(id: string): string {
  return `<defs><linearGradient id="${id}-vol" x1="0" y1="0" x2="1" y2="0.35"><stop offset="0" stop-color="#000" stop-opacity="0.16"/><stop offset="0.45" stop-color="#000" stop-opacity="0"/><stop offset="0.75" stop-color="#fff" stop-opacity="0.08"/><stop offset="1" stop-color="#000" stop-opacity="0.1"/></linearGradient>` +
    `<linearGradient id="${id}-skinvol" x1="0" y1="0" x2="0.25" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0.06"/><stop offset="0.6" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity="0.14"/></linearGradient></defs>`;
}

export function buildCharacter(id: string, t: CharacterTraits): { svg: string; m: Metrics } {
  const m = metrics(t);
  const d = dress(t, m);
  const skin = t.skin;
  const legs = leg(id, "B", m, d, skin) + leg(id, "F", m, d, skin);
  const lower = g(`${id}-lower`, lowerGarment(m, d), "", d.skirt ? INK_F : "");
  const hd = head(id, t, m, skin);
  const at = `translate(0,${r1(-m.torsoH - m.neck)})`;
  // the hair behind the head (buns, braids, long hair) is its own layer behind the body, moved with the head
  const torsoG = g(
    `${id}-torso`,
    arm(id, "B", t, m, d, skin) + g(`${id}-headback`, hd.back, at) + torso(t, m, d, skin) + drapes(t, m, d) +
      g(`${id}-head`, hd.front, at, INK_F) + arm(id, "F", t, m, d, skin),
  );
  const hips = g(`${id}-hips`, legs + lower + torsoG, `translate(0,${r1(m.hipY)})`, INK_F);
  const shadow = ellipse(0, 4, m.hipW * 0.75, 12, "#000", ' opacity="0.16"');
  // VOLID: the body parts are built without the id; the volume gradient is per character
  return { svg: g(`${id}-root`, volumeDefs(id) + shadow + hips).split("VOLID").join(`${id}-vol`), m };
}
