// The Scene JSON player. `compile` reads a scene once; `frameAt(t)` is a pure function of time that gives every
// joint angle, face part, camera and overlay value. `mount` applies frames to the SVG in a page.

import type {
  CharacterTraits,
  CameraMove,
  CastEntry,
  CrowdReaction,
  Extra,
  Expression,
  Pose,
  PropPlacement,
  PropSprite,
  Scene,
  SceneAssets,
  ShotType,
  Sprite,
  TimelineEvent,
} from "./types.ts";
import { SPRITE_HEIGHT, pickSprite, spriteFor, type SpriteKey } from "./sprites.ts";
import { ENV_STEP_MS } from "./types.ts";
import { buildCharacter, type BrowShape, type EyeShape, type Metrics, type MouthShape } from "./character.ts";
import { buildLocation, type BuiltLocation } from "./location.ts";
import { EXPRESSIONS, POSES, blendPose, mouthFor, type PoseAngles } from "./poses.ts";
import { PROPS } from "./props.ts";
import { clamp, easeInOut, lerp, rand } from "./rng.ts";

export interface PlayerOptions {
  width: number;
  height: number;
  subtitles?: boolean;
  fadeInMs?: number;
}

interface LineSpan {
  id: string;
  speaker: string;
  start: number;
  end: number;
  pose?: Pose;
  expression?: Expression;
  lookAt?: string;
  env: number[];
  text?: string;
}

interface Move {
  t: number;
  to: number;
  dur: number;
  walk: boolean;
}

interface CharTrack {
  id: string;
  cast: CastEntry;
  m: Metrics;
  scale: number;
  moves: Move[];
  faces: { t: number; facing: "left" | "right" }[];
  poses: { t: number; pose: Pose; expression?: Expression }[];
  lines: LineSpan[];
  boundaries: number[];
  blinks: number[];
  phase: number;
  sprites?: Set<string>;
  spr?: Record<string, Sprite>;
}

export interface CharFrame {
  x: number; // world px
  y: number; // floor y (world px)
  facing: 1 | -1;
  scale: number;
  angles: PoseAngles;
  bob: number;
  breathe: number;
  headExtra: number;
  eyes: EyeShape;
  brows: BrowShape;
  mouth: MouthShape;
  tears: boolean;
  blush: boolean;
  speaking: boolean;
  sprite?: string; // sprite characters: the picture shown this frame
}

export interface Frame {
  t: number;
  camera: { cx: number; cy: number; z: number };
  chars: Record<string, CharFrame>;
  overlay: number; // black overlay opacity
  extras: ExtraFrame[];
  props: PropFrame[];
  wipe: number; // 0..1 wipe progress
  subtitle: string;
}

export interface Compiled {
  scene: Scene;
  loc: BuiltLocation;
  W: number;
  H: number;
  tracks: CharTrack[];
  lines: LineSpan[];
  cameras: { t: number; shot: ShotType; target?: string; move: CameraMove; dur: number }[];
  transitions: { t: number; kind: string; dur: number }[];
  extras: Extra[];
  crowd: { t: number; react: CrowdReaction }[];
  painted: Record<string, PropSprite>;
  opts: PlayerOptions;
}

const LINE_TAIL = 260; // a gesture holds a moment after its line ends
const POSE_BLEND = 320;

export function compile(scene: Scene, assets: SceneAssets, opts: PlayerOptions): Compiled {
  const W = opts.width,
    H = opts.height;
  const locSpec = assets.locations[scene.location.asset];
  if (!locSpec) throw new Error(`unknown location ${scene.location.asset}`);
  const loc = buildLocation(locSpec, W, H, scene.location.time, scene.location.dressing ?? []);
  const events = [...scene.timeline].sort((a, b) => a.t - b.t);
  const lines: LineSpan[] = [];
  for (const e of events) {
    if ("line" in e) {
      const a = assets.lines[e.line];
      if (!a) throw new Error(`no audio for line ${e.line}`);
      lines.push({ id: e.line, speaker: e.speaker, start: e.t, end: e.t + a.duration_ms, pose: e.pose, expression: e.expression,
                   lookAt: e.look_at, env: a.env, text: assets.subtitles?.[e.line] }); // prettier-ignore
    }
  }
  const S = H / 1080;
  const tracks: CharTrack[] = scene.cast.map((c) => {
    const traits = assets.characters[c.char];
    if (!traits) throw new Error(`unknown character ${c.char}`);
    const { m } = buildCharacter(c.char, traits);
    const moves: Move[] = [];
    if (c.enter) moves.push({ t: c.enter_at ?? 0, to: c.x, dur: 1800, walk: true });
    const faces: CharTrack["faces"] = [];
    const poses: CharTrack["poses"] = [];
    for (const e of events) {
      if ("move" in e && e.move.char === c.char) moves.push({ t: e.t, to: e.move.to_x, dur: Math.max(200, e.move.duration), walk: e.move.walk !== false });
      if ("face" in e && e.face.char === c.char) faces.push({ t: e.t, facing: e.face.facing });
      if ("pose" in e && typeof e.pose === "object" && e.pose.char === c.char) poses.push({ t: e.t, pose: e.pose.pose, expression: e.pose.expression });
    }
    moves.sort((a, b) => a.t - b.t);
    const mine = lines.filter((l) => l.speaker === c.char);
    const boundaries = new Set<number>([0]);
    for (const l of mine) {
      boundaries.add(l.start);
      boundaries.add(l.end + LINE_TAIL);
    }
    for (const p of poses) boundaries.add(p.t);
    for (const mv of moves) {
      boundaries.add(mv.t);
      boundaries.add(mv.t + mv.dur);
    }
    const blinks: number[] = [];
    let b = 600 + rand(c.char, "b0") * 2000;
    while (b < scene.duration_ms) {
      blinks.push(b);
      b += 2000 + rand(c.char, "b", blinks.length) * 4000;
    }
    const sp = traits.sprites ? new Set(Object.keys(traits.sprites)) : undefined;
    return { id: c.char, cast: c, m, scale: S, moves, faces, poses, lines: mine, sprites: sp, spr: traits.sprites,
             boundaries: [...boundaries].sort((x, y) => x - y), blinks, phase: rand(c.char, "phase") * Math.PI * 2 }; // prettier-ignore
  });
  const cameras: Compiled["cameras"] = [];
  const transitions: Compiled["transitions"] = [];
  for (const e of events) {
    if ("camera" in e) cameras.push({ t: e.t, shot: e.camera.shot, target: e.camera.target, move: e.camera.move ?? "none", dur: e.camera.duration ?? 3000 });
    if ("transition" in e) transitions.push({ t: e.t, kind: e.transition, dur: (e as { duration?: number }).duration ?? 600 });
  }
  const crowd = events.flatMap((e) => ("crowd" in e ? [{ t: e.t, react: e.crowd }] : []));
  const extras = locSpec.image ? (locSpec.extras ?? []) : [];
  if (!cameras.length || cameras[0].t > 0) cameras.unshift({ t: 0, shot: "wide", move: "none", dur: 0 });
  return { scene, loc, W, H, tracks, lines, cameras, transitions, extras, crowd, painted: assets.props ?? {}, opts };
}

// ------------------------------------------------------------------------------------------- per-character

function xAt(tr: CharTrack, worldW: number, t: number): { x: number; moving?: Move; dir: number } {
  let x = tr.cast.enter ? (tr.cast.enter === "left" ? -0.12 : 1.12) : tr.cast.x;
  let moving: Move | undefined;
  let dir = 0;
  for (const mv of tr.moves) {
    if (mv.t > t) break;
    const from = x;
    const k = clamp((t - mv.t) / mv.dur, 0, 1);
    x = lerp(from, mv.to, mv.walk ? k : easeInOut(k));
    if (k < 1) {
      moving = mv;
      dir = Math.sign(mv.to - from);
    } else x = mv.to;
  }
  return { x: x * worldW, moving, dir };
}

function facingAt(tr: CharTrack, t: number, dir: number, others: Record<string, number>, selfX: number): 1 | -1 {
  if (dir !== 0) return dir > 0 ? 1 : -1;
  let f: 1 | -1 = tr.cast.facing === "left" ? -1 : 1;
  for (const e of tr.faces) if (e.t <= t) f = e.facing === "left" ? -1 : 1;
  const line = tr.lines.find((l) => l.start <= t && t < l.end + LINE_TAIL);
  if (line?.lookAt && others[line.lookAt] !== undefined) f = others[line.lookAt] >= selfX ? 1 : -1;
  return f;
}

function poseNameAt(tr: CharTrack, t: number, walking: boolean): Pose {
  if (walking) return "walk";
  const line = tr.lines.find((l) => l.start <= t && t < l.end + LINE_TAIL);
  if (line?.pose) return line.pose;
  let p: Pose = tr.cast.pose ?? "stand";
  for (const e of tr.poses) if (e.t <= t) p = e.pose;
  return p;
}

function expressionAt(tr: CharTrack, t: number): Expression {
  let ex: Expression = tr.cast.expression ?? "neutral";
  let at = -1;
  for (const e of tr.poses) if (e.t <= t && e.expression && e.t >= at) { ex = e.expression; at = e.t; } // prettier-ignore
  for (const l of tr.lines) if (l.start <= t && l.expression && l.start >= at) { ex = l.expression; at = l.start; } // prettier-ignore
  return ex;
}

function charFrame(c: Compiled, tr: CharTrack, t: number, xs: Record<string, number>): CharFrame {
  const { x, moving, dir } = xAt(tr, c.loc.worldW, t);
  const walking = !!moving && moving.walk;
  const facing = facingAt(tr, t, dir, xs, x);
  // pose with a short blend from the previous one
  const name = poseNameAt(tr, t, walking);
  let b = 0;
  for (const bt of tr.boundaries) if (bt <= t) b = bt;
  const prev = b > 0 ? poseNameAt(tr, b - 1, (() => { const r = xAt(tr, c.loc.worldW, b - 1); return !!r.moving && r.moving.walk; })()) : name; // prettier-ignore
  const k = easeInOut(clamp((t - b) / POSE_BLEND, 0, 1));
  const angles = blendPose(POSES[prev], POSES[name], k);
  let bob = 0;
  let headExtra = 0;
  const sec = t / 1000;
  if (walking && moving) {
    const ph = ((t - moving.t) / 520) * Math.PI;
    angles.legF = 20 * Math.sin(ph);
    angles.legB = -20 * Math.sin(ph);
    angles.kneeF = Math.max(0, 26 * Math.sin(ph + 1.2));
    angles.kneeB = Math.max(0, -26 * Math.sin(ph + 1.2));
    angles.armF = { up: 10 + 10 * Math.sin(ph + Math.PI), el: 12 };
    angles.armB = { up: 10 + 10 * Math.sin(ph), el: 12 };
    bob = -5 * Math.abs(Math.sin(ph));
  }
  if (name === "wave") angles.armF = { up: angles.armF.up, el: angles.armF.el + 20 * Math.sin(sec * Math.PI * 3.4) };
  if (name === "laugh") angles.lean += 2.2 * Math.sin(sec * Math.PI * 5);
  if (name === "cry") headExtra += 1.4 * Math.sin(sec * Math.PI * 4);
  const speakingLine = tr.lines.find((l) => l.start <= t && t < l.end);
  const speaking = !!speakingLine;
  headExtra += speaking ? 2.2 * Math.sin(sec * Math.PI * 2.3 + tr.phase) : 0.8 * Math.sin(sec * Math.PI * 0.4 + tr.phase);
  const breathe = 1 + 0.007 * Math.sin(sec * Math.PI * 0.6 + tr.phase);
  angles.lean += tr.m.stoop;
  const ex = EXPRESSIONS[expressionAt(tr, t)];
  let eyes: EyeShape = ex.eyes;
  if (eyes === "open" || eyes === "wide" || eyes === "half") {
    for (const bl of tr.blinks) {
      const d = t - bl;
      if (d >= 0 && d < 150) eyes = d < 40 || d > 110 ? "half" : "closed";
    }
  }
  let mouth: MouthShape = ex.mouth;
  if (speakingLine) {
    const i = Math.floor((t - speakingLine.start) / ENV_STEP_MS);
    // smoothing: average with the neighbours so the mouth doesn't flicker frame to frame
    const env = speakingLine.env;
    const v = env.length ? ((env[i] ?? 0) * 2 + (env[i - 1] ?? 0) + (env[i + 1] ?? 0)) / 4 : 0;
    mouth = mouthFor(v);
    if (mouth === "closed" && (ex.mouth === "smile" || ex.mouth === "frown")) mouth = ex.mouth;
  }
  let sprite: string | undefined;
  if (tr.sprites) {
    const key: SpriteKey = walking && moving ? (Math.floor((t - moving.t) / 260) % 2 ? "walk2" : "walk1") : spriteFor(name, expressionAt(tr, t));
    sprite = pickSprite(tr.sprites, key) ?? undefined;
    if (sprite && speaking && (mouth === "open" || mouth === "wide") && tr.sprites.has(`${sprite}_open`)) sprite = `${sprite}_open`;
    if (walking) bob = -6 * Math.abs(Math.sin(((t - moving!.t) / 520) * Math.PI));
  }
  return { x, y: c.loc.floorY, facing, scale: tr.scale, angles, bob, breathe, headExtra, eyes, brows: ex.brows, mouth,
           tears: !!ex.tears, blush: !!ex.blush, speaking, sprite }; // prettier-ignore
}

// ------------------------------------------------------------------------------------------------- camera

function headY(tr: CharTrack, cf: CharFrame): number {
  const m = tr.m;
  return cf.y + cf.scale * (m.hipY - m.torsoH - m.neck - m.headH * 0.5);
}

function frameShot(c: Compiled, shot: ShotType, target: string | undefined, chars: Record<string, CharFrame>, t: number): { cx: number; cy: number; z: number } {
  const { W, H, loc } = c;
  // only who is on stage counts (someone waiting to enter, or gone, stays out of the framing)
  const on = (i: string) => chars[i].x >= 0 && chars[i].x <= loc.worldW;
  const all = Object.keys(chars);
  const ids = all.some(on) ? all.filter(on) : all;
  // a narrator line has no speaker on screen: then frame the first character
  const speaking = c.lines.find((l) => l.start <= t && t < l.end && chars[l.speaker] && ids.includes(l.speaker))?.speaker;
  const tgt = target && chars[target] && ids.includes(target) ? target : (speaking ?? ids[0]);
  const tr = c.tracks.find((x) => x.id === tgt);
  const cf = chars[tgt];
  const xsAll = ids.map((i) => chars[i].x);
  switch (shot) {
    case "wide": {
      const z = 1;
      return { cx: (Math.min(...xsAll) + Math.max(...xsAll)) / 2, cy: H / 2, z };
    }
    case "two_shot": {
      const z = 1.32;
      const others = ids.filter((i) => i !== tgt).sort((a, b) => Math.abs(chars[a].x - cf.x) - Math.abs(chars[b].x - cf.x));
      const ox = others.length ? chars[others[0]].x : cf.x;
      return { cx: (cf.x + ox) / 2, cy: loc.floorY - (H / z) * 0.43, z };
    }
    case "medium": {
      const z = 1.8;
      return { cx: cf.x + cf.facing * (W / z) * 0.1, cy: headY(tr!, cf) + (H / z) * 0.26, z };
    }
    case "closeup":
    case "reaction": {
      const z = shot === "closeup" ? 2.7 : 2.35;
      return { cx: cf.x + cf.facing * (W / z) * 0.17, cy: headY(tr!, cf) + (H / z) * 0.08, z };
    }
  }
}

function cameraAt(c: Compiled, chars: Record<string, CharFrame>, t: number): { cx: number; cy: number; z: number } {
  let cam = c.cameras[0];
  for (const e of c.cameras) if (e.t <= t) cam = e;
  let { cx, cy, z } = frameShot(c, cam.shot, cam.target, chars, t);
  const k = easeInOut(clamp((t - cam.t) / Math.max(1, cam.dur), 0, 1));
  const W = c.W,
    H = c.H;
  if (cam.move === "push_in") z *= 1 + 0.12 * k;
  if (cam.move === "pull_out") z *= 1.12 - 0.12 * k;
  if (cam.move === "pan_left") cx += (W / z) * 0.12 * (1 - 2 * k);
  if (cam.move === "pan_right") cx -= (W / z) * 0.12 * (1 - 2 * k);
  // keep the frame inside the location
  const vw = W / z,
    vh = H / z;
  cx = clamp(cx, vw / 2, c.loc.worldW - vw / 2);
  cy = clamp(cy, vh / 2, H - vh / 2);
  if (cam.move === "shake" && t - cam.t < 500) {
    const a = 1 - (t - cam.t) / 500;
    cx += 9 * a * Math.sin(t * 0.09);
    cy += 7 * a * Math.cos(t * 0.11);
  }
  return { cx, cy, z };
}

export function frameAt(c: Compiled, t: number): Frame {
  // positions first (look_at needs them), then everything else
  const xs: Record<string, number> = {};
  for (const tr of c.tracks) xs[tr.id] = xAt(tr, c.loc.worldW, t).x;
  const chars: Record<string, CharFrame> = {};
  for (const tr of c.tracks) chars[tr.id] = charFrame(c, tr, t, xs);
  const camera = cameraAt(c, chars, t);
  let overlay = 0,
    wipe = 0;
  const fadeIn = c.opts.fadeInMs ?? 0;
  if (fadeIn > 0 && t < fadeIn) overlay = 1 - t / fadeIn;
  for (const tr of c.transitions) {
    if (t < tr.t) continue;
    const k = clamp((t - tr.t) / tr.dur, 0, 1);
    if (tr.kind === "wipe") wipe = Math.max(wipe, k);
    else if (tr.kind !== "cut") overlay = Math.max(overlay, k);
  }
  const line = c.lines.find((l) => l.start <= t && t < l.end + 150);
  return { t, camera, chars, overlay, wipe, extras: extrasAt(c, t), props: propsAt(c, t, chars), subtitle: c.opts.subtitles ? (line?.text ?? "") : "" };
}

// ------------------------------------------------------------------------------------------- background extras

const EXTRA_H = 0.5; // an adult extra's height at depth 0, as a share of the frame height
const EXTRA_BACK = 0.075; // how far up the frame depth 1 moves the feet

export interface ExtraFrame {
  x: number;
  y: number;
  scale: number;
  facing: number;
  sprite: string;
  breathe: number;
}

function extraGeom(c: Compiled, e: Extra): { y: number; h: number } {
  const d = clamp(e.depth ?? 0.6, 0, 1);
  return { y: c.loc.floorY - d * EXTRA_BACK * c.H, h: c.H * EXTRA_H * (1 - 0.28 * d) };
}

export function extrasAt(c: Compiled, t: number): ExtraFrame[] {
  const react = [...c.crowd].reverse().find((k) => k.t <= t)?.react ?? "idle";
  return c.extras.map((e, i) => {
    const g = extraGeom(c, e);
    const dir = e.facing === "left" ? -1 : 1;
    let x = e.x * c.loc.worldW;
    let sprite = "stand";
    if (e.speed && e.sprites.walk1 && e.sprites.walk2) {
      const span = c.loc.worldW * 1.3;
      x = ((((e.x * c.loc.worldW + dir * e.speed * c.loc.worldW * (t / 1000)) % span) + span) % span) - c.loc.worldW * 0.15;
      sprite = Math.floor((t + i * 130) / 300) % 2 ? "walk2" : "walk1";
    } else if (react !== "idle" && e.sprites[react]) sprite = react;
    const breathe = 1 + 0.008 * Math.sin(t / 620 + i * 1.7);
    return { x, y: g.y, scale: 1, facing: dir, sprite, breathe };
  });
}

// ------------------------------------------------------------------------------------------- painted props

const ADULT_H = 0.57; // a standing adult character's height as a share of the frame (619 px at 1080)
const SLIDE_MS = 2200;
const SURFACE = 0.93; // a counter's or table's top is a little below the top of its picture

export interface PropFrame {
  x: number;
  y: number;
  show: boolean;
  flip: number;
}

function propSize(c: Compiled, p: PropPlacement, sp: PropSprite): { w: number; h: number } {
  const h = c.H * ADULT_H * sp.size * (p.scale ?? 1);
  return { w: (h * sp.w) / sp.h, h };
}

/** Where each painted prop is: on the floor (sliding in when it arrives) or in a character's front hand. */
export function propsAt(c: Compiled, t: number, chars: Record<string, CharFrame>): PropFrame[] {
  return (c.scene.props ?? []).map((p) => {
    const sp = c.painted[p.asset];
    const show = !!sp && (p.from ?? 0) <= t && t < (p.until ?? Number.POSITIVE_INFINITY);
    const cf = p.held_by ? chars[p.held_by] : undefined;
    if (sp && cf) {
      const tr = c.tracks.find((x) => x.id === p.held_by)!;
      const fig = cf.sprite ? tr.spr?.[cf.sprite] : undefined;
      let dx = tr.m.H * cf.scale * 0.24;
      let dy = tr.m.H * cf.scale * 0.5;
      if (fig && cf.sprite) {
        const fh = tr.m.H * cf.scale * (SPRITE_HEIGHT[cf.sprite.replace(/_open$/, "") as SpriteKey] ?? 1);
        dx = ((fig.hx ?? Math.min(1, fig.ax + 0.3)) - fig.ax) * ((fh * fig.w) / fig.h);
        dy = (1 - (fig.hy ?? 0.5)) * fh;
      }
      return { x: cf.x + cf.facing * dx, y: cf.y + cf.bob * cf.scale - dy, show, flip: cf.facing };
    }
    let x = p.x;
    if (p.from_x !== undefined) {
      const k = clamp((t - (p.from ?? 0)) / (p.slide_ms ?? SLIDE_MS), 0, 1);
      x = lerp(p.from_x, p.x, 1 - (1 - k) * (1 - k));
    }
    let y = p.y !== undefined ? p.y * c.H : c.loc.floorY;
    const base = p.on ? surfaceOf(c, p.on, t) : undefined;
    if (base !== undefined) y = base;
    return { x: x * c.loc.worldW, y, show, flip: p.flip ? -1 : 1 };
  });
}

/** The top of a floor prop (a counter, a table) on screen at time t: where things placed "on" it rest. */
function surfaceOf(c: Compiled, asset: string, t: number): number | undefined {
  const q = (c.scene.props ?? []).find(
    (o) => o.asset === asset && !o.held_by && !o.on && o.y === undefined && (o.from ?? 0) <= t && t < (o.until ?? Number.POSITIVE_INFINITY),
  );
  const sp = q ? c.painted[q.asset] : undefined;
  if (!q || !sp) return undefined;
  return c.loc.floorY - propSize(c, q, sp).h * SURFACE;
}

/** Painted props: on the floor (behind the cast) or held (in front, centred on the hand). */
function paintedPropsSvg(c: Compiled, held: boolean): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;");
  return (c.scene.props ?? [])
    .map((p, i) => {
      const sp = c.painted[p.asset];
      if (!sp || !!p.held_by !== held) return "";
      const { w, h } = propSize(c, p, sp);
      const x = held ? -w / 2 : -sp.ax * w;
      const y = held ? -h / 2 : -h;
      const shadow = held ? "" : `<ellipse cx="0" cy="2" rx="${f2(w * 0.42)}" ry="${f2(Math.max(4, h * 0.04))}" fill="#000" opacity="0.18"/>`;
      const g = `<g id="pp${i}" style="display:none">${p.on ? "" : shadow}<image href="${esc(sp.src)}" x="${f2(x)}" y="${f2(y)}" width="${f2(w)}" height="${f2(h)}" preserveAspectRatio="none"/></g>`;
      return { g, top: !!p.on };
    })
    .filter((e): e is { g: string; top: boolean } => typeof e !== "string")
    .sort((a, b) => Number(a.top) - Number(b.top)) // things resting on a prop are drawn after it
    .map((e) => e.g)
    .join("");
}

// ------------------------------------------------------------------------------------------- SVG + DOM

const PARALLAX = { far: 0.55, mid: 1, near: 1.3 };

export function sceneSvg(c: Compiled, assets: SceneAssets): string {
  const { W, H, loc } = c;
  let chars = "";
  for (const tr of c.tracks) chars += `<g id="${tr.id}">${tr.sprites ? spriteSvg(tr, assets.characters[tr.id]) : buildCharacter(tr.id, assets.characters[tr.id]).svg}</g>`;
  let props = "";
  (c.scene.props ?? []).forEach((p, i) => {
    if (p.held_by || c.painted[p.asset]) return;
    const y = p.y !== undefined ? p.y * H : loc.floorY;
    props += `<g id="prop${i}" transform="translate(${p.x * loc.worldW},${y}) scale(${(p.scale ?? 1) * (H / 1080)})">${PROPS[p.asset] ?? ""}</g>`;
  });
  const tint = loc.tint.opacity > 0 ? `<rect width="${W}" height="${H}" fill="${loc.tint.color}" opacity="${loc.tint.opacity}"/>` : "";
  const sub = c.opts.subtitles
    ? `<g id="e2d-sub" style="display:none"><rect id="e2d-subbg" x="0" y="${H * 0.86}" rx="${H * 0.012}" height="${H * 0.075}" fill="#000" opacity="0.55"/><text id="e2d-subtx" x="${W / 2}" y="${H * 0.912}" text-anchor="middle" font-family="'Noto Sans Devanagari','Poppins',sans-serif" font-weight="600" font-size="${H * 0.042}" fill="#fff"></text></g>`
    : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" style="display:block">
<defs><filter id="e2d-ink" x="-8%" y="-8%" width="116%" height="116%" color-interpolation-filters="sRGB"><feMorphology in="SourceAlpha" operator="dilate" radius="2.2" result="d"/><feFlood flood-color="#2b1a12" flood-opacity="0.92"/><feComposite in2="d" operator="in" result="o"/><feMerge><feMergeNode in="o"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<radialGradient id="e2d-vignette" cx="50%" cy="48%" r="75%"><stop offset="62%" stop-color="#000" stop-opacity="0"/><stop offset="100%" stop-color="#000" stop-opacity="0.32"/></radialGradient></defs>
<g id="e2d-far">${loc.far}</g><g id="e2d-mid">${loc.mid}${extrasSvg(c)}${paintedPropsSvg(c, false)}${props}${chars}${paintedPropsSvg(c, true)}</g><g id="e2d-near">${loc.near}</g>
${tint}${sub}<rect id="e2d-wipe" x="0" y="0" width="0" height="${H}" fill="#000"/><rect id="e2d-black" width="${W}" height="${H}" fill="#000" opacity="0"/></svg>`;
}

const f2 = (v: number) => Math.round(v * 100) / 100;

/** A sprite character: a contact shadow and every pose picture (hidden but one), feet at (0,0), standing height m.H. */
function spriteSvg(tr: CharTrack, traits: CharacterTraits): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;");
  let imgs = "";
  for (const [key, sp] of Object.entries(traits.sprites ?? {})) {
    const h = tr.m.H * (SPRITE_HEIGHT[key.replace(/_open$/, "") as SpriteKey] ?? 1);
    const w = (h * sp.w) / sp.h;
    imgs += `<image id="${tr.id}-sp-${key}" href="${esc(sp.src)}" x="${f2(-sp.ax * w)}" y="${f2(-h)}" width="${f2(w)}" height="${f2(h)}" preserveAspectRatio="none" style="display:none"/>`;
  }
  const shadow = `<ellipse cx="0" cy="4" rx="${f2(tr.m.hipW * 0.8)}" ry="13" fill="#000" opacity="0.2"/>`;
  return `<g id="${tr.id}-root">${shadow}<g id="${tr.id}-body">${imgs}</g></g>`;
}

/** Background extras: every picture of each (hidden but one), feet at (0,0), a little hazier than the cast. */
function extrasSvg(c: Compiled): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;");
  return c.extras
    .map((e, i) => {
      const { h } = extraGeom(c, e);
      let imgs = "";
      for (const [key, sp] of Object.entries(e.sprites)) {
        if (!sp) continue;
        const hh = h * (key === "bow" ? 0.84 : 1);
        const w = (hh * sp.w) / sp.h;
        imgs += `<image id="ex${i}-${key}" href="${esc(sp.src)}" x="${f2(-sp.ax * w)}" y="${f2(-hh)}" width="${f2(w)}" height="${f2(hh)}" preserveAspectRatio="none" style="display:none"/>`;
      }
      return `<g id="ex${i}" opacity="0.94"><ellipse cx="0" cy="3" rx="${f2(h * 0.12)}" ry="${f2(h * 0.018)}" fill="#000" opacity="0.16"/><g id="ex${i}-body">${imgs}</g></g>`;
    })
    .join("");
}

function layerTransform(c: Compiled, cam: Frame["camera"], f: number): string {
  const z = 1 + (cam.z - 1) * f;
  const cx = c.loc.worldW / 2 + (cam.cx - c.loc.worldW / 2) * f;
  const cy = c.H / 2 + (cam.cy - c.H / 2) * f;
  return `translate(${f2(c.W / 2)},${f2(c.H / 2)}) scale(${f2(z * 1000) / 1000}) translate(${f2(-cx)},${f2(-cy)})`;
}

export interface Mounted {
  seek(sec: number): void;
  pause(): void;
  duration(): number;
  frame(sec: number): Frame;
}

export function mount(root: HTMLElement, scene: Scene, assets: SceneAssets, opts: PlayerOptions): Mounted {
  const c = compile(scene, assets, opts);
  root.innerHTML = sceneSvg(c, assets);
  const el = (id: string) => root.querySelector<SVGGElement>(`[id="${id}"]`);
  const set = (e: Element | null, tf: string) => e && e.setAttribute("transform", tf);
  const show = (e: Element | null, on: boolean) => e && ((e as SVGElement).style.display = on ? "" : "none");
  // held props hang from the front hand
  (scene.props ?? []).forEach((p, i) => {
    if (!p.held_by || c.painted[p.asset]) return;
    const tr = c.tracks.find((x) => x.id === p.held_by);
    const host = el(`${p.held_by}-elbowF`);
    if (!tr || !host) return;
    host.insertAdjacentHTML("beforeend", `<g id="held${i}" transform="translate(0,${tr.m.foreArm + tr.m.handR * 0.6})"><g transform="scale(${p.scale ?? 0.9})">${PROPS[p.asset] ?? ""}</g></g>`);
  });
  const layers = { far: el("e2d-far"), mid: el("e2d-mid"), near: el("e2d-near") };
  const apply = (fr: Frame) => {
    set(layers.far, layerTransform(c, fr.camera, PARALLAX.far));
    set(layers.mid, layerTransform(c, fr.camera, PARALLAX.mid));
    set(layers.near, layerTransform(c, fr.camera, PARALLAX.near));
    for (const tr of c.tracks) {
      const cf = fr.chars[tr.id];
      const id = tr.id;
      const a = cf.angles;
      if (tr.sprites) {
        set(el(id), `translate(${f2(cf.x)},${f2(cf.y)}) scale(${f2(cf.scale * cf.facing * 1000) / 1000},${f2(cf.scale * 1000) / 1000})`);
        set(el(`${id}-root`), `translate(0,${f2(cf.bob)})`);
        set(el(`${id}-body`), `scale(1,${f2(cf.breathe * 1000) / 1000})`);
        for (const k of tr.sprites) show(el(`${id}-sp-${k}`), k === cf.sprite);
        continue;
      }
      set(el(id), `translate(${f2(cf.x)},${f2(cf.y)}) scale(${f2(cf.scale * cf.facing * 1000) / 1000},${f2(cf.scale * 1000) / 1000})`);
      const sitDrop = a.sit * tr.m.thigh * 0.62 + a.drop;
      set(el(`${id}-root`), `translate(0,${f2(cf.bob + sitDrop)})`);
      set(el(`${id}-lower`), a.sit > 0 ? `scale(1,${f2(1 - 0.45 * a.sit)})` : "");
      set(el(`${id}-legF`), `translate(${f2(tr.m.hipW * 0.24)},0) rotate(${f2(-a.legF - a.sit * 0)}) scale(1,${f2(1 - 0.7 * a.sit)})`);
      set(el(`${id}-legB`), `translate(${f2(-tr.m.hipW * 0.24)},0) rotate(${f2(-a.legB)}) scale(1,${f2(1 - 0.7 * a.sit)})`);
      set(el(`${id}-kneeF`), `translate(0,${f2(tr.m.thigh)}) rotate(${f2(a.kneeF)})`);
      set(el(`${id}-kneeB`), `translate(0,${f2(tr.m.thigh)}) rotate(${f2(a.kneeB)})`);
      set(el(`${id}-torso`), `rotate(${f2(a.lean)}) scale(1,${f2(cf.breathe * 1000) / 1000})`);
      const hy = -tr.m.torsoH - tr.m.neck;
      const headTf = `translate(0,${f2(hy)}) rotate(${f2(a.head + cf.headExtra)})`;
      set(el(`${id}-head`), headTf);
      set(el(`${id}-headback`), headTf);
      set(el(`${id}-armF`), `translate(${f2(tr.m.shoulderX)},${f2(tr.m.shoulderY)}) rotate(${f2(-a.armF.up)})`);
      set(el(`${id}-elbowF`), `translate(0,${f2(tr.m.upperArm)}) rotate(${f2(a.armF.el)})`);
      set(el(`${id}-armB`), `translate(${f2(-tr.m.shoulderX)},${f2(tr.m.shoulderY)}) rotate(${f2(a.armB.up)})`);
      set(el(`${id}-elbowB`), `translate(0,${f2(tr.m.upperArm)}) rotate(${f2(-a.armB.el)})`);
      const stick = el(`${id}-stick`);
      if (stick) {
        set(stick, `translate(0,${f2(tr.m.foreArm + tr.m.handR * 0.4)}) rotate(${f2(-(a.armB.up - a.armB.el + a.lean))})`);
        show(stick, Math.abs(a.armB.up) < 35 && a.sit < 0.5);
      }
      for (const s of ["open", "half", "closed", "happy", "wide"]) show(el(`${id}-eyes-${s}`), s === cf.eyes);
      for (const s of ["neutral", "raised", "angry", "sad", "worried"]) show(el(`${id}-brows-${s}`), s === cf.brows);
      for (const s of ["closed", "small", "open", "wide", "o", "smile", "frown", "smirk", "laugh", "cry"]) show(el(`${id}-mouth-${s}`), s === cf.mouth);
      show(el(`${id}-tears`), cf.tears);
      show(el(`${id}-blush`), cf.blush);
      // held props stay upright whatever the arm does
      (scene.props ?? []).forEach((p, i) => {
        if (p.held_by !== id) return;
        const h = el(`held${i}`);
        if (h) set(h, `translate(0,${f2(tr.m.foreArm + tr.m.handR * 0.6)}) rotate(${f2(a.armF.up - a.armF.el - a.lean)})`);
      });
    }
    fr.props.forEach((p, i) => {
      const g = el(`pp${i}`);
      if (!g) return;
      show(g, p.show);
      if (p.show) set(g, `translate(${f2(p.x)},${f2(p.y)}) scale(${p.flip},1)`);
    });
    fr.extras.forEach((x, i) => {
      set(el(`ex${i}`), `translate(${f2(x.x)},${f2(x.y)}) scale(${x.facing},1)`);
      set(el(`ex${i}-body`), `scale(1,${f2(x.breathe * 1000) / 1000})`);
      for (const k of ["stand", "shocked", "bow", "walk1", "walk2"]) show(el(`ex${i}-${k}`), k === x.sprite);
    });
    const black = el("e2d-black");
    black?.setAttribute("opacity", String(f2(fr.overlay)));
    el("e2d-wipe")?.setAttribute("width", String(f2(fr.wipe * c.W)));
    const sub = el("e2d-sub");
    if (sub) {
      show(sub, !!fr.subtitle);
      const tx = root.querySelector<SVGTextElement>("#e2d-subtx");
      const bg = root.querySelector<SVGRectElement>("#e2d-subbg");
      if (tx && fr.subtitle && tx.textContent !== fr.subtitle) {
        tx.textContent = fr.subtitle;
        const w = Math.min(c.W * 0.9, tx.getComputedTextLength() + c.H * 0.06);
        bg?.setAttribute("x", String(f2((c.W - w) / 2)));
        bg?.setAttribute("width", String(f2(w)));
      }
    }
  };
  apply(frameAt(c, 0));
  return {
    seek: (sec: number) => apply(frameAt(c, sec * 1000)),
    pause: () => {},
    duration: () => scene.duration_ms / 1000,
    frame: (sec: number) => frameAt(c, sec * 1000),
  };
}
