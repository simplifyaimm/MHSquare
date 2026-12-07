// engine2d contracts: character traits, locations, props and the Scene JSON the LLM writes.
// Everything the player draws is a pure function of (scene, assets, t): re-renders are identical.

export const AGES = ["child", "teen", "adult", "elder"] as const;
export type AgeGroup = (typeof AGES)[number];
export const GENDERS = ["female", "male"] as const;
export type Gender = (typeof GENDERS)[number];
export const BUILDS = ["slim", "average", "heavy"] as const;
export type Build = (typeof BUILDS)[number];

export const OUTFITS = ["saree", "salwar_kurta", "kurta_pyjama", "shirt_trousers", "school_uniform", "suit", "lungi", "sherwani", "lehenga", "office_wear", "apron"] as const;
export type Outfit = (typeof OUTFITS)[number];

export const HAIR_STYLES = ["bun", "braid", "ponytail", "open_long", "bob", "short", "side_part", "curly", "spiky", "balding", "bald"] as const;
export type HairStyle = (typeof HAIR_STYLES)[number];

export const ACCESSORIES = ["dupatta", "turban", "shawl", "walking_stick", "bag", "glasses", "watch"] as const;
export type Accessory = (typeof ACCESSORIES)[number];

export interface CharacterTraits {
  name: string;
  age: AgeGroup;
  gender: Gender;
  build: Build;
  skin: string; // hex, from SKIN_TONES ideally
  hair: { style: HairStyle; color: string };
  face: {
    moustache?: boolean;
    beard?: boolean;
    glasses?: boolean;
    bindi?: boolean;
    wrinkles?: boolean;
    tilak?: boolean;
  };
  outfit: { type: Outfit; color: string; color2: string; border?: string; pattern?: "plain" | "border" | "dots" | "stripes" };
  accessories: Accessory[];
  sprites?: Record<string, Sprite>; // AI-drawn poses (added by the backend at render time): replaces the puppet
}

/** One pose picture: a transparent image of the whole figure facing right. */
export interface Sprite {
  src: string; // data: URI or URL
  w: number; // pixel size of the image
  h: number;
  ax: number; // where the feet are across the image, 0..1 (the figure's anchor)
}

export const EXPRESSION_LIST = ["neutral", "happy", "sad", "angry", "shocked", "worried", "smug", "crying", "laughing"] as const;
export type Expression = (typeof EXPRESSION_LIST)[number];

export const POSE_LIST = ["stand", "talk_gesture_1", "talk_gesture_2", "point", "wave", "namaste", "hands_on_hips", "arms_crossed", "cry", "laugh", "shocked", "sit", "walk", "bow", "touch_feet", "give_object", "receive_object", "think"] as const;
export type Pose = (typeof POSE_LIST)[number];

export const TIMES = ["morning", "noon", "evening", "night"] as const;
export type TimeOfDay = (typeof TIMES)[number];

export const ALL_TEMPLATES = ["village_courtyard", "living_room", "mansion_hall", "kitchen", "village_street", "city_street", "bedroom", "office"] as const;
export type LocationTemplate = (typeof ALL_TEMPLATES)[number];

export const DRESSINGS = ["diwali_lights", "holi_colours", "rain", "marigold"] as const;
export type Dressing = (typeof DRESSINGS)[number];

export interface LocationSpec {
  name: string;
  template: LocationTemplate;
  palette?: Record<string, string>; // overrides of the template's named colours
  variant?: number; // small layout variations, deterministic
  image?: string; // a painted backdrop (data: URI or URL): replaces the drawn template; characters stand on it
  floor?: number; // with image: where the feet stand, 0..1 down the frame (default 0.87)
  extras?: Extra[]; // with image: background people
}

export const SHOTS = ["wide", "two_shot", "medium", "closeup", "reaction"] as const;
export type ShotType = (typeof SHOTS)[number];
export const CAMERA_MOVES = ["none", "push_in", "pull_out", "pan_left", "pan_right", "shake"] as const;
export type CameraMove = (typeof CAMERA_MOVES)[number];
export const CROWD_REACTIONS = ["idle", "shocked", "bow"] as const;
export type CrowdReaction = (typeof CROWD_REACTIONS)[number];

/** A background extra on a painted set: drawn pictures (stand, and optionally shocked / bow, or walk1+walk2 for a
 * passer-by), where they stand (x 0..1 across the world), how far back (depth 0..1: higher and smaller). */
export interface Extra {
  sprites: Partial<Record<"stand" | "shocked" | "bow" | "walk1" | "walk2", Sprite>>;
  x: number;
  depth?: number;
  facing?: "left" | "right";
  speed?: number; // a passer-by: share of the world width walked per second (direction = facing)
}

export const TRANSITIONS = ["cut", "fade", "dip_to_black", "wipe"] as const;
export type Transition = (typeof TRANSITIONS)[number];

export interface CastEntry {
  char: string;
  x: number; // 0..1 across the location
  facing: "left" | "right";
  pose?: Pose;
  expression?: Expression;
  enter?: "left" | "right"; // walks in from off-stage (at t=0, or at enter_at)
  enter_at?: number; // ms: stays off-stage until then
}

export interface PropPlacement {
  asset: string;
  x: number;
  y?: number; // 0..1 down the frame; default: on the floor
  held_by?: string; // a character id: the prop follows that character's front hand
  scale?: number;
}

export type TimelineEvent =
  | { t: number; camera: { shot: ShotType; target?: string; move?: CameraMove; duration?: number } }
  | {
      t: number;
      line: string;
      speaker: string;
      pose?: Pose;
      expression?: Expression;
      look_at?: string;
    }
  | { t: number; pose: { char: string; pose: Pose; expression?: Expression } }
  | { t: number; move: { char: string; to_x: number; walk?: boolean; duration: number } }
  | { t: number; face: { char: string; facing: "left" | "right" } }
  | { t: number; sfx: string }
  | { t: number; transition: Transition; duration?: number }
  | { t: number; crowd: CrowdReaction };

export interface Scene {
  scene_id: string;
  location: { asset: string; time: TimeOfDay; dressing?: Dressing[] };
  duration_ms: number;
  cast: CastEntry[];
  props?: PropPlacement[];
  timeline: TimelineEvent[];
}

/** A voice line as the player needs it: when it plays and its loudness envelope (one value per 40 ms, 0..1). */
export interface LineAudio {
  start_ms: number;
  duration_ms: number;
  env: number[];
}

export interface SceneAssets {
  characters: Record<string, CharacterTraits>;
  locations: Record<string, LocationSpec>;
  lines: Record<string, LineAudio>;
  subtitles?: Record<string, string>; // line id -> text shown in the subtitle safe zone
}

export const ENV_STEP_MS = 40;
