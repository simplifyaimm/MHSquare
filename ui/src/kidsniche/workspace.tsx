import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Check,
  ChevronLeft,
  Download,
  Film,
  Image as ImageIcon,
  Lock,
  Play,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  STAGES,
  STAGE_LABEL,
  useEpisodeCost,
  useEpisodeDetail,
  useKidsMutations,
  usePipelineMutations,
  type EpisodeDetail,
  type Idea,
  type Line,
  type Shot,
  type Stage,
  type StageState,
} from "./api";

const usd = (v: number) => `$${v.toFixed(2)}`;
const secs = (ms: number) => `${(ms / 1000).toFixed(1)}s`;
const area =
  "w-full rounded-lg border border-border bg-surface-2 px-2 py-1.5 text-sm focus:border-accent focus:outline-none";

const TONE: Record<StageState["status"], string> = {
  locked: "bg-surface-2 text-muted",
  ready: "bg-accent/15 text-accent",
  running: "bg-accent-2/15 text-accent-2",
  review: "bg-warning/15 text-warning",
  approved: "bg-success/15 text-success",
  failed: "bg-danger/15 text-danger",
  paused: "bg-warning/15 text-warning",
};

const TYPE_LABEL: Record<Shot["type"], string> = {
  motion: "action video",
  still_pan: "calm video",
  still: "picture",
};

const RUN_LABEL: Partial<Record<Stage, string>> = {
  idea: "Get 5 ideas from Opus",
  outline: "Write the story outline",
  script: "Write the script (EN + HI)",
  shots: "Plan the shots",
  scenes: "Draw the pictures",
  voice: "Record the voices",
  motion: "Make the video clips",
  audio: "Music & SFX",
  assembly: "Assemble EN + HI (4K)",
  packaging: "Titles, description, thumbnails",
};

export function KidsWorkspacePage() {
  const { id = "" } = useParams();
  const { data: ep, error } = useEpisodeDetail(id);
  const { data: cost } = useEpisodeCost(id);
  const { approve, reopen } = useKidsMutations();
  const m = usePipelineMutations(id);
  const [open, setOpen] = useState<Stage | null>(null);
  if (error) return <p className="text-danger">{error.message}</p>;
  if (!ep) return <p className="text-muted">Loading…</p>;
  const stage = open ?? ep.stage;
  const st = ep.stages[stage] ?? { status: "locked" };
  const spent = cost?.spent_usd ?? ep.cost_usd;
  const runErr = m.run.error as ApiError | null;
  const canRun = ["ready", "review", "failed", "paused"].includes(st.status);

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4">
      <Link to="/kids" className="inline-flex items-center gap-1 text-sm text-muted hover:text-text">
        <ChevronLeft size={16} /> Episodes
      </Link>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h1 className="text-xl font-semibold tracking-tight">
          #{ep.number} {ep.title_en || ep.topic || "Untitled episode"}
        </h1>
        {ep.title_hi && <span className="text-muted">{ep.title_hi}</span>}
      </div>
      {ep.objective && <p className="text-sm text-muted">Lesson: {ep.objective}</p>}

      <div className="flex flex-col gap-1">
        <div className="h-2 overflow-hidden rounded-full bg-surface-2">
          <div
            className={cn("h-full", spent > ep.budget_usd ? "bg-danger" : "bg-accent")}
            style={{ width: `${Math.min(100, (spent / Math.max(ep.budget_usd, 0.01)) * 100)}%` }}
          />
        </div>
        <div className="flex flex-wrap justify-between gap-2 font-mono text-xs text-muted">
          <span>spent {usd(spent)}</span>
          {cost && cost.by.length > 0 && (
            <span>{cost.by.map((b) => `${b.stage}/${b.provider_type} ${usd(b.cost_usd)}`).join(" · ")}</span>
          )}
          <span>budget {usd(ep.budget_usd)}</span>
        </div>
      </div>
      {ep.paused && (
        <p className="rounded-lg bg-warning/15 px-3 py-2 text-sm text-warning">Paused — {ep.paused}</p>
      )}

      <ol className="flex gap-1.5 overflow-x-auto pb-1">
        {STAGES.map((s, i) => {
          const status = ep.stages[s]?.status ?? "locked";
          return (
            <li key={s}>
              <button
                onClick={() => setOpen(s)}
                disabled={status === "locked"}
                className={cn(
                  "flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-xs whitespace-nowrap disabled:opacity-40",
                  s === stage && "border-accent text-text",
                  status === "approved" && "text-success",
                  status === "running" && "text-accent-2",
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
        <CardHeader className="flex-row flex-wrap items-center gap-2">
          <CardTitle>{STAGE_LABEL[stage]}</CardTitle>
          <span className={cn("rounded-full px-2 py-0.5 text-xs", TONE[st.status])}>{st.status}</span>
          {st.stale && <span className="text-xs text-warning">an earlier stage changed — run again</span>}
          <div className="ml-auto flex flex-wrap gap-2">
            {canRun && (
              <Button
                onClick={() =>
                  m.run.mutate({
                    stage,
                    redo: st.status === "review" && !["scenes", "voice", "motion"].includes(stage),
                  })
                }
                disabled={m.run.isPending}
              >
                <Play size={16} /> {st.status === "review" ? "Run again" : RUN_LABEL[stage]}
              </Button>
            )}
            {st.status === "review" && (
              <Button
                variant="ghost"
                onClick={() => approve.mutate({ id: ep.id, stage })}
                disabled={approve.isPending}
              >
                <Check size={16} /> Approve
              </Button>
            )}
            {st.status === "approved" && (
              <Button variant="ghost" onClick={() => reopen.mutate({ id: ep.id, stage })}>
                <RotateCcw size={16} /> Re-open for edits
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 text-sm">
          {st.status === "running" && <p className="text-accent-2">Working… this page updates by itself.</p>}
          {st.error && st.status !== "running" && (
            <p className="whitespace-pre-wrap text-danger">{st.error}</p>
          )}
          {runErr && (
            <div className="flex flex-wrap items-center gap-2 text-danger">
              {runErr.message}
              {runErr.status === 402 && (
                <Button variant="ghost" onClick={() => m.run.mutate({ stage, override_budget: true })}>
                  Run anyway
                </Button>
              )}
            </div>
          )}
          {approve.error && <p className="text-danger">{approve.error.message}</p>}
          <StageBody ep={ep} stage={stage} />
        </CardContent>
      </Card>

      {ep.renders.length > 0 && <ShortsCard ep={ep} />}
    </div>
  );
}

function StageBody({ ep, stage }: { ep: EpisodeDetail; stage: Stage }) {
  switch (stage) {
    case "idea":
      return <Ideas ep={ep} />;
    case "outline":
      return <Outline ep={ep} />;
    case "script":
    case "voice":
      return <Script ep={ep} withAudio={stage === "voice"} />;
    case "shots":
    case "scenes":
    case "motion":
      return <Shots ep={ep} stage={stage} />;
    case "audio":
      return (
        <p className="text-muted">
          {String(ep.outputs.audio?.note ?? "Music bed and sound effects come in a later build.")}
        </p>
      );
    case "assembly":
    case "packaging":
      return <Renders ep={ep} packaging={stage === "packaging"} />;
  }
}

function Ideas({ ep }: { ep: EpisodeDetail }) {
  const m = usePipelineMutations(ep.id);
  const out = ep.outputs.idea as {
    ideas?: Idea[];
    chosen?: number | null;
    pick?: { index: number; reason: string; improve: string };
  } | null;
  if (!out?.ideas?.length)
    return <p className="text-muted">Opus 5.5 suggests 5 ideas; each teaches one lesson.</p>;
  const locked = ep.stages.idea.status === "approved";
  return (
    <div className="flex flex-col gap-3">
      {out.pick && (
        <div className="rounded-lg border border-accent/40 bg-accent/5 p-3">
          <b>Opus 5.5 (senior YouTube strategist) picked #{out.pick.index + 1}</b>
          <p className="mt-1">{out.pick.reason}</p>
          {out.pick.improve && <p className="mt-1 text-muted">Tweak for the story: {out.pick.improve}</p>}
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-2">
        {out.ideas.map((idea, i) => (
          <button
            key={i}
            disabled={locked}
            onClick={() => m.choose.mutate(i)}
            className={cn(
              "flex flex-col gap-1.5 rounded-xl border border-border p-4 text-left hover:border-accent/60",
              out.chosen === i && "border-accent bg-accent/5",
            )}
          >
            <span className="flex items-start justify-between gap-2 font-medium">
              {idea.title_en} {out.chosen === i && <Check size={16} className="text-accent" />}
            </span>
            <span className="text-muted">{idea.title_hi}</span>
            <span>
              <b>Lesson:</b> {idea.lesson}
            </span>
            <span className="text-muted">{idea.hook}</span>
            {idea.why_views && <span className="text-xs text-muted">Why views: {idea.why_views}</span>}
            <span className="text-xs text-muted">
              {idea.theme} · {idea.setting}
              {typeof idea.similarity === "number" &&
                ` · similarity to past episodes ${Math.round(idea.similarity * 100)}%`}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

function Outline({ ep }: { ep: EpisodeDetail }) {
  const out = ep.outputs.outline as {
    key_words?: string[];
    looks?: Record<string, { set?: string; outfits?: Record<string, string> }>;
  } | null;
  if (!ep.scenes.length) return <p className="text-muted">7-9 scenes in three acts plus a recap.</p>;
  return (
    <div className="flex flex-col gap-2">
      {out?.key_words && <p>Key words: {out.key_words.join(" · ")}</p>}
      {ep.scenes.map((s) => {
        const look = out?.looks?.[String(s.order)];
        return (
          <div key={s.id} className="rounded-lg border border-border p-3">
            <div className="text-xs text-muted">
              {s.order}. {s.act} · {s.location} · {s.time_of_day} · {s.mood} · {s.characters.join(", ")}
            </div>
            <p>{s.summary}</p>
            {look?.set && <p className="text-xs text-muted">Set: {look.set}</p>}
            {look?.outfits && (
              <p className="text-xs text-muted">
                Outfits:{" "}
                {Object.entries(look.outfits)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(" · ")}
              </p>
            )}
          </div>
        );
      })}
    </div>
  );
}

function Script({ ep, withAudio }: { ep: EpisodeDetail; withAudio: boolean }) {
  const safety = (
    ep.outputs.script as {
      safety?: { ok: boolean; flags: { line: number | null; issue: string; fix: string }[] };
    } | null
  )?.safety;
  if (!ep.lines.length)
    return <p className="text-muted">Dialogue in English, adapted (not translated) into Hindi.</p>;
  const words = ep.lines.reduce((n, l) => n + l.en.split(/\s+/).length, 0);
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-muted">
        {ep.lines.length} lines · {words} English words (~{Math.round(words / 120)} min)
      </p>
      {safety && !safety.ok && (
        <div className="rounded-lg bg-warning/10 p-3 text-warning">
          <b>Safety review flags</b>
          <ul className="list-inside list-disc">
            {safety.flags.map((f, i) => (
              <li key={i}>
                {f.line ? `Line ${f.line}: ` : ""}
                {f.issue} — {f.fix}
              </li>
            ))}
          </ul>
        </div>
      )}
      {safety?.ok && <p className="text-xs text-success">Safety review: no issues.</p>}
      <div className="flex flex-col divide-y divide-border">
        {ep.lines.map((l, i) => (
          <LineRow key={l.id} l={l} n={i + 1} epId={ep.id} withAudio={withAudio} />
        ))}
      </div>
    </div>
  );
}

function LineRow({ l, n, epId, withAudio }: { l: Line; n: number; epId: string; withAudio: boolean }) {
  const m = usePipelineMutations(epId);
  const [en, setEn] = useState(l.en);
  const [hi, setHi] = useState(l.hi);
  const dirty = en !== l.en || hi !== l.hi;
  const diff =
    l.audio.en?.ms && l.audio.hi?.ms
      ? Math.abs(l.audio.en.ms - l.audio.hi.ms) / Math.max(l.audio.en.ms, l.audio.hi.ms)
      : 0;
  return (
    <div className="grid gap-2 py-2 md:grid-cols-[9rem_1fr_1fr]">
      <div className="text-xs text-muted">
        {n}. <b className="text-text">{l.speaker}</b> [{l.delivery}] · sc {l.scene}
        {l.needs_sync && <div className="text-warning">re-sync {l.needs_sync.toUpperCase()}</div>}
        {diff > 0.3 && <div className="text-warning">EN/HI differ {Math.round(diff * 100)}%</div>}
      </div>
      {(["en", "hi"] as const).map((lg) => (
        <div key={lg} className="flex flex-col gap-1">
          <textarea
            rows={2}
            className={area}
            value={lg === "en" ? en : hi}
            onChange={(e) => (lg === "en" ? setEn(e.target.value) : setHi(e.target.value))}
            aria-label={`Line ${n} ${lg}`}
          />
          {withAudio && l.audio[lg]?.url && (
            <audio controls preload="none" src={l.audio[lg].url ?? undefined} className="h-8 w-full" />
          )}
        </div>
      ))}
      {dirty && (
        <Button
          variant="ghost"
          className="md:col-start-2"
          onClick={() =>
            m.patchLine.mutate({ id: l.id, ...(en !== l.en ? { en } : {}), ...(hi !== l.hi ? { hi } : {}) })
          }
        >
          Save line
        </Button>
      )}
    </div>
  );
}

function Shots({ ep, stage }: { ep: EpisodeDetail; stage: Stage }) {
  const m = usePipelineMutations(ep.id);
  if (!ep.shots.length)
    return <p className="text-muted">Each shot: 1-2 lines, motion (animated) or still (slow camera move).</p>;
  const motion = ep.shots.filter((s) => s.type === "motion").length;
  const total = ep.shots.reduce((t, s) => t + s.duration_ms, 0);
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-muted">
        {ep.shots.length} shots · {motion} motion · {ep.shots.length - motion} still
        {total > 0 && ` · ${(total / 60000).toFixed(1)} min`}
      </p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {ep.shots.map((s) => (
          <ShotCard
            key={s.id}
            s={s}
            stage={stage}
            lines={ep.lines.filter((l) => l.shot_id === s.id)}
            onRedo={(what) => m.run.mutate({ stage: what, only: [s.id], redo: true })}
            onType={(type) => m.patchShot.mutate({ id: s.id, type })}
          />
        ))}
      </div>
    </div>
  );
}

function ShotCard({
  s,
  stage,
  lines,
  onRedo,
  onType,
}: {
  s: Shot;
  stage: Stage;
  lines: Line[];
  onRedo: (what: Stage) => void;
  onType: (t: "motion" | "still_pan" | "still") => void;
}) {
  const [showClip, setShowClip] = useState(stage === "motion");
  return (
    <div
      className={cn(
        "flex flex-col gap-2 rounded-xl border border-border p-2",
        s.status === "failed" && "border-danger/60",
      )}
    >
      <div className="relative aspect-video overflow-hidden rounded-lg bg-surface-2">
        {s.layout === "card" ? (
          <div className="flex h-full flex-col items-center justify-center gap-1 bg-gradient-to-br from-accent/30 to-accent-2/30 p-3 text-center">
            <span className="text-xs text-muted">Round title card</span>
            <b className="text-lg">{s.card?.en}</b>
            <span className="text-sm">{s.card?.hi}</span>
          </div>
        ) : s.layout === "split" ? (
          <div className="grid h-full grid-cols-2 gap-0.5 bg-white">
            {[
              { label: "GOOD", tone: "bg-success", pic: s.picture, clip: s.clip },
              { label: "BAD", tone: "bg-danger", pic: s.bad?.picture ?? null, clip: s.bad?.clip ?? null },
            ].map((h) => (
              <div key={h.label} className="relative overflow-hidden bg-surface-2">
                <span
                  className={cn(
                    "absolute inset-x-0 top-0 z-10 text-center text-[10px] font-bold text-white",
                    h.tone,
                  )}
                >
                  {h.label}
                </span>
                {showClip && h.clip ? (
                  <video
                    src={h.clip}
                    muted
                    loop
                    autoPlay
                    playsInline
                    className="h-full w-full object-cover"
                  />
                ) : h.pic ? (
                  <img
                    src={h.pic}
                    alt={`Shot ${s.order} ${h.label}`}
                    loading="lazy"
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <div className="flex h-full items-center justify-center text-xs text-muted">
                    no picture yet
                  </div>
                )}
              </div>
            ))}
          </div>
        ) : showClip && s.clip ? (
          <video src={s.clip} controls loop playsInline className="h-full w-full object-cover" />
        ) : s.picture ? (
          <img
            src={s.picture}
            alt={`Shot ${s.order}`}
            loading="lazy"
            className="h-full w-full object-cover"
          />
        ) : (
          <div className="flex h-full items-center justify-center text-xs text-muted">no picture yet</div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <b>#{s.order}</b>
        <span className="rounded bg-surface-2 px-1.5">{TYPE_LABEL[s.type]}</span>
        <span className="text-muted">
          {s.camera} · {s.location} · {s.duration_ms ? secs(s.duration_ms) : ""}
        </span>
        {s.regen_count > 0 && <span className="text-muted">redo ×{s.regen_count}</span>}
        {s.regen_count >= 3 && s.type === "motion" && <span className="text-warning">consider still</span>}
      </div>
      {s.layout === "split" ? (
        <p
          className="line-clamp-4 text-xs text-muted"
          title={`GOOD: ${s.picture_prompt}
BAD: ${s.bad?.picture_prompt ?? ""}`}
        >
          <b className="text-success">GOOD:</b> {s.picture_prompt} <b className="text-danger">BAD:</b>{" "}
          {s.bad?.picture_prompt}
        </p>
      ) : (
        s.layout !== "card" && (
          <p className="line-clamp-3 text-xs text-muted" title={s.picture_prompt}>
            {s.picture_prompt}
          </p>
        )
      )}
      {lines.map((l) => (
        <p key={l.id} className="text-xs">
          <b>{l.speaker}:</b> {l.en}
        </p>
      ))}
      {s.error && <p className="text-xs text-danger">{s.error}</p>}
      <div className="flex flex-wrap gap-1">
        {s.clip && s.picture && (
          <Button variant="ghost" size="sm" onClick={() => setShowClip(!showClip)}>
            {showClip ? <ImageIcon size={14} /> : <Film size={14} />} {showClip ? "Picture" : "Clip"}
          </Button>
        )}
        {(stage === "scenes" || stage === "motion") && s.layout !== "card" && (
          <Button variant="ghost" size="sm" onClick={() => onRedo("scenes")} title="New picture (~$0.14)">
            <RefreshCw size={14} /> Picture
          </Button>
        )}
        {stage === "motion" && s.type !== "still" && s.layout !== "card" && (
          <Button variant="ghost" size="sm" onClick={() => onRedo("motion")} title="New clip (~$0.35)">
            <RefreshCw size={14} /> Clip
          </Button>
        )}
        {(stage === "shots" || stage === "motion") && s.layout !== "card" && (
          <select
            aria-label={`Shot ${s.order} type`}
            value={s.type}
            onChange={(e) => onType(e.target.value as Shot["type"])}
            className="h-8 rounded-lg border border-border bg-surface-2 px-2 text-xs"
          >
            <option value="motion">Action video</option>
            <option value="still_pan">Calm video</option>
            <option value="still">Picture only</option>
          </select>
        )}
      </div>
    </div>
  );
}

function Thumbs({ ep }: { ep: EpisodeDetail }) {
  const m = usePipelineMutations(ep.id);
  const t = ep.thumbs;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <b>Thumbnails</b>
        <span className="text-xs text-muted">
          designed by Opus, drawn from the character sheets (~$0.15 for 3)
        </span>
        <Button
          variant="ghost"
          size="sm"
          className="ml-auto"
          onClick={() => m.remakeThumbs.mutate()}
          disabled={t.status === "running" || m.remakeThumbs.isPending}
        >
          <RefreshCw size={14} /> {t.status === "running" ? "Designing…" : "New ideas"}
        </Button>
      </div>
      {t.error && <p className="text-xs text-danger">{t.error}</p>}
      <div className="grid gap-3 md:grid-cols-3">
        {t.options.map((o, i) => (
          <div
            key={i}
            className={cn(
              "flex flex-col gap-1.5 rounded-xl border border-border p-2",
              t.chosen === i && "border-accent bg-accent/5",
            )}
          >
            {o.en && <img src={o.en} alt={o.text_en} className="w-full rounded" />}
            {o.hi && <img src={o.hi} alt={o.text_hi} className="w-full rounded" />}
            <p className="text-xs text-muted">{o.idea}</p>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {t.chosen === i ? (
                <span className="inline-flex items-center gap-1 text-accent">
                  <Check size={14} /> In use
                </span>
              ) : (
                <Button variant="ghost" size="sm" onClick={() => m.chooseThumb.mutate(i)}>
                  Use this
                </Button>
              )}
              {o.en_download && (
                <a className="text-accent" href={o.en_download}>
                  EN
                </a>
              )}
              {o.hi_download && (
                <a className="text-accent" href={o.hi_download}>
                  HI
                </a>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function Renders({ ep, packaging }: { ep: EpisodeDetail; packaging: boolean }) {
  if (!ep.renders.length) return <p className="text-muted">English and Hindi cuts in 4K with subtitles.</p>;
  return (
    <div className="flex flex-col gap-4">
      {packaging && <Thumbs ep={ep} />}
      <div className="grid gap-4 lg:grid-cols-2">
        {ep.renders.map((r) => (
          <div key={r.language} className="flex flex-col gap-2">
            <b>
              {r.language === "en" ? "English" : "Hindi"} · {secs(r.duration_ms)}
            </b>
            {r.video && (
              <video src={r.video} controls playsInline preload="metadata" className="w-full rounded-lg" />
            )}
            <div className="flex flex-wrap gap-2 text-xs">
              {r.download && (
                <a className="inline-flex items-center gap-1 text-accent" href={r.download}>
                  <Download size={14} /> MP4
                </a>
              )}
              {r.srt && (
                <a className="text-accent" href={r.srt}>
                  SRT
                </a>
              )}
              {r.audio && (
                <a className="text-accent" href={r.audio}>
                  Hindi audio track
                </a>
              )}
              {r.thumb_download && (
                <a className="text-accent" href={r.thumb_download}>
                  Thumbnail
                </a>
              )}
            </div>
            {packaging && (
              <div className="flex flex-col gap-1.5 rounded-lg border border-border p-3">
                {r.thumb && <img src={r.thumb} alt="thumbnail" className="w-full rounded" />}
                {r.titles.map((t, i) => (
                  <p key={i} className={cn(i === 0 && "font-medium")}>
                    {i + 1}. {t}
                  </p>
                ))}
                <p className="whitespace-pre-wrap text-xs text-muted">{r.description}</p>
                <p className="text-xs text-muted">{r.tags.join(", ")}</p>
                <p className="text-xs">Made for Kids: {r.made_for_kids ? "yes" : "no"}</p>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function ShortsCard({ ep }: { ep: EpisodeDetail }) {
  const m = usePipelineMutations(ep.id);
  const sh = ep.shorts;
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center gap-2">
        <CardTitle>Shorts & Reels (from this episode, no generation cost)</CardTitle>
        <Button
          className="ml-auto"
          onClick={() => m.shorts.mutate()}
          disabled={sh.status === "running" || m.shorts.isPending}
        >
          <Play size={16} /> {sh.items.length ? "Make again" : "Make Shorts"}
        </Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {sh.status === "running" && (
          <p className="text-accent-2">Picking moments and cutting vertical clips…</p>
        )}
        {sh.error && <p className="text-danger">{sh.error}</p>}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {sh.items.map((it) =>
            (["en", "hi"] as const).map((lg) =>
              it.files[lg] ? (
                <div key={`${it.n}-${lg}`} className="flex flex-col gap-1">
                  <video
                    src={it.files[lg] ?? undefined}
                    controls
                    playsInline
                    preload="metadata"
                    className="aspect-[9/16] w-full rounded-lg bg-black"
                  />
                  <span className="text-xs font-medium">{lg === "en" ? it.title_en : it.title_hi}</span>
                  <span className="text-xs text-muted">
                    {lg.toUpperCase()} · {(it.end - it.start).toFixed(0)}s
                  </span>
                  {it.downloads[lg] && (
                    <a
                      className="inline-flex items-center gap-1 text-xs text-accent"
                      href={it.downloads[lg] ?? undefined}
                    >
                      <Download size={12} /> MP4
                    </a>
                  )}
                </div>
              ) : null,
            ),
          )}
        </div>
      </CardContent>
    </Card>
  );
}
