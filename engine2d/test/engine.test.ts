import { test } from "node:test";
import assert from "node:assert/strict";

import { buildCharacter } from "../src/character.ts";
import { buildLocation, LOCATION_TEMPLATES } from "../src/location.ts";
import { compile, frameAt, sceneSvg } from "../src/player.ts";
import { EXPRESSION_NAMES, mouthFor, POSE_NAMES } from "../src/poses.ts";
import { PROP_NAMES, PROPS } from "../src/props.ts";
import { ALL_TEMPLATES } from "../src/types.ts";
import type { CharacterTraits, Scene, SceneAssets } from "../src/types.ts";

const dadi = {
  name: "Dadi", age: "elder", gender: "female", build: "average", skin: "#c98f62",
  hair: { style: "bun", color: "#e8e4dc" }, face: { glasses: true, bindi: true, wrinkles: true },
  outfit: { type: "saree", color: "#f1e6cf", color2: "#8c1c2b", border: "#8c1c2b", pattern: "border" },
  accessories: ["walking_stick"],
} as CharacterTraits; // prettier-ignore
const raju = {
  name: "Raju", age: "child", gender: "male", build: "slim", skin: "#c98f62",
  hair: { style: "spiky", color: "#1f1613" }, face: {},
  outfit: { type: "school_uniform", color: "#f6f3ec", color2: "#1f2f55" },
  accessories: ["bag"],
} as CharacterTraits; // prettier-ignore

function sample(): { scene: Scene; assets: SceneAssets } {
  const env = Array.from({ length: 50 }, (_, i) => (i % 5) / 5); // 2 s of chatter
  return {
    scene: {
      scene_id: "s1",
      location: { asset: "home", time: "evening" },
      duration_ms: 6000,
      cast: [
        { char: "dadi", x: 0.3, facing: "right", pose: "stand", expression: "neutral" },
        { char: "raju", x: 0.7, facing: "left", pose: "stand", expression: "happy" },
      ],
      timeline: [
        { t: 0, camera: { shot: "wide" } },
        { t: 500, line: "l1", speaker: "dadi", pose: "talk_gesture_1", expression: "happy" },
        { t: 3000, move: { char: "raju", to_x: 0.5, walk: true, duration: 1500 } },
        { t: 3200, camera: { shot: "closeup", target: "raju" } },
      ],
    },
    assets: {
      characters: { dadi, raju },
      locations: { home: { name: "home", template: "living_room" } },
      lines: { l1: { start_ms: 500, duration_ms: 2000, env } },
    },
  };
}

test("every character has the rig groups the player animates", () => {
  const { svg } = buildCharacter("dadi", dadi);
  for (const part of ["root", "hips", "legB", "legF", "kneeB", "kneeF", "torso", "armB", "armF", "elbowB", "elbowF", "head", "headback", "tears", "blush", "stick"])
    assert.ok(svg.includes(`id="dadi-${part}"`), part);
  for (const m of ["closed", "small", "open", "wide"]) assert.ok(svg.includes(`id="dadi-mouth-${m}"`), m);
});

test("lip-sync levels map to mouth shapes", () => {
  assert.equal(mouthFor(0), "closed");
  assert.equal(mouthFor(0.2), "small");
  assert.equal(mouthFor(0.4), "open");
  assert.equal(mouthFor(0.9), "wide");
});

test("a frame is a pure function of time (seekable in any order)", () => {
  const { scene, assets } = sample();
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  const a = JSON.stringify(frameAt(c, 1234));
  frameAt(c, 5000);
  frameAt(c, 10);
  const c2 = compile(scene, assets, { width: 1920, height: 1080 });
  assert.equal(JSON.stringify(frameAt(c2, 1234)), a);
});

test("the speaker's mouth moves during a line and rests after it", () => {
  const { scene, assets } = sample();
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  const shapes = new Set<string>();
  for (let t = 600; t < 2400; t += 40) shapes.add(frameAt(c, t).chars.dadi.mouth);
  assert.ok(shapes.size >= 2, `mouth shapes during line: ${[...shapes]}`);
  assert.equal(frameAt(c, 2000).chars.dadi.speaking, true);
  assert.equal(frameAt(c, 5800).chars.dadi.speaking, false);
  assert.equal(frameAt(c, 1000).chars.raju.speaking, false);
});

test("a narrator line plays as voice only: nobody's mouth moves, the shot still frames someone", () => {
  const { scene, assets } = sample();
  scene.timeline = [
    { t: 0, camera: { shot: "medium" } },
    { t: 500, line: "l1", speaker: "narrator" },
    { t: 600, pose: { char: "raju", pose: "think", expression: "worried" } },
  ];
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  for (let t = 600; t < 2400; t += 200) {
    const f = frameAt(c, t);
    assert.equal(f.chars.dadi.speaking, false);
    assert.equal(f.chars.raju.speaking, false);
    assert.ok(Number.isFinite(f.camera.cx) && Number.isFinite(f.camera.z));
  }
});

test("a late entrance stays off-stage until enter_at, then walks in; the wide shot ignores them until then", () => {
  const { scene, assets } = sample();
  scene.cast[1] = { ...scene.cast[1], enter: "right", enter_at: 3000 };
  scene.timeline = [{ t: 0, camera: { shot: "wide" } }];
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  const W = c.loc.worldW;
  assert.ok(frameAt(c, 2000).chars.raju.x > W);
  assert.ok(frameAt(c, 5200).chars.raju.x < W);
  const alone = compile({ ...scene, cast: [scene.cast[0]] }, assets, { width: 1920, height: 1080 });
  assert.deepEqual(frameAt(c, 2000).camera, frameAt(alone, 2000).camera);
});

test("a walk moves the character to its mark and stops there", () => {
  const { scene, assets } = sample();
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  const x0 = frameAt(c, 2900).chars.raju.x;
  const mid = frameAt(c, 3750).chars.raju.x;
  const end = frameAt(c, 5500).chars.raju.x;
  assert.ok(mid < x0 && end < mid, `${x0} ${mid} ${end}`);
  assert.equal(frameAt(c, 5900).chars.raju.x, end);
});

test("the camera cuts from wide to a close-up", () => {
  const { scene, assets } = sample();
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  assert.ok(frameAt(c, 4000).camera.z > frameAt(c, 1000).camera.z * 2);
});

test("every template, pose, expression and prop renders", () => {
  assert.deepEqual([...LOCATION_TEMPLATES].sort(), [...ALL_TEMPLATES].sort(), "every advertised template is drawn");
  for (const tpl of ALL_TEMPLATES) {
    const l = buildLocation({ name: tpl, template: tpl } as never, 1920, 1080, "night", ["diwali_lights", "marigold"]);
    assert.ok(l.far.length > 100 && l.worldW >= 1920, tpl);
  }
  const { scene, assets } = sample();
  for (const pose of POSE_NAMES)
    for (const expression of EXPRESSION_NAMES) {
      scene.cast[0] = { ...scene.cast[0], pose, expression };
      const c = compile(scene, assets, { width: 640, height: 360 });
      const f = frameAt(c, 200).chars.dadi;
      assert.ok(Number.isFinite(f.angles.armF.up) && Number.isFinite(f.x), `${pose}/${expression}`);
    }
  for (const p of PROP_NAMES) assert.ok(PROPS[p].startsWith("<"), p);
  assert.ok(sceneSvg(compile(scene, assets, { width: 640, height: 360 }), assets).startsWith("<svg"));
});

test("a sprite character shows one pose picture per frame: by pose/expression, lip-sync twin, walk strides", () => {
  const { scene, assets } = sample();
  const img = (w = 400, h = 1100) => ({ src: "data:image/png;base64,AAAA", w, h, ax: 0.5 });
  assets.characters.dadi = { ...dadi, sprites: { stand: img(), stand_open: img(), point: img(600), angry: img() } };
  assets.characters.raju = { ...raju, sprites: { stand: img(), walk1: img(), walk2: img() } };
  scene.timeline = [
    { t: 0, camera: { shot: "wide" } },
    { t: 500, line: "l1", speaker: "dadi", pose: "stand", expression: "neutral" },
    { t: 3000, move: { char: "raju", to_x: 0.5, walk: true, duration: 1500 } },
    { t: 4800, pose: { char: "dadi", pose: "point", expression: "angry" } },
    { t: 5400, pose: { char: "dadi", pose: "cry", expression: "crying" } },
  ];
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  const during = new Set<string>();
  for (let t = 600; t < 2400; t += 40) during.add(frameAt(c, t).chars.dadi.sprite!);
  assert.deepEqual([...during].sort(), ["stand", "stand_open"]); // the mouth opens and closes with the voice
  assert.equal(frameAt(c, 5000).chars.dadi.sprite, "point");
  assert.equal(frameAt(c, 5600).chars.dadi.sprite, "stand"); // no "cry" picture yet: cry → sad → stand
  const strides = new Set([3100, 3400, 3700, 4000].map((t) => frameAt(c, t).chars.raju.sprite));
  assert.deepEqual([...strides].sort(), ["walk1", "walk2"]);
  assert.equal(frameAt(c, 5000).chars.raju.sprite, "stand");
  const svg = sceneSvg(c, assets);
  assert.ok(svg.includes('id="dadi-sp-point"') && !svg.includes('id="dadi-head"'), "sprites replace the puppet");
});

test("painted sets carry background extras: they idle, react to a crowd event, and passers-by walk through", () => {
  const { scene, assets } = sample();
  const img = (w = 400, h = 1100) => ({ src: "data:image/png;base64,AAAA", w, h, ax: 0.5 });
  const loc = scene.location.asset;
  assets.locations[loc] = {
    ...assets.locations[loc],
    image: "data:image/jpeg;base64,AAAA",
    extras: [
      { sprites: { stand: img(), shocked: img(), bow: img() }, x: 0.2, depth: 0.7 },
      { sprites: { stand: img() }, x: 0.8 },
      { sprites: { walk1: img(), walk2: img() }, x: 0.1, speed: 0.05, facing: "left" },
    ],
  };
  scene.timeline = [...scene.timeline, { t: 1500, crowd: "bow" }];
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  const a = frameAt(c, 500).extras, b = frameAt(c, 2000).extras;
  assert.equal(a[0].sprite, "stand");
  assert.equal(b[0].sprite, "bow");
  assert.equal(b[1].sprite, "stand"); // no bow picture: stays standing
  assert.ok(a[0].y < c.loc.floorY && a[1].y < c.loc.floorY, "extras stand behind the cast's feet line");
  assert.ok(b[2].x < a[2].x, "the passer-by walks left");
  assert.ok(new Set([0, 300, 600, 900].map((t) => frameAt(c, t).extras[2].sprite)).size === 2);
  const svg = sceneSvg(c, assets);
  assert.ok(svg.indexOf('id="ex0"') < svg.indexOf(`id="${scene.cast[0].char}"`), "extras are drawn behind the cast");
});

test("painted props: on the floor behind the cast, in a hand in front, shown in their time window, cars drive in", () => {
  const { scene, assets } = sample();
  const img = (w = 400, h = 300) => ({ src: "data:image/png;base64,AAAA", w, h, ax: 0.5 });
  const who = scene.cast[0].char;
  assets.characters[who] = { ...assets.characters[who], sprites: { stand: { ...img(400, 1100), hx: 0.9, hy: 0.55 } } };
  assets.props = { car: { ...img(900, 400), size: 0.8 }, glass: { ...img(100, 160), size: 0.09 } };
  scene.props = [
    { asset: "car", x: 0.6, from: 1000, from_x: 1.3, slide_ms: 1000 },
    { asset: "glass", x: 0, held_by: who, until: 1500 },
    { asset: "chai_cup", x: 0.3 }, // not painted: the flat drawing as before
  ];
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  const f0 = frameAt(c, 500).props, f1 = frameAt(c, 1500).props, f2 = frameAt(c, 2500).props;
  assert.equal(f0[0].show, false, "the car is not there before it arrives");
  assert.ok(f1[0].show && f1[0].x > f2[0].x, "it slides in from the right");
  assert.ok(Math.abs(f2[0].x - 0.6 * c.loc.worldW) < 1, "and stops at its place");
  assert.ok(f0[1].show && !f1[1].show, "the glass is held until 1.5 s");
  const cf = frameAt(c, 500).chars[who];
  assert.ok(Math.abs(f0[1].x - cf.x) > 10 && f0[1].y < cf.y, "the glass is at the hand, not the feet");
  assert.equal(f0[2].show, false, "an unpainted prop has no painted frame");
  const svg = sceneSvg(c, assets);
  assert.ok(svg.indexOf('id="pp0"') < svg.indexOf(`id="${who}"`), "floor props are behind the cast");
  assert.ok(svg.indexOf('id="pp1"') > svg.indexOf(`id="${who}"`), "held props are in front");
  assert.ok(svg.includes('id="prop2"'), "the flat chai cup is still drawn");
});

test("painted props: a small thing placed on a counter rests on its top and is drawn after it", () => {
  const { scene, assets } = sample();
  const img = (w: number, h: number) => ({ src: "data:image/png;base64,AAAA", w, h, ax: 0.5 });
  assets.props = { counter: { ...img(900, 500), size: 0.6 }, files: { ...img(200, 100), size: 0.06 } };
  scene.props = [
    { asset: "files", x: 0.5, on: "counter" },
    { asset: "counter", x: 0.5 },
  ];
  const c = compile(scene, assets, { width: 1920, height: 1080 });
  const [files, counter] = frameAt(c, 500).props;
  const top = c.loc.floorY - 1080 * 0.57 * 0.6 * 0.93;
  assert.equal(counter.y, c.loc.floorY);
  assert.ok(Math.abs(files.y - top) < 1, "the files sit on the counter's top, not on the floor or in the air");
  const svg = sceneSvg(c, assets);
  assert.ok(svg.indexOf('id="pp0"') > svg.indexOf('id="pp1"'), "the files are drawn after (in front of) the counter");
});
