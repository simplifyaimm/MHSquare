import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Lock, Plus, Sparkles, Unlock, Users, Volume2 } from "lucide-react";
import { CardDelete } from "@/components/CardDelete";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import {
  STAGES,
  STAGE_LABEL,
  audition,
  loadEngine,
  useLibrary,
  useStories,
  useStoryMutations,
  type Library,
  type StageState,
  type StoryCharacter,
  type StorySummary,
  type Traits,
  type Voice,
} from "./api";
import { BlindTestCard, ModelRoutesCard } from "./models";
import { FestivalAlerts, FormatAdvice, StorySettingsCard } from "./strategy";

const LENGTHS = [30, 60, 180, 720, 900, 960, 1200];
const lengthLabel = (s: number) =>
  s < 60 ? `${s} s sample` : s < 600 ? `${s / 60} min` : `${Math.round(s / 60)} min episode`;

export const usd = (v: number) => `$${v.toFixed(v < 1 ? 3 : 2)}`;
export const select = "h-9 rounded-lg border border-border bg-surface-2 px-2 text-sm";

export function StatusPill({ s }: { s: StageState["status"] }) {
  const tone: Record<StageState["status"], string> = {
    locked: "bg-surface-2 text-muted",
    ready: "bg-accent/15 text-accent",
    running: "bg-accent-2/15 text-accent-2",
    review: "bg-warning/15 text-warning",
    approved: "bg-success/15 text-success",
    failed: "bg-danger/15 text-danger",
    paused: "bg-warning/15 text-warning",
    batched: "bg-accent-2/15 text-accent-2",
  };
  return <span className={cn("rounded-full px-2 py-0.5 text-xs", tone[s])}>{s}</span>;
}

/** A live engine2d still: the same code the renderer draws final frames with. */
export function EnginePreview({
  chars,
  pose = "stand",
  expression = "neutral",
  time = "noon",
  className,
}: {
  chars: Record<string, Traits>;
  pose?: string;
  expression?: string;
  time?: string;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState<string | null>(null);
  const key = JSON.stringify([chars, pose, expression, time]);
  useEffect(() => {
    let live = true;
    loadEngine()
      .then((E) => {
        if (!live || !ref.current) return;
        const { scene, assets } = E.previewScene(chars, { pose, expression, time });
        const m = E.play(ref.current, scene, assets, 960, 540);
        m.seek(0.6);
        setErr(null);
      })
      .catch((e: Error) => live && setErr(e.message));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return (
    <div
      className={cn(
        "relative aspect-video overflow-hidden rounded-lg border border-border bg-surface-2",
        className,
      )}
    >
      <div ref={ref} className="h-full w-full [&>svg]:h-full [&>svg]:w-full" />
      {err && <p className="absolute inset-0 grid place-items-center text-sm text-danger">{err}</p>}
    </div>
  );
}

// ---------------------------------------------------------------- home
export function StoriesHomePage() {
  const lib = useLibrary();
  const stories = useStories();
  const m = useStoryMutations();
  const [brief, setBrief] = useState("");
  const [seconds, setSeconds] = useState(900);
  const [budget, setBudget] = useState(10);
  const [format, setFormat] = useState<string | null>(null);
  if (lib.isLoading) return <p className="text-muted">Loading…</p>;
  if (lib.error) return <p className="text-danger">{lib.error.message}</p>;
  const L = lib.data!;
  const noVoice = L.characters.filter((c) => !("speaker" in c.voice));
  const fmt = format ?? L.default_format ?? "";
  const presets = L.lengths?.[fmt];
  const pickFormat = (k: string) => {
    setFormat(k);
    const d = L.default_length?.[k];
    if (d) setSeconds(d);
    else if (!LENGTHS.includes(seconds)) setSeconds(900);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    m.create.mutate(
      { brief, target_s: seconds, budget_usd: budget, format: fmt },
      { onSuccess: () => setBrief("") },
    );
  };
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Story Studio</h1>
        <span className="rounded-full bg-surface-2 px-2.5 py-0.5 text-xs text-muted">
          Hindi animated drama · engine2d · Sarvam voices
        </span>
        <Link to="/stories/cast" className="ml-auto">
          <Button variant="ghost">
            <Users size={16} /> Cast & sets
          </Button>
        </Link>
      </div>

      {(!L.characters.length || !L.sarvam_configured || noVoice.length > 0) && (
        <Card className="border-warning/40">
          <CardContent className="flex flex-col gap-2 text-sm">
            <span className="font-medium text-warning">Before the first episode</span>
            <ul className="list-inside list-disc text-muted">
              {!L.characters.length && (
                <li>add the starter cast and sets (Dadi, Dadaji, Ramesh, Sunita, Raju, Pinki)</li>
              )}
              {!L.sarvam_configured && (
                <li>
                  add the Sarvam API key in{" "}
                  <Link className="text-accent underline" to="/settings">
                    Settings → AI providers
                  </Link>
                </li>
              )}
              {noVoice.map((c) => (
                <li key={c.slug}>cast a voice for {c.name}</li>
              ))}
            </ul>
            {!L.characters.length && (
              <Button className="self-start" onClick={() => m.seed.mutate()} disabled={m.seed.isPending}>
                <Sparkles size={16} /> Add the starter cast
              </Button>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>New episode</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="flex flex-col gap-3">
            <Label htmlFor="brief">Direction (optional: empty = the writer proposes premises)</Label>
            <textarea
              id="brief"
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
              rows={2}
              className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm focus:border-accent focus:outline-none"
              placeholder="e.g. a Diwali story where Raju learns why Dadi saves old diyas"
            />
            <div className="flex flex-wrap items-end gap-3">
              {L.formats && (
                <label className="flex flex-col gap-1 text-sm">
                  Format
                  <select
                    aria-label="Format"
                    className={select}
                    value={fmt}
                    onChange={(e) => pickFormat(e.target.value)}
                  >
                    {Object.entries(L.formats).map(([k, label]) => (
                      <option key={k} value={k}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="flex flex-col gap-1 text-sm">
                Length
                <select
                  aria-label="Length"
                  className={select}
                  value={seconds}
                  onChange={(e) => setSeconds(+e.target.value)}
                >
                  {(presets ? [30, ...presets] : LENGTHS).map((s) => (
                    <option key={s} value={s}>
                      {lengthLabel(s)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-sm">
                Budget (USD)
                <Input
                  type="number"
                  min={0.5}
                  max={50}
                  step={0.5}
                  value={budget}
                  onChange={(e) => setBudget(+e.target.value)}
                  className="h-9 w-24"
                />
              </label>
              <Button type="submit" disabled={m.create.isPending} className="ml-auto">
                <Plus size={16} /> Create
              </Button>
            </div>
            <FormatAdvice plan={L.format_plan} format={fmt} labels={L.formats ?? {}} onUse={pickFormat} />
            {m.create.error && <p className="text-sm text-danger">{m.create.error.message}</p>}
          </form>
        </CardContent>
      </Card>

      <FestivalAlerts plan={L.format_plan} />

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Episodes</h2>
        {stories.data?.length === 0 && <p className="text-sm text-muted">No episodes yet.</p>}
        <div className="grid gap-3 sm:grid-cols-2">
          {stories.data?.map((s) => (
            <StoryCard key={s.id} s={s} />
          ))}
        </div>
      </section>

      <StorySettingsCard />
      <ModelRoutesCard />
      <BlindTestCard stories={stories.data ?? []} />
    </div>
  );
}

function StoryCard({ s }: { s: StorySummary }) {
  const m = useStoryMutations();
  const done = STAGES.filter((x) => s.stages[x]?.status === "approved").length;
  const run = Object.values(s.stages).some((x) => x?.status === "running");
  return (
    <div className="relative">
      <Link to={`/stories/${s.id}`}>
        <Card className="h-full transition-colors hover:border-accent/60">
          <CardContent className="flex flex-col gap-2">
            <span className="font-medium">{s.title || s.brief.slice(0, 60) || "Untitled episode"}</span>
            <span className="text-xs text-muted">
              {s.target_s < 120 ? `${s.target_s} s` : `${Math.round(s.target_s / 60)} min`} · {done}/
              {STAGES.length} stages · {usd(s.cost_usd)} of {usd(s.budget_usd)}
            </span>
            <div className="flex items-center gap-2 text-xs">
              {STAGE_LABEL[s.stage]} <StatusPill s={s.stages[s.stage]?.status ?? "locked"} />
            </div>
          </CardContent>
        </Card>
      </Link>
      <CardDelete
        name={s.title || "this episode"}
        what="episode and all its renders"
        busyReason={run ? "a stage is running" : undefined}
        onDelete={() => m.remove.mutateAsync(s.id)}
      />
    </div>
  );
}

// ---------------------------------------------------------------- cast & sets
export function StoryCastPage() {
  const lib = useLibrary();
  const m = useStoryMutations();
  const [sel, setSel] = useState<string | null>(null);
  if (lib.isLoading) return <p className="text-muted">Loading…</p>;
  if (lib.error) return <p className="text-danger">{lib.error.message}</p>;
  const L = lib.data!;
  const current = L.characters.find((c) => c.slug === sel) ?? L.characters[0];
  const lineup = Object.fromEntries(L.characters.map((c) => [c.slug, c.traits]));
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Cast & sets</h1>
        <div className="ml-auto flex gap-2">
          <Button
            variant={L.characters.length ? "ghost" : "default"}
            onClick={() => m.seed.mutate()}
            disabled={m.seed.isPending}
            title="Adds the starter characters and sets you don't have yet; never changes existing ones"
          >
            <Sparkles size={16} /> {L.characters.length ? "Add missing starter cast" : "Add the starter cast"}
          </Button>
          <Button
            variant="ghost"
            onClick={() => m.survey.mutate()}
            disabled={!L.sarvam_configured || m.survey.isPending}
            title="Speak one test line in every Sarvam voice (≈ $0.10 once) and measure its pitch, so auto-cast can pick by register"
          >
            Measure voices {Object.keys(L.survey).length ? `(${Object.keys(L.survey).length} done)` : ""}
          </Button>
          <Button variant="ghost" onClick={() => m.autoCast.mutate(true)} disabled={m.autoCast.isPending}>
            Re-cast unlocked voices
          </Button>
        </div>
      </div>
      {m.survey.isSuccess && (
        <p className="text-sm text-muted">Measuring voices in the background (about a minute)…</p>
      )}
      {L.characters.length > 1 && <EnginePreview chars={lineup} time="evening" className="max-h-80" />}
      <div className="flex flex-wrap gap-2">
        {L.characters.map((c) => (
          <button
            key={c.slug}
            onClick={() => setSel(c.slug)}
            className={cn(
              "flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm",
              current?.slug === c.slug ? "border-accent text-text" : "border-border text-muted",
            )}
          >
            {c.locked && <Lock size={12} />} {c.name}
            {!("speaker" in c.voice) && <span className="text-warning">· no voice</span>}
          </button>
        ))}
        <button
          onClick={() => setSel("__new")}
          className={cn(
            "rounded-full border border-dashed px-3 py-1 text-sm text-muted",
            sel === "__new" && "border-accent",
          )}
        >
          <Plus size={12} className="inline" /> New character
        </button>
      </div>
      {sel === "__new" ? (
        <CharacterBuilder key="new" lib={L} onSaved={setSel} />
      ) : (
        current && (
          <CharacterBuilder key={current.slug + current.version} lib={L} c={current} onSaved={setSel} />
        )
      )}
      <NarratorCard key={JSON.stringify(L.narrator)} lib={L} />
      <Card>
        <CardHeader>
          <CardTitle>Sets</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2 text-sm text-muted">
          {L.locations.map((l) => (
            <span key={l.slug} className="rounded-full bg-surface-2 px-3 py-1">
              {l.name} <span className="text-xs">({l.template})</span>
            </span>
          ))}
          {!L.locations.length && "No sets yet: add the starter cast."}
        </CardContent>
      </Card>
    </div>
  );
}

const BLANK: Traits = {
  name: "",
  age: "adult",
  gender: "female",
  build: "average",
  skin: "#c98f62",
  hair: { style: "braid", color: "#1f1613" },
  face: {},
  outfit: { type: "salwar_kurta", color: "#1f8a8a", color2: "#f2a72e" },
  accessories: [],
};

function CharacterBuilder({
  lib,
  c,
  onSaved,
}: {
  lib: Library;
  c?: StoryCharacter;
  onSaved: (slug: string) => void;
}) {
  const m = useStoryMutations();
  const P = lib.character_schema.properties;
  const pal = lib.character_schema["x-palette"];
  const en = (path: string[]) => {
    let p: { enum?: string[]; properties?: Record<string, unknown>; items?: unknown } | undefined =
      P[path[0]];
    for (const k of path.slice(1)) p = (k === "items" ? p?.items : p?.properties?.[k]) as typeof p;
    return p?.enum ?? [];
  };
  const [slug, setSlug] = useState(c?.slug ?? "");
  const [t, setT] = useState<Traits>(c?.traits ?? BLANK);
  const [voice, setVoice] = useState<Voice | null>(
    "speaker" in (c?.voice ?? {}) ? (c!.voice as Voice) : null,
  );
  const [personality, setPersonality] = useState(String(c?.bible?.personality ?? ""));
  const [locked, setLocked] = useState(c?.locked ?? false);
  const [pose, setPose] = useState("stand");
  const [expr, setExpr] = useState("neutral");
  const preview = useMemo(() => ({ [slug || "new"]: t }), [slug, t]);
  const set = (patch: Partial<Traits>) => setT((x) => ({ ...x, ...patch }));
  const swatches = (obj: Record<string, string>, value: string, on: (v: string) => void, label: string) => (
    <div className="flex flex-wrap items-center gap-1.5" role="radiogroup" aria-label={label}>
      {Object.entries(obj).map(([n, hex]) => (
        <button
          key={n}
          type="button"
          title={n}
          aria-label={n}
          onClick={() => on(hex)}
          disabled={locked}
          className={cn(
            "h-6 w-6 rounded-full border-2",
            value.toLowerCase() === hex.toLowerCase() ? "border-accent" : "border-border",
          )}
          style={{ background: hex }}
        />
      ))}
      <input
        type="color"
        aria-label={`${label} (custom)`}
        value={value}
        disabled={locked}
        onChange={(e) => on(e.target.value)}
        className="h-6 w-8"
      />
    </div>
  );
  const pick = (label: string, value: string, opts: string[], on: (v: string) => void) => (
    <label className="flex flex-col gap-1 text-xs text-muted">
      {label}
      <select
        aria-label={label}
        className={select}
        value={value}
        disabled={locked}
        onChange={(e) => on(e.target.value)}
      >
        {opts.map((o) => (
          <option key={o} value={o}>
            {o.replace(/_/g, " ")}
          </option>
        ))}
      </select>
    </label>
  );
  const save = (lock = locked) =>
    m.saveCharacter.mutate(
      {
        slug,
        name: t.name,
        traits: t,
        voice: voice ?? {},
        bible: { ...(c?.bible ?? {}), personality },
        locked: lock,
      },
      { onSuccess: () => onSaved(slug) },
    );
  return (
    <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
      <div className="flex flex-col gap-2">
        <EnginePreview chars={preview} pose={pose} expression={expr} />
        <div className="flex gap-2">
          {pick("Pose", pose, POSES, setPose)}
          {pick("Expression", expr, EXPRESSIONS, setExpr)}
        </div>
      </div>
      <Card>
        <CardContent className="flex flex-col gap-3 pt-5">
          <div className="grid grid-cols-2 gap-2">
            <label className="flex flex-col gap-1 text-xs text-muted">
              Name
              <Input
                value={t.name}
                disabled={locked}
                onChange={(e) => set({ name: e.target.value })}
                className="h-9"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted">
              ID (used in scripts)
              <Input
                value={slug}
                disabled={!!c}
                onChange={(e) => setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, ""))}
                className="h-9"
                placeholder="e.g. chachi"
              />
            </label>
          </div>
          <div className="grid grid-cols-3 gap-2">
            {pick("Age", t.age, en(["age"]), (v) => set({ age: v }))}
            {pick("Gender", t.gender, en(["gender"]), (v) => set({ gender: v }))}
            {pick("Build", t.build, en(["build"]), (v) => set({ build: v }))}
          </div>
          <span className="text-xs text-muted">Skin</span>
          {swatches(pal.skin, t.skin, (v) => set({ skin: v }), "Skin")}
          <div className="grid grid-cols-2 gap-2">
            {pick("Hair", t.hair.style, en(["hair", "style"]), (v) => set({ hair: { ...t.hair, style: v } }))}
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted">Hair colour</span>
              {swatches(pal.hair, t.hair.color, (v) => set({ hair: { ...t.hair, color: v } }), "Hair colour")}
            </div>
          </div>
          <div className="flex flex-wrap gap-3 text-sm">
            {["moustache", "beard", "glasses", "bindi", "wrinkles", "tilak"].map((f) => (
              <label key={f} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  disabled={locked}
                  checked={!!t.face[f]}
                  onChange={(e) => set({ face: { ...t.face, [f]: e.target.checked } })}
                />
                {f}
              </label>
            ))}
          </div>
          {pick("Outfit", t.outfit.type, en(["outfit", "type"]), (v) =>
            set({ outfit: { ...t.outfit, type: v } }),
          )}
          <div className="grid grid-cols-2 gap-2">
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted">Main colour</span>
              {swatches(
                pal.cloth,
                t.outfit.color,
                (v) => set({ outfit: { ...t.outfit, color: v } }),
                "Main colour",
              )}
            </div>
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted">Second colour</span>
              {swatches(
                pal.cloth,
                t.outfit.color2,
                (v) => set({ outfit: { ...t.outfit, color2: v, border: t.outfit.border && v } }),
                "Second colour",
              )}
            </div>
          </div>
          <div className="flex flex-wrap gap-3 text-sm">
            {en(["accessories", "items"]).map((a) => (
              <label key={a} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  disabled={locked}
                  checked={t.accessories.includes(a)}
                  onChange={(e) =>
                    set({
                      accessories: e.target.checked
                        ? [...t.accessories, a]
                        : t.accessories.filter((x) => x !== a),
                    })
                  }
                />
                {a.replace(/_/g, " ")}
              </label>
            ))}
          </div>
          <label className="flex flex-col gap-1 text-xs text-muted">
            Personality (the writer reads this)
            <Input value={personality} onChange={(e) => setPersonality(e.target.value)} className="h-9" />
          </label>

          <VoiceEditor lib={lib} slug={c?.slug ?? slug} voice={voice} setVoice={setVoice} />

          <div className="flex flex-wrap gap-2">
            <Button onClick={() => save()} disabled={!slug || !t.name || m.saveCharacter.isPending}>
              Save
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setLocked(!locked);
                save(!locked);
              }}
              disabled={!slug || !t.name}
            >
              {locked ? <Unlock size={16} /> : <Lock size={16} />} {locked ? "Unlock look" : "Lock look"}
            </Button>
            {c && !c.locked && (
              <Button
                variant="ghost"
                className="ml-auto hover:text-danger"
                onClick={() => m.deleteCharacter.mutate(c.slug)}
              >
                Delete
              </Button>
            )}
          </div>
          {m.saveCharacter.error && <p className="text-sm text-danger">{m.saveCharacter.error.message}</p>}
        </CardContent>
      </Card>
    </div>
  );
}

function VoiceEditor({
  lib,
  slug,
  voice,
  setVoice,
  title = "Voice (Sarvam Bulbul)",
}: {
  lib: Library;
  slug: string;
  voice: Voice | null;
  setVoice: (v: Voice | null) => void;
  title?: string;
}) {
  const [aud, setAud] = useState<{ url?: string; err?: string; busy?: boolean; note?: string }>({});
  const listen = async () => {
    if (!voice) return;
    setAud({ busy: true });
    try {
      const r = await audition(slug, voice);
      setAud({ url: r.url, note: r.cached ? "cached: free" : `${usd(r.cost_usd)}` });
    } catch (e) {
      setAud({ err: (e as Error).message });
    }
  };
  const survey = voice ? lib.survey[`${voice.model}:${voice.speaker}`] : undefined;
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-border p-3">
      <span className="text-sm font-medium">{title}</span>
      <div className="flex flex-wrap items-end gap-2">
        <select
          aria-label="Voice"
          className={cn(select, "min-w-52")}
          value={voice ? `${voice.model}|${voice.speaker}` : ""}
          onChange={(e) => {
            const [model, speaker] = e.target.value.split("|");
            setVoice(model ? { model, speaker, settings: voice?.settings ?? {} } : null);
            setAud({});
          }}
        >
          <option value="">— none —</option>
          {["bulbul:v3", "bulbul:v4-flash"].map((mdl) => (
            <optgroup key={mdl} label={mdl}>
              {lib.voices
                .filter((v) => v.model === mdl)
                .map((v) => {
                  const s = lib.survey[`${v.model}:${v.speaker}`];
                  return (
                    <option key={v.speaker} value={`${v.model}|${v.speaker}`}>
                      {v.speaker}
                      {s ? ` · ${s.gender} ${Math.round(s.f0)} Hz` : ""}
                    </option>
                  );
                })}
            </optgroup>
          ))}
        </select>
        {(["pace", "pitch"] as const).map((k) => (
          <label key={k} className="flex flex-col gap-1 text-xs text-muted">
            {k}
            <Input
              type="number"
              step={k === "pace" ? 0.05 : 0.02}
              min={k === "pace" ? 0.5 : -0.5}
              max={k === "pace" ? 2 : 0.5}
              value={voice?.settings?.[k] ?? (k === "pace" ? 1 : 0)}
              disabled={!voice}
              onChange={(e) =>
                voice && setVoice({ ...voice, settings: { ...voice.settings, [k]: +e.target.value } })
              }
              className="h-9 w-20"
            />
          </label>
        ))}
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={listen}
          disabled={!voice || !lib.sarvam_configured || aud.busy || !slug}
          title={
            lib.sarvam_configured ? "Speak a test line in this voice" : "Add the Sarvam key in Settings first"
          }
        >
          <Volume2 size={14} /> {aud.busy ? "Speaking…" : "Audition"}
        </Button>
      </div>
      {survey && (
        <span className="text-xs text-muted">
          Measured: {survey.gender}, {Math.round(survey.f0)} Hz
        </span>
      )}
      {aud.url && (
        <div className="flex items-center gap-2">
          <audio src={aud.url} controls autoPlay className="h-8" />
          <span className="text-xs text-muted">{aud.note}</span>
        </div>
      )}
      {aud.err && <p className="text-xs text-danger">{aud.err}</p>}
    </div>
  );
}

/** The storyteller: one voice for all narration on the channel. */
function NarratorCard({ lib }: { lib: Library }) {
  const m = useStoryMutations();
  const [voice, setVoice] = useState<Voice | null>(lib.narrator ?? null);
  const changed = JSON.stringify(voice) !== JSON.stringify(lib.narrator ?? null);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Narrator</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <p className="text-sm text-muted">
          Stories are told by this voice; characters speak only their key lines.
        </p>
        <VoiceEditor lib={lib} slug="narrator" voice={voice} setVoice={setVoice} title="Narrator voice" />
        <Button
          className="self-start"
          onClick={() => voice && m.saveNarrator.mutate(voice)}
          disabled={!voice || !changed || m.saveNarrator.isPending}
        >
          Save narrator voice
        </Button>
        {m.saveNarrator.error && <p className="text-sm text-danger">{m.saveNarrator.error.message}</p>}
      </CardContent>
    </Card>
  );
}

export const POSES = [
  "stand", "talk_gesture_1", "talk_gesture_2", "point", "wave", "namaste", "hands_on_hips", "arms_crossed", "cry",
  "laugh", "shocked", "sit", "walk", "bow", "touch_feet", "give_object", "receive_object", "think",
]; // prettier-ignore
export const EXPRESSIONS = [
  "neutral",
  "happy",
  "sad",
  "angry",
  "shocked",
  "worried",
  "smug",
  "crying",
  "laughing",
];
