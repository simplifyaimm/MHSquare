// Props: small flat SVGs. Origin = where they rest (bottom centre) — for a held prop, the grip point.
// The LLM may only reference props in this library; anything else goes on the "props to create" list.

const r1 = (v: number) => Math.round(v * 10) / 10;
const rect = (x: number, y: number, w: number, h: number, fill: string, extra = "") =>
  `<rect x="${r1(x)}" y="${r1(y)}" width="${r1(w)}" height="${r1(h)}" fill="${fill}"${extra}/>`;
const P = (d: string, fill: string, extra = "") => `<path d="${d}" fill="${fill}"${extra}/>`;
const circle = (x: number, y: number, r: number, fill: string) => `<circle cx="${r1(x)}" cy="${r1(y)}" r="${r1(r)}" fill="${fill}"/>`;

export const PROPS: Record<string, string> = {
  chai_cup:
    P("M -18 -34 L 18 -34 L 14 0 L -14 0 Z", "#f1e6cf") + rect(-18, -38, 36, 7, "#c9a24a") + P("M -14 -30 L 14 -30 L 13 -24 L -13 -24 Z", "#a8683a") +
    `<path d="M 18 -26 q 12 2 10 12 q -2 8 -12 6" fill="none" stroke="#f1e6cf" stroke-width="5"/>`,
  kettle:
    P("M -40 0 Q -48 -50 -20 -64 L 20 -64 Q 48 -50 40 0 Z", "#b9c1c9") + rect(-12, -74, 24, 12, "#7d838c") +
    `<path d="M 40 -40 Q 70 -50 72 -70" fill="none" stroke="#b9c1c9" stroke-width="9" stroke-linecap="round"/><path d="M -36 -54 Q -60 -40 -40 -14" fill="none" stroke="#3a2a22" stroke-width="7"/>`,
  phone: rect(-14, -50, 28, 52, "#1f2f55", ' rx="6"') + rect(-11, -46, 22, 40, "#8ec5e6", ' rx="3"'),
  letter: rect(-30, -40, 60, 40, "#f6f3ec") + P("M -30 -40 L 0 -16 L 30 -40", "none", ' stroke="#c9b48a" stroke-width="3"') + circle(0, -18, 6, "#c7362f"),
  money:
    rect(-34, -22, 68, 22, "#7fb07a") + rect(-30, -26, 68, 22, "#8fc48a") + circle(4, -15, 7, "#5f9a5a") + rect(-26, -22, 8, 14, "#5f9a5a"),
  suitcase: rect(-50, -76, 100, 76, "#7a4f2d", ' rx="8"') + rect(-16, -92, 32, 18, "none", ' stroke="#3a2a22" stroke-width="7" rx="5"') + rect(-50, -46, 100, 8, "#5a3720"),
  gift_box:
    rect(-36, -56, 72, 56, "#c2307a") + rect(-6, -56, 12, 56, "#f2d23a") + rect(-40, -66, 80, 14, "#df6f9a") +
    P("M 0 -66 Q -26 -92 -20 -66 Z M 0 -66 Q 26 -92 20 -66 Z", "#f2d23a"),
  plate: `<ellipse cx="0" cy="-8" rx="46" ry="12" fill="#f6f3ec"/><ellipse cx="-14" cy="-14" rx="14" ry="7" fill="#e8b04a"/><ellipse cx="12" cy="-14" rx="12" ry="6" fill="#c7362f"/><ellipse cx="0" cy="-18" rx="10" ry="5" fill="#f1e6cf"/>`,
  tiffin: rect(-24, -72, 48, 72, "#b9c1c9", ' rx="6"') + rect(-24, -50, 48, 4, "#7d838c") + rect(-24, -26, 48, 4, "#7d838c") + `<path d="M -16 -72 Q 0 -100 16 -72" fill="none" stroke="#7d838c" stroke-width="6"/>`,
  diya:
    P("M -22 -14 Q 0 8 22 -14 Z", "#b5532a") + P("M 0 -40 Q 9 -24 0 -14 Q -9 -24 0 -40 Z", "#ffcc33"),
  cake: rect(-46, -60, 92, 60, "#f2b48f") + rect(-46, -64, 92, 14, "#fbf6ee") + rect(-3, -88, 6, 26, "#8ec5e6") + P("M 0 -100 Q 6 -92 0 -88 Q -6 -92 0 -100 Z", "#ffcc33"),
  chair:
    rect(-44, -100, 88, 14, "#7a4f2d") + rect(-40, -200, 10, 110, "#6b4426") + rect(30, -200, 10, 110, "#6b4426") + rect(-40, -200, 80, 14, "#7a4f2d") +
    rect(-40, -88, 10, 88, "#6b4426") + rect(30, -88, 10, 88, "#6b4426"),
  stool: rect(-40, -64, 80, 14, "#7a4f2d") + rect(-34, -50, 10, 50, "#6b4426") + rect(24, -50, 10, 50, "#6b4426"),
  charpai:
    rect(-150, -84, 300, 16, "#8a5a32") + P("M -144 -68 L 144 -68 L 144 -60 L -144 -60 Z", "#c9b48a") + rect(-150, -84, 14, 84, "#6b4426") + rect(136, -84, 14, 84, "#6b4426") +
    Array.from({ length: 9 }, (_, i) => `<line x1="${-130 + i * 32}" y1="-82" x2="${-118 + i * 32}" y2="-62" stroke="#a8875a" stroke-width="3"/>`).join(""),
  bicycle:
    `<g fill="none" stroke="#2a2a2a" stroke-width="6"><circle cx="-60" cy="-42" r="40"/><circle cx="64" cy="-42" r="40"/><path d="M -60 -42 L -10 -110 L 50 -110 L 64 -42 M -10 -110 L 6 -42 L -60 -42 M 6 -42 L 50 -110"/></g>` +
    rect(-24, -124, 34, 8, "#3a2a22") + rect(44, -128, 22, 6, "#3a2a22"),
  flowers:
    `<path d="M 0 0 L -10 -60 M 0 0 L 0 -66 M 0 0 L 12 -58" stroke="#3f8a3a" stroke-width="4"/>` + circle(-10, -64, 10, "#e8833a") + circle(0, -70, 11, "#c2307a") + circle(12, -62, 10, "#f2d23a"),
};

export const PROP_NAMES = Object.keys(PROPS);
