// Pose library (joint angles) and expressions (face part choices).
//
// Arm angles are anatomical, the player converts them per side:
//   up  — how far the upper arm is raised out from hanging (0 = down, 90 = horizontal, 170 = overhead)
//   el  — elbow fold: positive folds the forearm in across the body, negative bends it out / up
// "F" is the arm on the side the character faces (it gestures), "B" the far arm.

import type { Expression, Pose } from "./types.ts";
import type { BrowShape, EyeShape, MouthShape } from "./character.ts";

export interface ArmAngles {
  up: number;
  el: number;
}

export interface PoseAngles {
  armF: ArmAngles;
  armB: ArmAngles;
  lean: number; // + leans toward the facing side
  head: number; // + tilts toward the facing side / down
  legF: number;
  legB: number;
  kneeF: number;
  kneeB: number;
  sit: number; // 0..1
  drop: number; // extra downward body offset (px, at scale 1) e.g. crouching
}

const A = (up: number, el: number): ArmAngles => ({ up, el });
const base: PoseAngles = { armF: A(5, 6), armB: A(5, 6), lean: 0, head: 0, legF: -2, legB: 2, kneeF: 0, kneeB: 0, sit: 0, drop: 0 };

export const POSES: Record<Pose, PoseAngles> = {
  stand: base,
  talk_gesture_1: { ...base, armF: A(24, -100), head: 2 },
  talk_gesture_2: { ...base, armF: A(38, -45), armB: A(34, -40), lean: 1 },
  point: { ...base, armF: A(84, -4), lean: 3, head: 2 },
  wave: { ...base, armF: A(150, -25), head: 2 },
  namaste: { ...base, armF: A(18, 128), armB: A(18, 128), head: 4, lean: 2 },
  hands_on_hips: { ...base, armF: A(48, 118), armB: A(48, 118) },
  arms_crossed: { ...base, armF: A(12, 118), armB: A(14, 108), head: -2 },
  cry: { ...base, armF: A(22, 158), armB: A(22, 158), head: 10, lean: 4 },
  laugh: { ...base, armF: A(18, 70), armB: A(14, 40), lean: -4, head: -6 },
  shocked: { ...base, armF: A(48, -105), armB: A(48, -105), lean: -5, head: -4 },
  sit: { ...base, armF: A(12, 48), armB: A(12, 48), sit: 1 },
  walk: base,
  bow: { ...base, lean: 24, head: 10, armF: A(4, 10), armB: A(4, 10) },
  touch_feet: { ...base, lean: 62, head: 6, armF: A(8, 0), armB: A(4, 8), kneeF: 18, kneeB: 18, drop: 26 },
  give_object: { ...base, armF: A(72, -12), lean: 4, head: 3 },
  receive_object: { ...base, armF: A(62, -24), armB: A(24, 60), lean: 3 },
  think: { ...base, armF: A(22, 150), armB: A(20, 100), head: 6 },
  phone_call: { ...base, armF: A(30, 160), head: 4 },
};

export interface Face {
  eyes: EyeShape;
  brows: BrowShape;
  mouth: MouthShape;
  tears?: boolean;
  blush?: boolean;
}

export const EXPRESSIONS: Record<Expression, Face> = {
  neutral: { eyes: "open", brows: "neutral", mouth: "closed" },
  happy: { eyes: "open", brows: "raised", mouth: "smile", blush: true },
  sad: { eyes: "half", brows: "sad", mouth: "frown" },
  angry: { eyes: "open", brows: "angry", mouth: "frown" },
  shocked: { eyes: "wide", brows: "raised", mouth: "o" },
  worried: { eyes: "open", brows: "worried", mouth: "small" },
  smug: { eyes: "half", brows: "raised", mouth: "smirk" },
  crying: { eyes: "closed", brows: "sad", mouth: "cry", tears: true },
  laughing: { eyes: "happy", brows: "raised", mouth: "laugh", blush: true },
};

export const POSE_NAMES = Object.keys(POSES) as Pose[];
export const EXPRESSION_NAMES = Object.keys(EXPRESSIONS) as Expression[];

export function blendPose(a: PoseAngles, b: PoseAngles, k: number): PoseAngles {
  const l = (x: number, y: number) => x + (y - x) * k;
  return {
    armF: A(l(a.armF.up, b.armF.up), l(a.armF.el, b.armF.el)),
    armB: A(l(a.armB.up, b.armB.up), l(a.armB.el, b.armB.el)),
    lean: l(a.lean, b.lean),
    head: l(a.head, b.head),
    legF: l(a.legF, b.legF),
    legB: l(a.legB, b.legB),
    kneeF: l(a.kneeF, b.kneeF),
    kneeB: l(a.kneeB, b.kneeB),
    sit: l(a.sit, b.sit),
    drop: l(a.drop, b.drop),
  };
}

/** Speech: loudness (0..1) → mouth shape. Thresholds tuned for normalised TTS dialogue. */
export function mouthFor(level: number): MouthShape {
  if (level < 0.08) return "closed";
  if (level < 0.28) return "small";
  if (level < 0.55) return "open";
  return "wide";
}
