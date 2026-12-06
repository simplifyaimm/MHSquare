// Entry for the browser bundle (global `E2D`) and for the UI (imported as a module).

import type { CharacterTraits, Expression, Pose, Scene, SceneAssets } from "./types.ts";
import { mount } from "./player.ts";

export * from "./types.ts";
export { buildCharacter, metrics } from "./character.ts";
export { buildLocation, LOCATION_TEMPLATES } from "./location.ts";
export { POSES, EXPRESSIONS, POSE_NAMES, EXPRESSION_NAMES, mouthFor } from "./poses.ts";
export { PROPS, PROP_NAMES } from "./props.ts";
export { SKIN_TONES, HAIR_COLOURS, CLOTH } from "./palette.ts";
export { compile, frameAt, mount, sceneSvg } from "./player.ts";

/** A still of one character in a pose and expression on a plain backdrop (Character Builder preview, line-ups). */
export function previewScene(chars: Record<string, CharacterTraits>, opts: { pose?: Pose; expression?: Expression; time?: "morning" | "noon" | "evening" | "night" } = {}): { scene: Scene; assets: SceneAssets } {
  const ids = Object.keys(chars);
  const scene: Scene = {
    scene_id: "preview",
    location: { asset: "preview_room", time: opts.time ?? "noon" },
    duration_ms: 1000,
    cast: ids.map((id, i) => ({ char: id, x: ids.length === 1 ? 0.5 : 0.3 + (0.4 * i) / Math.max(1, ids.length - 1), facing: i < ids.length / 2 ? "right" : "left",
                                pose: opts.pose ?? "stand", expression: opts.expression ?? "neutral" })), // prettier-ignore
    timeline: [{ t: 0, camera: { shot: "wide" } }],
  };
  return { scene, assets: { characters: chars, locations: { preview_room: { name: "preview", template: "living_room" } }, lines: {} } };
}

/** Mount a scene into a page element: used by the renderer page (window.__scene) and the UI. */
export function play(root: HTMLElement, scene: Scene, assets: SceneAssets, width: number, height: number, subtitles = false, fadeInMs = 0) {
  return mount(root, scene, assets, { width, height, subtitles, fadeInMs });
}
