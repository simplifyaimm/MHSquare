import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** Kids Studio (backend: app/kidsniche). Separate from the Tech flow's hooks. */

export const STAGES = [
  "idea",
  "outline",
  "script",
  "shots",
  "scenes",
  "voice",
  "motion",
  "audio",
  "assembly",
  "packaging",
] as const;
export type Stage = (typeof STAGES)[number];

export const STAGE_LABEL: Record<Stage, string> = {
  idea: "Idea & lesson",
  outline: "Story outline",
  script: "Script EN + HI",
  shots: "Shot list",
  scenes: "Scenes",
  voice: "Voice",
  motion: "Motion",
  audio: "Music & SFX",
  assembly: "Assembly",
  packaging: "Packaging",
};

export type StageState = {
  status: "locked" | "ready" | "running" | "review" | "approved" | "failed" | "paused";
  approved_at?: string;
  error?: string;
  stale?: boolean;
};

export type Series = {
  id: string;
  name: string;
  age_band: string;
  art_style: string;
  style_prompt: string;
  negative_prompt: string;
  music_mood: string;
  languages: string[];
  version: number;
  budget_usd: number;
  updated_at: string | null;
};

export type Character = {
  id: string;
  slug: string;
  name_en: string;
  name_hi: string;
  role: "lead_sister" | "lead_brother" | "supporting" | "narrator";
  age: number | null;
  traits: string[];
  speech_style: string;
  catchphrases: string[];
  visual_descriptor: string;
  outfits: string[];
  has_rig: boolean;
  voices: Record<string, { voice?: string }>;
  recurring: boolean;
  locked: boolean;
};

export type SeriesFull = Series & { characters: Character[]; themes: string[] };

/** story: one story with a lesson; habits: Good Habit vs Bad Habit split-screen rounds. */
export type EpisodeFormat = "story" | "habits";

export type Episode = {
  id: string;
  series_id: string;
  number: number;
  title_en: string;
  title_hi: string;
  topic: string;
  format: EpisodeFormat;
  objective: string;
  theme: string | null;
  stage: Stage;
  stages: Record<Stage, StageState>;
  budget_usd: number;
  cost_usd: number;
  paused: string | null;
  updated_at: string | null;
  counts?: { shots: number; lines: number };
};

export type EpisodeCost = {
  spent_usd: number;
  budget_usd: number;
  remaining_usd: number;
  by: { stage: string; provider_type: string; cost_usd: number }[];
};

const json = (body: unknown) => ({ body: JSON.stringify(body) });

export function useSeriesList() {
  return useQuery({ queryKey: ["kids", "series"], queryFn: () => api<Series[]>("/kids/series") });
}

export function useSeries(id: string | undefined) {
  return useQuery({
    queryKey: ["kids", "series", id],
    queryFn: () => api<SeriesFull>(`/kids/series/${id}`),
    enabled: !!id,
  });
}

export function useEpisodes(seriesId: string | undefined) {
  return useQuery({
    queryKey: ["kids", "episodes", seriesId],
    queryFn: () => api<Episode[]>(`/kids/series/${seriesId}/episodes`),
    enabled: !!seriesId,
  });
}

export function useEpisode(id: string | undefined) {
  return useQuery({
    queryKey: ["kids", "episode", id],
    queryFn: () => api<Episode>(`/kids/episodes/${id}`),
    enabled: !!id,
    refetchInterval: (q) =>
      q.state.data && Object.values(q.state.data.stages).some((s) => s.status === "running") ? 3000 : false,
  });
}

export function useEpisodeCost(id: string | undefined) {
  return useQuery({
    queryKey: ["kids", "cost", id],
    queryFn: () => api<EpisodeCost>(`/kids/episodes/${id}/cost`),
    enabled: !!id,
  });
}

export function useKidsMutations() {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["kids"] });
  return {
    createSeries: useMutation({
      mutationFn: (body: { name: string }) => api<Series>("/kids/series", { method: "POST", ...json(body) }),
      onSuccess: refresh,
    }),
    patchSeries: useMutation({
      mutationFn: ({ id, ...body }: Partial<Series> & { id: string }) =>
        api<Series>(`/kids/series/${id}`, { method: "PATCH", ...json(body) }),
      onSuccess: refresh,
    }),
    addCharacter: useMutation({
      mutationFn: ({ seriesId, ...body }: { seriesId: string; name_en: string }) =>
        api<Character>(`/kids/series/${seriesId}/characters`, { method: "POST", ...json(body) }),
      onSuccess: refresh,
    }),
    patchCharacter: useMutation({
      mutationFn: ({ id, ...body }: Partial<Character> & { id: string }) =>
        api<Character>(`/kids/characters/${id}`, { method: "PATCH", ...json(body) }),
      onSuccess: refresh,
    }),
    deleteCharacter: useMutation({
      mutationFn: (id: string) => api(`/kids/characters/${id}`, { method: "DELETE" }),
      onSuccess: refresh,
    }),
    createEpisode: useMutation({
      mutationFn: ({ seriesId, topic, format }: { seriesId: string; topic: string; format: EpisodeFormat }) =>
        api<Episode>(`/kids/series/${seriesId}/episodes`, { method: "POST", ...json({ topic, format }) }),
      onSuccess: refresh,
    }),
    deleteEpisode: useMutation({
      mutationFn: (id: string) => api(`/kids/episodes/${id}`, { method: "DELETE" }),
      onSuccess: refresh,
    }),
    approve: useMutation({
      mutationFn: ({ id, stage }: { id: string; stage: Stage }) =>
        api<Episode>(`/kids/episodes/${id}/stages/${stage}/approve`, { method: "POST" }),
      onSuccess: refresh,
    }),
    reopen: useMutation({
      mutationFn: ({ id, stage }: { id: string; stage: Stage }) =>
        api<Episode>(`/kids/episodes/${id}/stages/${stage}/reopen`, { method: "POST" }),
      onSuccess: refresh,
    }),
  };
}

// ---------------------------------------------------------------- pipeline (stage outputs + items)
export type Idea = {
  title_en: string;
  title_hi: string;
  lesson: string;
  theme: string;
  setting: string;
  cast: string[];
  hook: string;
  why_views?: string;
  similarity?: number;
  similar_to?: number | null;
};
export type Line = {
  id: string;
  order: number;
  scene: number;
  shot_id: string | null;
  speaker: string;
  delivery: string;
  en: string;
  hi: string;
  needs_sync: "en" | "hi" | null;
  audio: Record<string, { ms: number; url: string | null }>;
};
export type Shot = {
  id: string;
  order: number;
  scene_id: string;
  type: "motion" | "still_pan" | "still";
  camera: string;
  characters: string[];
  picture_prompt: string;
  motion: string;
  location: string;
  duration_ms: number;
  status: string;
  error: string | null;
  regen_count: number;
  cost_usd: number;
  picture: string | null;
  clip: string | null;
  /** full frame; split = GOOD (this shot) left, BAD (`bad`) right; card = rendered round title */
  layout: "full" | "split" | "card";
  card: { en: string; hi: string } | null;
  bad: { picture_prompt: string; characters: string[]; picture: string | null; clip: string | null } | null;
};
export type Scene = {
  id: string;
  order: number;
  act: string;
  location: string;
  time_of_day: string;
  mood: string;
  summary: string;
  characters: string[];
};
export type Render = {
  language: "en" | "hi";
  duration_ms: number;
  title: string;
  titles: string[];
  description: string;
  tags: string[];
  chapters: { t: number; scene_id: string }[];
  made_for_kids: boolean;
  video: string | null;
  download: string | null;
  srt: string | null;
  thumb: string | null;
  thumb_download: string | null;
  audio: string | null;
};
export type ShortItem = {
  n: number;
  title_en: string;
  title_hi: string;
  start: number;
  end: number;
  files: Record<string, string | null>;
  downloads: Record<string, string | null>;
};
export type EpisodeDetail = Episode & {
  outputs: Record<Stage, Record<string, unknown> | null>;
  scenes: Scene[];
  lines: Line[];
  shots: Shot[];
  renders: Render[];
  shorts: { status: string | null; error: string | null; items: ShortItem[] };
  thumbs: {
    status: string | null;
    error: string | null;
    chosen: number | null;
    options: {
      idea: string;
      text_en: string;
      text_hi: string;
      en: string | null;
      hi: string | null;
      en_download: string | null;
      hi_download: string | null;
    }[];
  };
};

export function useEpisodeDetail(id: string | undefined) {
  return useQuery({
    queryKey: ["kids", "detail", id],
    queryFn: () => api<EpisodeDetail>(`/kids/episodes/${id}/detail`),
    enabled: !!id,
    refetchInterval: (q) => {
      const d = q.state.data;
      return d &&
        (Object.values(d.stages).some((s) => s.status === "running") ||
          d.shorts.status === "running" ||
          d.thumbs?.status === "running")
        ? 4000
        : false;
    },
  });
}

export function usePipelineMutations(episodeId: string) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["kids"] });
  return {
    run: useMutation({
      mutationFn: (b: { stage: Stage; redo?: boolean; only?: string[]; override_budget?: boolean }) =>
        api<{ estimate_usd: number }>(`/kids/episodes/${episodeId}/stages/${b.stage}/run`, {
          method: "POST",
          body: JSON.stringify({
            redo: !!b.redo,
            only: b.only ?? null,
            override_budget: !!b.override_budget,
          }),
        }),
      onSuccess: refresh,
    }),
    choose: useMutation({
      mutationFn: (index: number) =>
        api(`/kids/episodes/${episodeId}/idea/choose`, { method: "POST", body: JSON.stringify({ index }) }),
      onSuccess: refresh,
    }),
    patchLine: useMutation({
      mutationFn: ({ id, ...b }: { id: string; en?: string; hi?: string }) =>
        api(`/kids/lines/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
      onSuccess: refresh,
    }),
    patchShot: useMutation({
      mutationFn: ({ id, ...b }: { id: string; type?: string; picture_prompt?: string; motion?: string }) =>
        api(`/kids/shots/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
      onSuccess: refresh,
    }),
    remakeThumbs: useMutation({
      mutationFn: () => api(`/kids/episodes/${episodeId}/thumbnails`, { method: "POST" }),
      onSuccess: refresh,
    }),
    chooseThumb: useMutation({
      mutationFn: (index: number) =>
        api(`/kids/episodes/${episodeId}/thumbnails/choose`, {
          method: "POST",
          body: JSON.stringify({ index }),
        }),
      onSuccess: refresh,
    }),
    shorts: useMutation({
      mutationFn: () => api(`/kids/episodes/${episodeId}/shorts`, { method: "POST" }),
      onSuccess: refresh,
    }),
  };
}
