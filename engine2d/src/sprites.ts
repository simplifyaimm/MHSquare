// Sprite characters: AI-drawn full-body poses (one transparent image per pose, drawn facing right) instead of the
// parametric puppet. The player picks one image per frame from the pose + expression; talking poses have a
// "<key>_open" twin (only the mouth differs) for lip-sync; walking alternates two stride images.
// The table below is exported in the scene schema ("x-sprites") so the backend draws exactly the poses needed.

import type { Expression, Pose } from "./types.ts";

export const SPRITE_KEYS = ["stand", "talk", "angry", "point", "hips", "crossed", "namaste", "shocked", "sad", "cry", "laugh", "think", "bow", "happy", "give", "sit", "phone", "walk1", "walk2"] as const;
export type SpriteKey = (typeof SPRITE_KEYS)[number];

/** Poses that are their own picture whatever the face; the rest are chosen by the expression. */
export const POSE_SPRITE: Partial<Record<Pose, SpriteKey>> = {
  point: "point", hands_on_hips: "hips", arms_crossed: "crossed", namaste: "namaste", touch_feet: "bow", bow: "bow",
  cry: "cry", laugh: "laugh", think: "think", shocked: "shocked", give_object: "give", receive_object: "give", sit: "sit", phone_call: "phone",
}; // prettier-ignore
export const EXPRESSION_SPRITE: Record<Expression, SpriteKey> = {
  neutral: "stand", happy: "happy", sad: "sad", angry: "angry", shocked: "shocked", worried: "think", smug: "hips",
  crying: "cry", laughing: "laugh",
}; // prettier-ignore
export const GESTURE_POSES: Pose[] = ["talk_gesture_1", "talk_gesture_2", "wave"];

/** When a character has no picture for a key yet, the nearest one that tells the same beat. */
export const SPRITE_FALLBACK: Record<SpriteKey, SpriteKey[]> = {
  stand: [], talk: ["stand"], angry: ["talk", "stand"], point: ["angry", "talk", "stand"], hips: ["crossed", "angry", "stand"],
  crossed: ["hips", "angry", "stand"], namaste: ["happy", "stand"], shocked: ["sad", "stand"], sad: ["stand"],
  cry: ["sad", "stand"], laugh: ["happy", "stand"], think: ["sad", "stand"], bow: ["namaste", "stand"], happy: ["stand"],
  give: ["talk", "stand"], sit: ["stand"], phone: ["talk", "stand"], walk1: ["stand"], walk2: ["walk1", "stand"],
}; // prettier-ignore

/** Keys that get a mouth-open twin for lip-sync (the others already show an open mouth or no face). */
export const TALKABLE: SpriteKey[] = ["stand", "talk", "angry", "point", "hips", "crossed", "sad", "happy", "think", "namaste", "give", "sit", "phone"];

/** Height of the figure in a pose relative to standing (bowing folds the body). */
export const SPRITE_HEIGHT: Partial<Record<SpriteKey, number>> = { bow: 0.84, sit: 0.78 };

export function spriteFor(pose: Pose, ex: Expression): SpriteKey {
  const own = POSE_SPRITE[pose];
  if (own) return own;
  const byFace = EXPRESSION_SPRITE[ex];
  if (byFace === "stand" && GESTURE_POSES.includes(pose)) return "talk";
  return byFace;
}

export function pickSprite(have: Set<string>, key: SpriteKey): string | null {
  if (have.has(key)) return key;
  for (const k of SPRITE_FALLBACK[key]) if (have.has(k)) return k;
  return have.has("stand") ? "stand" : (have.values().next().value ?? null);
}
