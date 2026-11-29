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

export type Episode = {
  id: string;
  series_id: string;
  number: number;
  title_en: string;
  title_hi: string;
  topic: string;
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
      mutationFn: ({ seriesId, topic }: { seriesId: string; topic: string }) =>
        api<Episode>(`/kids/series/${seriesId}/episodes`, { method: "POST", ...json({ topic }) }),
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
