// Writes schema/*.schema.json from the engine's own lists, so the backend validates LLM output
// against exactly what the player can draw. Run: npm run schema (CI checks the files are current).

import fs from "node:fs";

import { LOCATION_TEMPLATES } from "../src/location.ts";
import { PROP_NAMES } from "../src/props.ts";
import { EXPRESSION_SPRITE, GESTURE_POSES, POSE_SPRITE, SPRITE_FALLBACK, SPRITE_HEIGHT, SPRITE_KEYS, TALKABLE } from "../src/sprites.ts";
import { CLOTH, HAIR_COLOURS, SKIN_TONES } from "../src/palette.ts";
import {
  ACCESSORIES, AGES, BUILDS, CAMERA_MOVES, DRESSINGS, EXPRESSION_LIST, GENDERS, HAIR_STYLES, OUTFITS, POSE_LIST, SHOTS, TIMES, TRANSITIONS, CROWD_REACTIONS,
} from "../src/types.ts"; // prettier-ignore

const out = new URL("../schema/", import.meta.url);
const hex = { type: "string", pattern: "^#[0-9a-fA-F]{6}$" };
const id = { type: "string", pattern: "^[a-z][a-z0-9_]{0,39}$" };
const ms = { type: "integer", minimum: 0, maximum: 600000 };
const unit = { type: "number", minimum: 0, maximum: 1 };
const en = (v: readonly string[]) => ({ enum: [...v] });
const obj = (properties: Record<string, unknown>, required: string[] = []) => ({ type: "object", additionalProperties: false, properties, required });
const event = (key: string, value: unknown, extra: Record<string, unknown> = {}) => obj({ t: ms, [key]: value, ...extra }, ["t", key]);

const character = {
  $schema: "https://json-schema.org/draft/2020-12/schema",
  $id: "engine2d/character",
  title: "Character traits (engine2d)",
  ...obj(
    {
      name: { type: "string", minLength: 1, maxLength: 40 },
      age: en(AGES),
      gender: en(GENDERS),
      build: en(BUILDS),
      skin: hex,
      hair: obj({ style: en(HAIR_STYLES), color: hex }, ["style", "color"]),
      face: obj(Object.fromEntries(["moustache", "beard", "glasses", "bindi", "wrinkles", "tilak"].map((k) => [k, { type: "boolean" }]))),
      outfit: obj({ type: en(OUTFITS), color: hex, color2: hex, border: hex, pattern: en(["plain", "border", "dots", "stripes"]) }, ["type", "color", "color2"]),
      accessories: { type: "array", items: en(ACCESSORIES), uniqueItems: true, maxItems: 4 },
    },
    ["name", "age", "gender", "build", "skin", "hair", "face", "outfit", "accessories"],
  ),
  "x-palette": { skin: SKIN_TONES, hair: HAIR_COLOURS, cloth: CLOTH },
};

const scene = {
  $schema: "https://json-schema.org/draft/2020-12/schema",
  $id: "engine2d/scene",
  title: "Scene JSON (engine2d)",
  ...obj(
    {
      scene_id: id,
      location: obj({ asset: id, time: en(TIMES), dressing: { type: "array", items: en(DRESSINGS), uniqueItems: true } }, ["asset", "time"]),
      duration_ms: { type: "integer", minimum: 500, maximum: 600000 },
      cast: {
        type: "array",
        minItems: 1,
        maxItems: 6,
        items: obj({ char: id, x: unit, facing: en(["left", "right"]), pose: en(POSE_LIST), expression: en(EXPRESSION_LIST), enter: en(["left", "right"]), enter_at: ms }, ["char", "x", "facing"]),
      },
      props: {
        type: "array",
        maxItems: 16,
        items: obj({ asset: id, x: unit, y: unit, held_by: id, on: id, scale: { type: "number", minimum: 0.3, maximum: 3 }, from: ms, until: ms, from_x: { type: "number", minimum: -0.5, maximum: 1.5 }, slide_ms: ms, flip: { type: "boolean" } }, ["asset", "x"]),
      },
      timeline: {
        type: "array",
        minItems: 1,
        items: {
          oneOf: [
            event("camera", obj({ shot: en(SHOTS), target: id, move: en(CAMERA_MOVES), duration: ms }, ["shot"])),
            obj({ t: ms, line: id, speaker: id, pose: en(POSE_LIST), expression: en(EXPRESSION_LIST), look_at: id }, ["t", "line", "speaker"]),
            event("pose", obj({ char: id, pose: en(POSE_LIST), expression: en(EXPRESSION_LIST) }, ["char", "pose"])),
            event("move", obj({ char: id, to_x: { type: "number", minimum: -0.2, maximum: 1.2 }, walk: { type: "boolean" }, duration: { type: "integer", minimum: 100, maximum: 20000 } }, ["char", "to_x", "duration"])),
            event("face", obj({ char: id, facing: en(["left", "right"]) }, ["char", "facing"])),
            event("sfx", id),
            event("transition", en(TRANSITIONS), { duration: { type: "integer", minimum: 0, maximum: 3000 } }),
            event("crowd", en(CROWD_REACTIONS)),
          ],
        },
      },
    },
    ["scene_id", "location", "duration_ms", "cast", "timeline"],
  ),
  "x-location-templates": LOCATION_TEMPLATES,
  "x-props": PROP_NAMES,
  "x-sprites": { keys: SPRITE_KEYS, pose: POSE_SPRITE, expression: EXPRESSION_SPRITE, gesture: GESTURE_POSES, fallback: SPRITE_FALLBACK, talkable: TALKABLE, height: SPRITE_HEIGHT },
};

fs.mkdirSync(out, { recursive: true });
fs.writeFileSync(new URL("character.schema.json", out), JSON.stringify(character, null, 2) + "\n");
fs.writeFileSync(new URL("scene.schema.json", out), JSON.stringify(scene, null, 2) + "\n");
console.log("schema written");
