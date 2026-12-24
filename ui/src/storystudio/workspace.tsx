import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Check, ChevronLeft, Download, Lock, Pencil, Play, RotateCcw, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import {
  NARRATOR,
  STAGES,
  STAGE_LABEL,
  useStory,
  useStoryMutations,
  type PlotEdit,
  type Line,
  type Stage,
  type Story,
} from "./api";
import { EXPRESSIONS, POSES, StatusPill, select, usd } from "./pages";
import { PublishBody } from "./publish";

const RUN_LABEL: Record<Stage, string> = {
  premise: "Propose premises",
  outline: "Write the outline",
  screenplay: "Write & judge the screenplay",
  voice: "Voice every line",
  scenes: "Stage scenes & render the animatic",
  final: "Render the final video",
  publish: "Make titles, thumbnails & Shorts",
};

/** The episode's spending cap: a stage pauses when it would go over; raise it here to carry on. */
function BudgetEditor({ st }: { st: Story }) {
  const m = useStoryMutations(st.id);
  const [value, setValue] = useState<string | null>(null);
  if (value === null)
    return (
      <Button size="sm" variant="ghost" onClick={() => setValue(String(st.budget_usd))}>
        <Pencil size={14} /> Budget
      </Button>
    );
  const n = Number(value);
  const ok = Number.isFinite(n) && n > 0 && n <= 50;
  return (
    <form
      className="flex items-center gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        if (ok) m.setBudget.mutate(n, { onSuccess: () => setValue(null) });
      }}
    >
      <span className="text-xs text-muted">$</span>
      <Input
        type="number"
        min={0.5}
        max={50}
        step={0.5}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        className="h-8 w-20"
        aria-label="Episode budget in dollars"
      />
      <Button size="sm" type="submit" disabled={!ok || m.setBudget.isPending}>
        <Save size={14} /> Save
      </Button>
      <Button size="sm" variant="ghost" type="button" onClick={() => setValue(null)}>
        Cancel
      </Button>
      {m.setBudget.error && <span className="text-xs text-danger">{m.setBudget.error.message}</span>}
    </form>
  );
}

export function StoryWorkspacePage() {
  const { id } = useParams();
  const q = useStory(id);
  const [open, setOpen] = useState<Stage | null>(null);
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  if (q.error) return <p className="text-danger">{q.error.message}</p>;
  const st = q.data!;
  const stage = open ?? st.stage;
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/stories" className="text-muted hover:text-text" aria-label="Back to episodes">
          <ChevronLeft />
        </Link>
        <h1 className="text-2xl font-semibold tracking-tight">{st.title || "New episode"}</h1>
        <span className="rounded-full bg-surface-2 px-2.5 py-0.5 text-xs text-muted">
          {st.target_s < 120 ? `${st.target_s} s` : `${Math.round(st.target_s / 60)} min`} · spent{" "}
          {usd(st.cost_usd)} of {usd(st.budget_usd)}
        </span>
        <BudgetEditor st={st} />
      </div>
      <div className="grid gap-5 md:grid-cols-[13rem_1fr]">
        <nav className="flex flex-row gap-1 overflow-x-auto md:flex-col" aria-label="Stages">
          {STAGES.map((s) => {
            const status = st.stages[s]?.status ?? "locked";
            return (
              <button
                key={s}
                disabled={status === "locked"}
                onClick={() => setOpen(s)}
                className={cn(
                  "flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-muted hover:bg-surface-2",
                  stage === s && "bg-surface-2 text-text",
                  status === "approved" && "text-success",
                  status === "locked" && "opacity-50",
                )}
              >
                {status === "approved" ? (
                  <Check size={14} />
                ) : status === "locked" ? (
                  <Lock size={14} />
                ) : (
                  <Play size={14} />
                )}
                {STAGE_LABEL[s]}
              </button>
            );
          })}
        </nav>
        <StagePanel st={st} stage={stage} />
      </div>
    </div>
  );
}

function StagePanel({ st, stage }: { st: Story; stage: Stage }) {
  const m = useStoryMutations(st.id);
  const s = st.stages[stage] ?? { status: "locked" };
  const est = st.estimates?.[stage] ?? 0;
  const err = m.run.error ?? m.approve.error ?? m.reopen.error ?? m.batchNow.error;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card>
        <CardContent className="flex flex-col gap-3 pt-5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold">{STAGE_LABEL[stage]}</h2>
            <StatusPill s={s.status} />
            {s.stale && <span className="text-xs text-warning">earlier output: re-run to refresh</span>}
            <div className="ml-auto flex flex-wrap gap-2">
              {s.status !== "approved" &&
                s.status !== "locked" &&
                !(stage === "premise" && s.status === "review" && !st.premises.length) && (
                  <Button
                    variant={s.status === "review" ? "secondary" : "default"}
                    disabled={s.status === "running" || s.status === "batched" || m.run.isPending}
                    onClick={() => m.run.mutate({ stage })}
                  >
                    <Play size={16} /> {s.status === "review" ? "Run again" : RUN_LABEL[stage]}
                    {est > 0 && <span className="text-xs opacity-80">≈ {usd(est)}</span>}
                  </Button>
                )}
              {s.status === "review" && (
                <Button
                  variant="success"
                  onClick={() => m.approve.mutate(stage)}
                  disabled={m.approve.isPending}
                >
                  <Check size={16} /> Approve
                </Button>
              )}
              {s.status === "approved" && (
                <Button variant="ghost" onClick={() => m.reopen.mutate(stage)}>
                  <RotateCcw size={16} /> Re-open
                </Button>
              )}
            </div>
          </div>
          {s.status === "running" && (
            <p className="text-sm text-accent-2">Working… this page updates by itself.</p>
          )}
          {s.status === "batched" && (
            <div className="flex flex-wrap items-center gap-3 text-sm text-accent-2">
              <span>
                Waiting for a half-price {st.batch?.provider ?? ""} batch
                {st.batch
                  ? ` of ${st.batch.count} ${st.batch.kind === "pictures" ? "pictures" : "reply"}`
                  : ""}
                {st.batch ? `, sent ${new Date(st.batch.submitted_at * 1000).toLocaleTimeString()}` : ""}.
                Usually under a few hours; it carries on by itself.
              </span>
              <Button variant="ghost" onClick={() => m.batchNow.mutate()} disabled={m.batchNow.isPending}>
                Do it now (full price)
              </Button>
            </div>
          )}
          {s.error && <p className="whitespace-pre-wrap text-sm text-danger">{s.error}</p>}
          {err && <p className="text-sm text-danger">{err.message}</p>}
        </CardContent>
      </Card>
      {stage === "premise" && <PremiseBody st={st} />}
      {stage === "outline" && <OutlineBody st={st} />}
      {stage === "screenplay" && <ScreenplayBody st={st} />}
      {stage === "voice" && <VoiceBody st={st} />}
      {stage === "scenes" && <ScenesBody st={st} />}
      {stage === "final" && <FinalBody st={st} />}
      {stage === "publish" && <PublishBody st={st} />}
    </div>
  );
}

function PremiseBody({ st }: { st: Story }) {
  const m = useStoryMutations(st.id);
  const [custom, setCustom] = useState("");
  const chosen = st.premise && "logline" in st.premise ? st.premise.logline : null;
  const locked = st.stages.premise?.status === "approved";
  return (
    <div className="flex flex-col gap-3">
      {st.premises.map((p, i) => {
        const o = p.originality;
        const picked = chosen === p.logline;
        return (
          <Card key={i} className={cn(picked && "border-accent", o && !o.ok && "opacity-70")}>
            <CardContent className="flex flex-col gap-1.5 pt-4 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{p.title}</span>
                <span className="text-muted">{p.title_en}</span>
                <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">{p.genre}</span>
                {o && !o.ok && (
                  <span className="rounded-full bg-danger/15 px-2 py-0.5 text-xs text-danger">blocked</span>
                )}
                {!locked && (
                  <Button
                    size="sm"
                    className="ml-auto"
                    variant={picked ? "default" : "secondary"}
                    onClick={() => m.choose.mutate({ index: i })}
                  >
                    {picked ? "Chosen" : "Choose"}
                  </Button>
                )}
              </div>
              <p>
                <span className="text-muted">Hook:</span> {p.hook}
              </p>
              <p className="text-muted">{p.logline}</p>
              {p.true_identity && (
                <p className="text-xs">
                  <span className="text-muted">really:</span> {p.true_identity} ·{" "}
                  <span className="text-muted">bullied by:</span> {p.bullies} ·{" "}
                  <span className="text-muted">reveal:</span> {p.reveal_device}
                </p>
              )}
              <p className="text-xs text-muted">
                twist: {p.twist_type} · ending: {p.ending_type} · moral: {p.moral} · cast:{" "}
                {p.cast?.join(", ")}
              </p>
              {o && !o.ok && <p className="text-xs text-danger">{o.reasons.join(" · ")}</p>}
            </CardContent>
          </Card>
        );
      })}
      {!locked && (
        <Card>
          <CardContent className="flex flex-col gap-2 pt-4">
            <span className="text-sm">…or write your own premise</span>
            <textarea
              aria-label="Your premise"
              value={custom}
              onChange={(e) => setCustom(e.target.value)}
              rows={2}
              className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm"
            />
            <Button
              className="self-start"
              variant="secondary"
              disabled={!custom.trim()}
              onClick={() => m.choose.mutate({ custom })}
            >
              Use my premise
            </Button>
          </CardContent>
        </Card>
      )}
      {chosen && <p className="text-sm text-muted">Chosen: {chosen} — approve to continue.</p>}
    </div>
  );
}

function plotText(v: unknown): string {
  if (Array.isArray(v)) return v.map(plotText).join(" · ");
  if (v && typeof v === "object") return Object.values(v).map(plotText).join(": ");
  return String(v ?? "");
}

function PlotOutline({ st }: { st: Story }) {
  const m = useStoryMutations(st.id);
  const plot = st.outline.plot!;
  const beats = st.outline.beats ?? [];
  const open = st.stages.outline?.status === "review";
  const editable = (["secret", "scheme", "deadline"] as const).filter((k) => k in plot);
  const box = "w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm";
  const save = (v: PlotEdit) => m.editOutline.mutate(v);
  return (
    <div className="flex flex-col gap-3">
      <Card>
        <CardContent className="flex flex-col gap-2 pt-4 text-sm">
          {editable.map((k) => (
            <label key={k} className="flex flex-col gap-1">
              <span className="text-muted">{k}</span>
              <textarea
                aria-label={k}
                rows={2}
                className={box}
                disabled={!open}
                defaultValue={plot[k]}
                onBlur={(e) => e.target.value !== plot[k] && save({ [k]: e.target.value })}
              />
            </label>
          ))}
          {Object.entries(plot)
            .filter(([k]) => !(editable as string[]).includes(k))
            .map(([k, v]) => (
              <p key={k}>
                <span className="text-muted">{k.replace(/_/g, " ")}:</span> {plotText(v)}
              </p>
            ))}
        </CardContent>
      </Card>
      <Card>
        <CardContent className="flex flex-col gap-2 pt-4 text-sm">
          {(st.outline.cast ?? []).map((c) => (
            <p key={c.slug}>
              <span className="font-medium">{c.name}</span> <span className="text-muted">({c.role})</span>{" "}
              {c.look}
            </p>
          ))}
        </CardContent>
      </Card>
      <Card>
        <CardContent className="flex flex-col gap-2 pt-4 text-sm">
          {beats.map((b, i) => (
            <label key={i} className="flex gap-3">
              <span className="w-24 shrink-0 text-muted">
                {b.kind} · {b.seconds}s
              </span>
              <textarea
                aria-label={`Beat ${i + 1}`}
                rows={2}
                className={box}
                disabled={!open}
                defaultValue={b.summary}
                onBlur={(e) =>
                  e.target.value.trim() &&
                  e.target.value !== b.summary &&
                  save({ beats: { [i]: e.target.value } })
                }
              />
            </label>
          ))}
        </CardContent>
      </Card>
      {m.editOutline.error && <p className="text-sm text-danger">{m.editOutline.error.message}</p>}
    </div>
  );
}

function OutlineBody({ st }: { st: Story }) {
  const beats = st.outline.beats ?? [];
  if (st.outline.plot) return <PlotOutline st={st} />;
  return (
    <Card>
      <CardContent className="flex flex-col gap-2 pt-4 text-sm">
        {beats.map((b, i) => (
          <div key={i} className="flex gap-3">
            <span className="w-24 shrink-0 text-muted">
              {b.name} · {b.seconds}s
            </span>
            <span>{b.summary}</span>
          </div>
        ))}
        {!beats.length && <span className="text-muted">No outline yet.</span>}
      </CardContent>
    </Card>
  );
}

function ScreenplayBody({ st }: { st: Story }) {
  const j = st.judge;
  return (
    <div className="flex flex-col gap-3">
      {j.scores && (
        <Card>
          <CardContent className="flex flex-wrap gap-2 pt-4 text-xs">
            {Object.entries(j.scores).map(([k, v]) => (
              <span
                key={k}
                className={cn(
                  "rounded-full px-2 py-0.5",
                  v >= 7 ? "bg-success/15 text-success" : "bg-warning/15 text-warning",
                )}
              >
                {k.replace(/_/g, " ")} {v}
              </span>
            ))}
            {!!j.rewrites && <span className="text-muted">{j.rewrites} weak scene(s) rewritten</span>}
            {j.notes && <p className="w-full text-sm text-muted">{j.notes}</p>}
          </CardContent>
        </Card>
      )}
      {j.lint && (
        <Card>
          <CardContent className="flex flex-col gap-1 pt-4 text-sm">
            <span className="font-medium">Script check</span>
            {!j.lint.length && <span className="text-success">Everything passed.</span>}
            {j.lint.map((x, i) => (
              <p key={i} className={x.level === "fail" ? "text-danger" : "text-warning"}>
                {x.detail}
                {x.lines.length > 0 && <span className="text-muted"> ({x.lines.join(", ")})</span>}
              </p>
            ))}
          </CardContent>
        </Card>
      )}
      <LineEditor st={st} />
    </div>
  );
}

function LineEditor({ st, audio = false }: { st: Story; audio?: boolean }) {
  const scenes = st.screenplay.scenes ?? [];
  return (
    <>
      {scenes.map((sc, i) => (
        <Card key={i}>
          <CardContent className="flex flex-col gap-2 pt-4">
            <span className="text-xs text-muted">
              Scene {i + 1} · {sc.location.replace(/_/g, " ")} · {sc.time} · {sc.cast.join(", ")}
            </span>
            {st.lines
              .filter((l) => l.scene === i)
              .map((l) => (
                <LineRow key={l.key + l.text} st={st} l={l} audio={audio} />
              ))}
          </CardContent>
        </Card>
      ))}
    </>
  );
}

function LineRow({ st, l, audio }: { st: Story; l: Line; audio: boolean }) {
  const m = useStoryMutations(st.id);
  const [text, setText] = useState(l.text);
  const [emotion, setEmotion] = useState(l.emotion);
  const [action, setAction] = useState(l.action);
  const dirty = text !== l.text || emotion !== l.emotion || action !== l.action;
  const editable = st.stages.voice?.status !== "approved";
  return (
    <div className="flex flex-col gap-1 border-t border-border pt-2 first:border-0 first:pt-0">
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={cn("w-16 shrink-0 text-sm font-medium", l.speaker === NARRATOR && "italic text-accent")}
          title={l.speaker === NARRATOR ? "Narration: the storyteller's voice over the picture" : undefined}
        >
          {l.speaker === NARRATOR ? "Narrator" : l.speaker}
        </span>
        <Input
          value={text}
          disabled={!editable}
          onChange={(e) => setText(e.target.value)}
          className="h-9 min-w-0 flex-1"
          lang="hi"
        />
        <select
          aria-label="Emotion"
          className={select}
          value={emotion}
          disabled={!editable}
          onChange={(e) => setEmotion(e.target.value)}
        >
          {EXPRESSIONS.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <select
          aria-label="Action"
          className={select}
          value={action}
          disabled={!editable}
          onChange={(e) => setAction(e.target.value)}
        >
          {POSES.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        {dirty && (
          <Button size="sm" onClick={() => m.editLine.mutate({ key: l.key, text, emotion, action })}>
            Save
          </Button>
        )}
      </div>
      {audio && (
        <div className="flex flex-wrap items-center gap-2 pl-[4.5rem] text-xs text-muted">
          {l.url ? <audio src={l.url} controls className="h-8" preload="none" /> : <span>{l.status}</span>}
          {l.duration_ms > 0 && <span>{(l.duration_ms / 1000).toFixed(1)} s</span>}
          {l.error && <span className="text-danger">{l.error}</span>}
          {editable && st.stages.voice?.status !== "running" && (
            <Button size="sm" variant="ghost" onClick={() => m.run.mutate({ stage: "voice", only: [l.key] })}>
              <RotateCcw size={12} /> Re-voice
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function VoiceBody({ st }: { st: Story }) {
  return <LineEditor st={st} audio />;
}

function ScenesBody({ st }: { st: Story }) {
  const m = useStoryMutations(st.id);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const busy = st.stages.scenes?.status === "running";
  return (
    <div className="flex flex-col gap-3">
      {st.animatic_url && (
        <Card>
          <CardContent className="pt-4">
            <video src={st.animatic_url} controls className="w-full rounded-lg" />
            <p className="pt-2 text-xs text-muted">
              Animatic (480p): check staging and timing; the final renders at 1080p.
            </p>
          </CardContent>
        </Card>
      )}
      {st.scenes.map((sc) => {
        const sid = `s${String(sc.index + 1).padStart(2, "0")}`;
        return (
          <Card key={sc.index}>
            <CardContent className="flex flex-col gap-2 pt-4 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">Scene {sc.index + 1}</span>
                <span className="text-xs text-muted">
                  {(sc.duration_ms / 1000).toFixed(1)} s · staged by{" "}
                  {sc.source === "llm" ? "the director model" : "the auto director"}
                </span>
              </div>
              {sc.animatic_url && (
                <video src={sc.animatic_url} controls preload="none" className="w-full max-w-md rounded-lg" />
              )}
              {sc.errors.map((e) => (
                <p key={e} className="text-xs text-warning">
                  {e}
                </p>
              ))}
              {st.stages.scenes?.status !== "approved" && (
                <div className="flex gap-2">
                  <Input
                    placeholder="Director's note, e.g. “close-up on Dadi when she cries”"
                    value={notes[sc.index] ?? sc.note}
                    onChange={(e) => setNotes({ ...notes, [sc.index]: e.target.value })}
                    className="h-9"
                  />
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy}
                    onClick={() =>
                      m.sceneNote.mutate(
                        { index: sc.index, note: notes[sc.index] ?? sc.note },
                        { onSuccess: () => m.run.mutate({ stage: "scenes", only: [sid] }) },
                      )
                    }
                  >
                    <RotateCcw size={14} /> Redo scene
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

function FinalBody({ st }: { st: Story }) {
  return (
    <Card>
      <CardContent className="flex flex-col gap-3 pt-4">
        {st.final_url ? (
          <>
            <video src={st.final_url} controls className="w-full rounded-lg" />
            <div className="flex flex-wrap gap-2">
              {st.final_download && (
                <a href={st.final_download}>
                  <Button variant="secondary">
                    <Download size={16} /> Video (1080p)
                  </Button>
                </a>
              )}
              {st.srt_url && (
                <a href={st.srt_url}>
                  <Button variant="ghost">
                    <Download size={16} /> Hindi subtitles (.srt)
                  </Button>
                </a>
              )}
            </div>
          </>
        ) : (
          <p className="text-sm text-muted">Not rendered yet.</p>
        )}
        {st.meta.costs && (
          <p className="text-xs text-muted">
            Cost:{" "}
            {Object.entries(st.meta.costs)
              .map(([k, v]) => `${k} ${usd(v)}`)
              .join(" · ")}{" "}
            — total {usd(st.cost_usd)}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
