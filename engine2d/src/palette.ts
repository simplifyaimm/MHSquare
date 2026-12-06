// The locked storybook style: flat colours, one shadow tone, no gradients. Every asset draws from these.

export const SKIN_TONES: Record<string, string> = {
  fair: "#f3cfa9",
  wheat: "#e2b48a",
  medium: "#c98f62",
  tan: "#a9714a",
  deep: "#7d4f33",
};

export const HAIR_COLOURS: Record<string, string> = {
  black: "#1f1613",
  dark_brown: "#3a2518",
  brown: "#5a3720",
  grey: "#9a9590",
  white: "#e8e4dc",
  henna: "#7a2f1c",
};

/** Cloth colours that read well on screen and on each other. */
export const CLOTH: Record<string, string> = {
  maroon: "#8c1c2b",
  red: "#c7362f",
  saffron: "#e8833a",
  marigold: "#f2a72e",
  mustard: "#d1a032",
  leaf: "#4e8f3a",
  bottle: "#1f5e45",
  teal: "#1f8a8a",
  peacock: "#1d5f8a",
  royal: "#2f4fa3",
  navy: "#1f2f55",
  lavender: "#8f7cc0",
  pink: "#df6f9a",
  rani: "#c2307a",
  cream: "#f1e6cf",
  white: "#f6f3ec",
  khaki: "#b39b6b",
  brown: "#7a5236",
  grey: "#7d838c",
  charcoal: "#33363d",
  black: "#1c1c20",
  sky: "#8ec5e6",
  mint: "#9fd4b6",
  peach: "#f2b48f",
};

export const INK = "#2a1d18"; // the one outline / line-art colour
export const LIPS = "#9e4a43";
export const MOUTH_IN = "#5e1f1d";
export const TONGUE = "#d9746b";
export const TEETH = "#fbf6ee";
export const EYE_WHITE = "#fdfaf4";
export const IRIS = "#3b2416";
export const BLUSH = "#e98c7a";
export const TEAR = "#8fd0f0";
export const BINDI = "#c8202f";

/** Darken (amount < 0) or lighten (amount > 0) a hex colour: the single shadow / highlight tone of the style. */
export function shade(hex: string, amount: number): string {
  const n = parseInt(hex.slice(1), 16);
  let r = (n >> 16) & 255,
    g = (n >> 8) & 255,
    b = n & 255;
  if (amount < 0) {
    const k = 1 + amount;
    r = Math.round(r * k);
    g = Math.round(g * k);
    b = Math.round(b * k);
  } else {
    r = Math.round(r + (255 - r) * amount);
    g = Math.round(g + (255 - g) * amount);
    b = Math.round(b + (255 - b) * amount);
  }
  return "#" + ((1 << 24) | (r << 16) | (g << 8) | b).toString(16).slice(1);
}

/** Night / evening tint applied over a whole location (multiply-like overlay colour + opacity). */
export const TIME_TINT: Record<string, { color: string; opacity: number }> = {
  morning: { color: "#ffe9c2", opacity: 0.08 },
  noon: { color: "#ffffff", opacity: 0 },
  evening: { color: "#f08a4b", opacity: 0.16 },
  night: { color: "#1a2350", opacity: 0.2 }, // lamp-lit rooms: a light blue cast, not a grey veil
};
