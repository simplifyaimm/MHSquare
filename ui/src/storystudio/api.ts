import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** Story Studio (backend: app/storystudio). Animated Hindi drama drawn by engine2d, voiced by Sarvam. */

export const STAGES = ["premise", "outline", "screenplay", "voice", "scenes", "final", "publish"] as const;
export type Stage = (typeof STAGES)[number];

export const STAGE_LABEL: Record<Stage, string> = {
  premise: "Premise",
  outline: "Outline",
  screenplay: "Screenplay",
  voice: "Voices",
  scenes: "Scenes & animatic",
  final: "Final video",
  publish: "Publish pack",
};

export type StageState = {
  status: "locked" | "ready" | "running" | "review" | "approved" | "failed" | "paused" | "batched";
  error?: string | null;
  stale?: boolean;
};

export type Voice = {
  provider?: string;
  model: string;
  speaker: string;
  settings?: { pace?: number; pitch?: number; loudness?: number; temperature?: number };
};

export type Traits = {
  name: string;
  age: string;
  gender: string;
  build: string;
  skin: string;
  hair: { style: string; color: string };
  face: Record<string, boolean>;
  outfit: { type: string; color: string; color2: string; border?: string; pattern?: string };
  accessories: string[];
};

export type StoryCharacter = {
  id: string;
  slug: string;
  name: string;
  traits: Traits;
  voice: Voice | Record<string, never>;
  bible: Record<string, unknown>;
  locked: boolean;
  version: number;
};

export type StoryLocation = { id: string; slug: string; name: string; template: string; params: object };

type SchemaProp = { enum?: string[]; properties?: Record<string, SchemaProp>; items?: SchemaProp };

/** The channel's format mix and festival calendar (decision #189). */
export type FestivalAlert = {
  name: string;
  date: string;
  from: string;
  to: string;
  status: "soon" | "due" | "late" | "later";
  planned: boolean;
};
export type FormatPlan = {
  mix: Record<string, number>;
  counts: Record<string, number>;
  window: number;
  suggested: string;
  why: string;
  default: string;
  warnings: Record<string, string>;
  festivals: FestivalAlert[];
};
export type StorySettings = {
  values: {
    "story.format_mix": Record<string, number>;
    "story.default_format": string;
    "story.festivals": { name: string; date: string }[];
    "story.festival_lead_days": number[];
    "story.competitor_titles": string[];
    [k: string]: unknown;
  };
  labels: Record<string, string>;
  keys?: Record<string, boolean>;
  providers?: string[];
  route_stages?: string[];
};

export type ModelRoute = { provider: string; model: string; batch: boolean };

export type BlindTest = {
  id: string;
  story_id: string;
  story_title: string;
  stage: string;
  status: "running" | "done";
  created_at: number;
  picked: string | null;
  kind?: "text" | "pictures";
  shots?: { ref: string; picture: string }[];
  answers: {
    label: string;
    text: string;
    error?: string | null;
    model?: string;
    cost_usd?: number;
    pictures?: (string | null)[];
  }[];
};

/** One planned shot of the shot list (#191). */
export type Shot = {
  k: number;
  lines: string[];
  characters: string[];
  camera: string;
  picture: string;
  hero: boolean;
  subtle?: boolean;
  same_as: number | null;
  flashback?: boolean;
  paints?: number;
  safe_changes?: string[] | null;
  reused?: boolean;
  url: string | null;
  clip_url: string | null;
};
export type CostView = {
  labels: Record<string, string>;
  lines: Record<string, number>;
  previous: { title: string; total: number; lines: Record<string, number> } | null;
};

export function useBlindTests() {
  return useQuery({
    queryKey: ["story", "blind-tests"],
    queryFn: () => api<BlindTest[]>("/story/blind-tests"),
    refetchInterval: (q) =>
      Array.isArray(q.state.data) && q.state.data.some((t) => t.status === "running") ? 4000 : false,
  });
}

export function useBlindTestMutations() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["story", "blind-tests"] });
  return {
    start: useMutation({
      mutationFn: (v: { story_id: string; stage: string }) =>
        api<BlindTest>("/story/blind-tests", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(v),
        }),
      onSuccess: done,
    }),
    pick: useMutation({
      mutationFn: (v: { id: string; label: string }) =>
        api<BlindTest>(`/story/blind-tests/${v.id}/pick`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ label: v.label }),
        }),
      onSuccess: done,
    }),
  };
}

export function useStorySettings() {
  return useQuery({ queryKey: ["story", "settings"], queryFn: () => api<StorySettings>("/story/settings") });
}

export function useSaveStorySettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (values: Partial<StorySettings["values"]>) =>
      api<StorySettings>("/story/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ values }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["story"] }),
  });
}
export type Library = {
  characters: StoryCharacter[];
  locations: StoryLocation[];
  sarvam_configured: boolean;
  voices: { model: string; speaker: string }[];
  survey: Record<string, { f0: number; gender: string }>;
  templates: string[];
  narrator?: Voice;
  formats?: Record<string, string>;
  default_format?: string;
  format_plan?: FormatPlan;
  lengths?: Record<string, number[]>;
  default_length?: Record<string, number>;
  character_schema: {
    properties: Record<string, SchemaProp>;
    "x-palette": {
      skin: Record<string, string>;
      hair: Record<string, string>;
      cloth: Record<string, string>;
    };
  };
};

export type Premise = {
  title?: string;
  title_en?: string;
  genre?: string;
  hook?: string;
  logline: string;
  twist_type?: string;
  ending_type?: string;
  true_identity?: string;
  bullies?: string;
  reveal_device?: string;
  moral?: string;
  cast?: string[];
  custom?: boolean;
  originality?: { ok: boolean; reasons: string[]; closest: string | null; score: number };
};

export type ScreenplayLine = {
  speaker: string;
  text: string;
  emotion: string;
  action: string;
  focus?: string;
};
export const NARRATOR = "narrator";
export type ScreenplayScene = { location: string; time: string; cast: string[]; lines: ScreenplayLine[] };

export type Line = {
  key: string;
  scene: number;
  speaker: string;
  text: string;
  emotion: string;
  action: string;
  status: string;
  error: string | null;
  duration_ms: number;
  url: string | null;
};

export type SceneRow = {
  index: number;
  source: string;
  errors: string[];
  note: string;
  status: string;
  duration_ms: number;
  animatic_url: string | null;
  final_url: string | null;
};

export type StorySummary = {
  id: string;
  title: string;
  target_s: number;
  brief: string;
  stage: Stage;
  stages: Record<Stage, StageState>;
  cost_usd: number;
  budget_usd: number;
  finished: boolean;
  created_at: string | null;
  final_url: string | null;
  animatic_url: string | null;
  format?: string;
  batch?: { provider: string; kind: string; count: number; submitted_at: number; stage: Stage } | null;
};

export type PublishCheck = {
  title: string;
  title_score: number;
  description_score: number;
  checks?: { name: string; ok: boolean; note?: string }[];
  better_titles?: string[];
  description_fixes?: string[];
};

export type Publish = {
  titles: { text: string; ctr: number; why: string }[];
  title: string;
  description: string;
  chapters_text: string;
  tags: string[];
  hashtags: string[];
  thumb: number | null;
  check: PublishCheck | null;
  full_description: string;
  made_for_kids?: boolean | null; // YouTube audience, set per format (a village mystery: not made for kids)
  source?: string | null; // a devotional katha's source, already in the full description
  thumbs: { idea: string; headline: string; sub: string; source: string; url: string; download: string }[];
  shorts: {
    n: number;
    title: string;
    hook: string;
    start: number;
    end: number;
    url: string;
    download: string;
  }[];
};

/** The plot of a dialogue drama (secret, scheme, deadline...) or a village mystery (contradiction, turn...). */
export type Plot = Record<string, unknown> & { secret?: string; scheme?: string; deadline?: string };
export type PlotEdit = {
  secret?: string;
  scheme?: string;
  deadline?: string;
  beats?: Record<number, string>;
};

export type Story = StorySummary & {
  premises: Premise[];
  premise: Premise | Record<string, never>;
  outline: {
    title?: string;
    beats?: { name: string; summary: string; seconds: number; location?: string; kind?: string }[];
    plot?: Plot;
    cast?: { slug: string; name: string; name_hi?: string; role: string; look: string; problem?: string }[];
  };
  screenplay: { title?: string; title_en?: string; scenes?: ScreenplayScene[] };
  costs?: CostView;
  shotlist?: { scene: number; shots: Shot[] }[];
  shotlist_pending?: boolean;
  clips_per_episode?: number;
  subtle_clips?: number;
  judge: {
    scores?: Record<string, number>;
    weak_scenes?: { index: number; why: string }[];
    notes?: string;
    rewrites?: number;
    lint?: { level: "fail" | "warn"; check: string; detail: string; lines: string[] }[];
  };
  meta: { costs?: Record<string, number>; scene_notes?: Record<string, string> };
  lines: Line[];
  scenes: SceneRow[];
  estimates: Record<Stage, number>;
  final_download: string | null;
  srt_url: string | null;
  publish?: Publish | null;
};

const running = (s?: { stages: Record<string, StageState> }) =>
  !!s && Object.values(s.stages ?? {}).some((x) => x?.status === "running");
const batched = (s?: { stages: Record<string, StageState> }) =>
  !!s && Object.values(s.stages ?? {}).some((x) => x?.status === "batched");

export function useLibrary() {
  return useQuery({ queryKey: ["story", "library"], queryFn: () => api<Library>("/story/library") });
}

export function useStories() {
  return useQuery({
    queryKey: ["story", "list"],
    queryFn: () => api<StorySummary[]>("/story/stories"),
    refetchInterval: (q) =>
      q.state.data?.some((s) => running(s)) ? 4000 : q.state.data?.some((s) => batched(s)) ? 60000 : false,
  });
}

export function useStory(id: string | undefined) {
  return useQuery({
    queryKey: ["story", id],
    enabled: !!id,
    queryFn: () => api<Story>(`/story/stories/${id}`),
    refetchInterval: (q) => (running(q.state.data) ? 3000 : batched(q.state.data) ? 60000 : false),
  });
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

function useStoryMutation<V>(fn: (v: V) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: ["story"] }) });
}

export function useStoryMutations(id?: string) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["story"] });
  const m = useStoryMutation;
  return {
    seed: m<void>(() => api("/story/library/seed", json("POST"))),
    saveCharacter: m((c: Omit<StoryCharacter, "id" | "version">) => api("/story/characters", json("PUT", c))),
    deleteCharacter: m((slug: string) => api(`/story/characters/${slug}`, { method: "DELETE" })),
    autoCast: m((force: boolean) => api(`/story/casting/auto?force=${force}`, json("POST"))),
    survey: m<void>(() => api("/story/casting/survey", json("POST"))),
    saveNarrator: m((voice: Voice) => api("/story/narrator", json("PUT", { voice }))),
    create: useMutation({
      mutationFn: (b: {
        title?: string;
        target_s: number;
        brief: string;
        budget_usd: number;
        format?: string;
      }) => api<Story>("/story/stories", json("POST", b)),
      onSuccess: refresh,
    }),
    remove: m((sid: string) => api(`/story/stories/${sid}`, { method: "DELETE" })),
    run: m((v: { stage: Stage; only?: string[] }) =>
      api(`/story/stories/${id}/stages/${v.stage}/run`, json("POST", { only: v.only ?? null })),
    ),
    approve: m((stage: Stage) => api(`/story/stories/${id}/stages/${stage}/approve`, json("POST"))),
    batchNow: m<void>(() => api(`/story/stories/${id}/batch/now`, json("POST"))),
    approveShotlist: m<void>(() => api(`/story/stories/${id}/shotlist/approve`, json("POST"))),
    setClips: m((b: { clips: number; subtle?: number }) =>
      api(`/story/stories/${id}/clips`, json("POST", b)),
    ),
    repaint: useMutation({
      mutationFn: (v: { shots: string[]; note: string }) =>
        api<{ marked: string[]; capped: string[]; cap: number }>(
          `/story/stories/${id}/shots/repaint`,
          json("POST", v),
        ),
      onSuccess: refresh,
    }),
    editOutline: m((v: PlotEdit) => api(`/story/stories/${id}/outline`, json("PUT", v))),
    reopen: m((stage: Stage) => api(`/story/stories/${id}/stages/${stage}/reopen`, json("POST"))),
    choose: m((v: { index?: number; custom?: string }) =>
      api(`/story/stories/${id}/premise`, json("POST", v)),
    ),
    editLine: m((v: { key: string; text: string; emotion?: string; action?: string }) =>
      api(`/story/stories/${id}/lines/${v.key}`, json("PUT", v)),
    ),
    sceneNote: m((v: { index: number; note: string }) =>
      api(`/story/stories/${id}/scenes/${v.index}/redo`, json("POST", { note: v.note })),
    ),
    setBudget: m((budget_usd: number) => api(`/story/stories/${id}/budget`, json("PUT", { budget_usd }))),
    editPublish: m((v: { title?: string; description?: string; tags?: string[]; thumb?: number }) =>
      api(`/story/stories/${id}/publish`, json("PUT", v)),
    ),
    checkPublish: m((v: { title: string; description: string }) =>
      api<PublishCheck>(`/story/stories/${id}/publish/check`, json("POST", v)),
    ),
  };
}

export async function audition(slug: string, voice?: Voice, text = "") {
  return api<{ url: string; cached: boolean; cost_usd: number }>(
    `/story/characters/${slug}/audition`,
    json("POST", { text, voice: voice ?? null }),
  );
}

/** engine2d, loaded once from the backend (the same bundle the renderer uses). */
type E2DGlobal = {
  previewScene: (
    chars: Record<string, Traits>,
    o?: { pose?: string; expression?: string; time?: string },
  ) => {
    scene: object;
    assets: object;
  };
  play: (
    el: HTMLElement,
    scene: object,
    assets: object,
    w: number,
    h: number,
  ) => { seek: (s: number) => void };
};
let loading: Promise<E2DGlobal> | null = null;
export function loadEngine(): Promise<E2DGlobal> {
  const w = window as unknown as { E2D?: E2DGlobal };
  if (w.E2D) return Promise.resolve(w.E2D);
  loading ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "/api/story/engine2d.js";
    s.onload = () => (w.E2D ? resolve(w.E2D) : reject(new Error("engine2d did not load")));
    s.onerror = () => {
      loading = null;
      reject(new Error("engine2d did not load"));
    };
    document.head.appendChild(s);
  });
  return loading;
}
