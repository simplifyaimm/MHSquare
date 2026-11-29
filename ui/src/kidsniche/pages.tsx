import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Check, ChevronLeft, Lock, Plus, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import {
  STAGES,
  STAGE_LABEL,
  useEpisode,
  useEpisodeCost,
  useEpisodes,
  useKidsMutations,
  useSeries,
  useSeriesList,
  type Character,
  type Episode,
  type SeriesFull,
  type Stage,
  type StageState,
} from "./api";

const area =
  "w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm focus:border-accent focus:outline-none";
const ROLE_LABEL: Record<Character["role"], string> = {
  lead_sister: "Lead · older sister",
  lead_brother: "Lead · younger brother",
  supporting: "Supporting",
  narrator: "Narrator",
};

const usd = (v: number) => `$${v.toFixed(2)}`;

/** The one series this studio works on (the first one); offers to create it when there is none. */
function useCurrentSeries() {
  const list = useSeriesList();
  const id = list.data?.[0]?.id;
  const full = useSeries(id);
  return { list, series: full.data, loading: list.isLoading || (!!id && full.isLoading) };
}

function StatusPill({ s }: { s: StageState["status"] }) {
  const tone: Record<StageState["status"], string> = {
    locked: "bg-surface-2 text-muted",
    ready: "bg-accent/15 text-accent",
    running: "bg-accent-2/15 text-accent-2",
    review: "bg-warning/15 text-warning",
    approved: "bg-success/15 text-success",
    failed: "bg-danger/15 text-danger",
    paused: "bg-warning/15 text-warning",
  };
  return <span className={cn("rounded-full px-2 py-0.5 text-xs", tone[s])}>{s}</span>;
}

// ---------------------------------------------------------------- home: series + episodes
export function KidsHomePage() {
  const { list, series, loading } = useCurrentSeries();
  if (loading) return <p className="text-muted">Loading…</p>;
  if (list.error) return <p className="text-danger">{list.error.message}</p>;
  if (!series) return <NewSeriesCard />;
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">{series.name}</h1>
        <span className="rounded-full bg-surface-2 px-2.5 py-0.5 text-xs text-muted">
          ages {series.age_band} · {series.languages.join(" + ").toUpperCase()} · bible v{series.version}
        </span>
        <Link to="/kids/bible" className="ml-auto">
          <Button variant="ghost">Series Bible</Button>
        </Link>
      </div>
      <BibleReadiness series={series} />
      <EpisodeList series={series} />
    </div>
  );
}

function NewSeriesCard() {
  const { createSeries } = useKidsMutations();
  const [name, setName] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) createSeries.mutate({ name: name.trim() });
  };
  return (
    <Card className="mx-auto max-w-xl">
      <CardHeader>
        <CardTitle>Start the kids series</CardTitle>
        <p className="text-sm text-muted">
          One series, two recurring leads (an older sister and a younger brother), every episode in English
          and Hindi.
        </p>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="flex flex-col gap-3">
          <Label htmlFor="series-name">Series name</Label>
          <Input
            id="series-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Little Explorers"
          />
          {createSeries.error && <p className="text-sm text-danger">{createSeries.error.message}</p>}
          <Button type="submit" disabled={!name.trim() || createSeries.isPending}>
            Create series
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function BibleReadiness({ series }: { series: SeriesFull }) {
  const leads = series.characters.filter((c) => c.role === "lead_sister" || c.role === "lead_brother");
  const todo = [
    !series.style_prompt && "lock the art style",
    ...leads.filter((c) => !c.locked).map((c) => `design and lock ${c.name_en}`),
    ...series.characters
      .filter((c) => c.role !== "supporting")
      .flatMap((c) =>
        series.languages
          .filter((l) => !c.voices[l]?.voice)
          .map((l) => `cast ${c.name_en} (${l.toUpperCase()})`),
      ),
  ].filter(Boolean) as string[];
  if (!todo.length) return null;
  return (
    <Card className="border-warning/40">
      <CardContent className="flex flex-col gap-2 text-sm">
        <span className="font-medium text-warning">Series Bible to finish before the first episode</span>
        <ul className="list-inside list-disc text-muted">
          {todo.slice(0, 8).map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
        <Link to="/kids/bible" className="self-start">
          <Button variant="ghost">Open the Series Bible</Button>
        </Link>
      </CardContent>
    </Card>
  );
}

function EpisodeList({ series }: { series: SeriesFull }) {
  const { data, isLoading } = useEpisodes(series.id);
  const { createEpisode } = useKidsMutations();
  const [topic, setTopic] = useState("");
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-2">
        <h2 className="text-lg font-semibold">Episodes</h2>
        <form
          className="ml-auto flex w-full gap-2 sm:w-auto"
          onSubmit={(e) => {
            e.preventDefault();
            createEpisode.mutate({ seriesId: series.id, topic }, { onSuccess: () => setTopic("") });
          }}
        >
          <Input
            aria-label="Episode topic"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="Topic (optional: empty = suggest ideas)"
            className="sm:w-80"
          />
          <Button type="submit" disabled={createEpisode.isPending}>
            <Plus size={16} /> New episode
          </Button>
        </form>
      </div>
      {isLoading && <p className="text-muted">Loading…</p>}
      {data?.length === 0 && <p className="text-sm text-muted">No episodes yet.</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        {data?.map((ep) => (
          <EpisodeCard key={ep.id} ep={ep} />
        ))}
      </div>
    </section>
  );
}

function EpisodeCard({ ep }: { ep: Episode }) {
  const done = STAGES.filter((s) => ep.stages[s]?.status === "approved").length;
  return (
    <Link to={`/kids/episodes/${ep.id}`} className="group">
      <Card className="h-full transition-colors group-hover:border-accent/50">
        <CardContent className="flex flex-col gap-2">
          <div className="flex items-start justify-between gap-2">
            <h3 className="font-medium">
              <span className="text-muted">#{ep.number}</span> {ep.title_en || ep.topic || "Untitled episode"}
            </h3>
            <StatusPill s={ep.stages[ep.stage]?.status ?? "locked"} />
          </div>
          {ep.title_hi && <p className="text-sm text-muted">{ep.title_hi}</p>}
          <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
            <div className="h-full bg-accent" style={{ width: `${(done / STAGES.length) * 100}%` }} />
          </div>
          <div className="flex justify-between font-mono text-xs text-muted">
            <span>{STAGE_LABEL[ep.stage]}</span>
            <span>
              {usd(ep.cost_usd)} / {usd(ep.budget_usd)}
            </span>
          </div>
        </CardContent>
      </Card>
    </Link>
  );
}

// ---------------------------------------------------------------- series bible
export function KidsBiblePage() {
  const { series, loading } = useCurrentSeries();
  if (loading) return <p className="text-muted">Loading…</p>;
  if (!series) return <NewSeriesCard />;
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6">
      <Link to="/kids" className="inline-flex items-center gap-1 text-sm text-muted hover:text-text">
        <ChevronLeft size={16} /> Episodes
      </Link>
      <h1 className="text-2xl font-semibold tracking-tight">Series Bible · v{series.version}</h1>
      <StyleCard key={`${series.version}-${series.updated_at}`} series={series} />
      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Cast</h2>
        <div className="grid gap-3 md:grid-cols-2">
          {series.characters.map((c) => (
            <CharacterCard
              key={`${c.id}-${c.name_en}-${c.name_hi}-${c.visual_descriptor}-${c.speech_style}`}
              c={c}
              languages={series.languages}
            />
          ))}
        </div>
        <AddCharacter seriesId={series.id} />
      </section>
    </div>
  );
}

function StyleCard({ series }: { series: SeriesFull }) {
  const { patchSeries } = useKidsMutations();
  const [f, setF] = useState({
    art_style: series.art_style,
    style_prompt: series.style_prompt,
    negative_prompt: series.negative_prompt,
    music_mood: series.music_mood,
    budget_usd: series.budget_usd,
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Art style (locked block, reused verbatim in every scene)</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {(
          [
            ["art_style", "Art style, in your words"],
            ["style_prompt", "Style prompt block"],
            ["negative_prompt", "Never draw (negative block)"],
          ] as const
        ).map(([k, label]) => (
          <label key={k} className="flex flex-col gap-1 text-sm">
            <span className="font-medium">{label}</span>
            <textarea
              rows={3}
              className={area}
              value={f[k]}
              onChange={(e) => setF({ ...f, [k]: e.target.value })}
            />
          </label>
        ))}
        <div className="flex flex-wrap gap-3">
          <label className="flex flex-col gap-1 text-sm">
            <span className="font-medium">Music mood</span>
            <Input value={f.music_mood} onChange={(e) => setF({ ...f, music_mood: e.target.value })} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="font-medium">Budget per episode (USD)</span>
            <Input
              type="number"
              min={0}
              step={0.5}
              value={f.budget_usd}
              onChange={(e) => setF({ ...f, budget_usd: Number(e.target.value) })}
            />
          </label>
        </div>
        {patchSeries.error && <p className="text-sm text-danger">{patchSeries.error.message}</p>}
        <Button
          className="self-start"
          onClick={() => patchSeries.mutate({ id: series.id, ...f })}
          disabled={patchSeries.isPending}
        >
          Save (new bible version)
        </Button>
      </CardContent>
    </Card>
  );
}

function CharacterCard({ c, languages }: { c: Character; languages: string[] }) {
  const { patchCharacter, deleteCharacter } = useKidsMutations();
  const [f, setF] = useState({
    name_en: c.name_en,
    name_hi: c.name_hi,
    visual_descriptor: c.visual_descriptor,
    speech_style: c.speech_style,
  });
  const removable = c.role === "supporting";
  return (
    <Card>
      <CardContent className="flex flex-col gap-2">
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted">{ROLE_LABEL[c.role]}</span>
          {c.locked && (
            <span className="inline-flex items-center gap-1 rounded-full bg-success/15 px-2 py-0.5 text-xs text-success">
              <Lock size={12} /> locked
            </span>
          )}
          <span className="ml-auto font-mono text-xs text-muted">{c.slug}</span>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <Input
            aria-label="Name (English)"
            value={f.name_en}
            onChange={(e) => setF({ ...f, name_en: e.target.value })}
          />
          <Input
            aria-label="Name (Hindi)"
            value={f.name_hi}
            placeholder="हिंदी नाम"
            onChange={(e) => setF({ ...f, name_hi: e.target.value })}
          />
        </div>
        {c.role !== "narrator" && (
          <textarea
            rows={3}
            className={area}
            disabled={c.locked}
            placeholder="How they look (one paragraph, used in every scene)"
            value={f.visual_descriptor}
            onChange={(e) => setF({ ...f, visual_descriptor: e.target.value })}
          />
        )}
        <textarea
          rows={2}
          className={area}
          placeholder="How they speak"
          value={f.speech_style}
          onChange={(e) => setF({ ...f, speech_style: e.target.value })}
        />
        <div className="flex flex-wrap gap-1.5 text-xs">
          {languages.map((l) => (
            <span
              key={l}
              className={cn(
                "rounded px-1.5 py-0.5",
                c.voices[l]?.voice ? "bg-success/15 text-success" : "bg-surface-2 text-muted",
              )}
            >
              voice {l.toUpperCase()}: {c.voices[l]?.voice ?? "not cast"}
            </span>
          ))}
          {c.role !== "narrator" && (
            <span
              className={cn(
                "rounded px-1.5 py-0.5",
                c.has_rig ? "bg-success/15 text-success" : "bg-surface-2 text-muted",
              )}
            >
              look: {c.has_rig ? "designed" : "not designed"}
            </span>
          )}
        </div>
        <div className="flex gap-2">
          <Button
            variant="ghost"
            onClick={() =>
              patchCharacter.mutate({
                id: c.id,
                ...(c.locked ? { name_en: f.name_en, name_hi: f.name_hi, speech_style: f.speech_style } : f),
              })
            }
            disabled={patchCharacter.isPending}
          >
            Save
          </Button>
          {removable && (
            <Button
              variant="ghost"
              className="ml-auto text-danger"
              onClick={() => deleteCharacter.mutate(c.id)}
            >
              Remove
            </Button>
          )}
        </div>
        {patchCharacter.error && <p className="text-sm text-danger">{patchCharacter.error.message}</p>}
      </CardContent>
    </Card>
  );
}

function AddCharacter({ seriesId }: { seriesId: string }) {
  const { addCharacter } = useKidsMutations();
  const [name, setName] = useState("");
  return (
    <form
      className="flex gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim())
          addCharacter.mutate({ seriesId, name_en: name.trim() }, { onSuccess: () => setName("") });
      }}
    >
      <Input
        aria-label="New supporting character"
        value={name}
        onChange={(e) => setName(e.target.value)}
        placeholder="Add a supporting character (e.g. Dadi)"
      />
      <Button type="submit" variant="ghost" disabled={!name.trim()}>
        <Plus size={16} /> Add
      </Button>
    </form>
  );
}

// ---------------------------------------------------------------- episode workspace
export function KidsWorkspacePage() {
  const { id } = useParams();
  const { data: ep, error } = useEpisode(id);
  const { data: cost } = useEpisodeCost(id);
  const { approve, reopen } = useKidsMutations();
  const [open, setOpen] = useState<Stage | null>(null);
  const [lang, setLang] = useState<"en" | "hi">("en");
  if (error) return <p className="text-danger">{error.message}</p>;
  if (!ep) return <p className="text-muted">Loading…</p>;
  const stage = open ?? ep.stage;
  const st = ep.stages[stage];
  const voiceDone = ep.stages.voice?.status === "approved";
  const spent = cost?.spent_usd ?? ep.cost_usd;
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4">
      <Link to="/kids" className="inline-flex items-center gap-1 text-sm text-muted hover:text-text">
        <ChevronLeft size={16} /> Episodes
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold tracking-tight">
          #{ep.number} {ep.title_en || ep.topic || "Untitled episode"}
        </h1>
        <div
          className="ml-auto inline-flex rounded-lg border border-border p-0.5 text-xs"
          role="group"
          aria-label="Language"
        >
          {(["en", "hi"] as const).map((l) => (
            <button
              key={l}
              disabled={!voiceDone}
              title={voiceDone ? "" : "Available after the Voice stage"}
              onClick={() => setLang(l)}
              className={cn(
                "rounded-md px-2.5 py-1 disabled:opacity-40",
                lang === l && "bg-surface-2 text-text",
              )}
            >
              {l.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      {/* cost bar */}
      <div className="flex flex-col gap-1">
        <div className="h-2 overflow-hidden rounded-full bg-surface-2">
          <div
            className={cn("h-full", spent > ep.budget_usd ? "bg-danger" : "bg-accent")}
            style={{ width: `${Math.min(100, (spent / Math.max(ep.budget_usd, 0.01)) * 100)}%` }}
          />
        </div>
        <div className="flex justify-between font-mono text-xs text-muted">
          <span>spent {usd(spent)}</span>
          <span>next stage: estimate shown when it runs</span>
          <span>left {usd(ep.budget_usd - spent)}</span>
        </div>
      </div>
      {ep.paused && (
        <p className="rounded-lg bg-warning/15 px-3 py-2 text-sm text-warning">Paused: {ep.paused}</p>
      )}

      {/* stepper */}
      <ol className="flex gap-1.5 overflow-x-auto pb-1">
        {STAGES.map((s, i) => {
          const status = ep.stages[s]?.status ?? "locked";
          return (
            <li key={s}>
              <button
                onClick={() => setOpen(s)}
                disabled={status === "locked"}
                className={cn(
                  "flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-border px-2.5 py-1.5 text-xs disabled:opacity-40",
                  s === stage && "border-accent text-text",
                  status === "approved" && "text-success",
                )}
              >
                {status === "approved" ? (
                  <Check size={12} />
                ) : status === "locked" ? (
                  <Lock size={12} />
                ) : (
                  <span className="font-mono">{i + 1}</span>
                )}
                {STAGE_LABEL[s]}
              </button>
            </li>
          );
        })}
      </ol>

      <Card>
        <CardHeader className="flex-row items-center gap-2">
          <CardTitle>{STAGE_LABEL[stage]}</CardTitle>
          <StatusPill s={st?.status ?? "locked"} />
          {st?.stale && <span className="text-xs text-warning">earlier stage changed — re-run</span>}
        </CardHeader>
        <CardContent className="flex flex-col gap-3 text-sm">
          {st?.error && <p className="text-danger">{st.error}</p>}
          <p className="text-muted">
            This stage's tools arrive in a later build phase (see docs/kids-studio-plan.md).
          </p>
          <div className="flex gap-2">
            {st?.status === "review" && (
              <Button onClick={() => approve.mutate({ id: ep.id, stage })} disabled={approve.isPending}>
                <Check size={16} /> Approve
              </Button>
            )}
            {st?.status === "approved" && (
              <Button
                variant="ghost"
                onClick={() => reopen.mutate({ id: ep.id, stage })}
                disabled={reopen.isPending}
              >
                <RotateCcw size={16} /> Re-open for edits
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
