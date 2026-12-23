import { useState } from "react";
import { Check, Download, RefreshCw, Save, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { CopyButton } from "@/components/YouTubeDetails";
import { cn } from "@/lib/utils";
import { useStoryMutations, type Story } from "./api";
import { usd } from "./pages";

const area =
  "w-full rounded-lg border border-border bg-surface-2 p-3 text-sm leading-relaxed focus:border-accent focus:outline-none";
const MOBILE = 45; // what a phone shows of a title before cutting it

/** The publish pack: titles scored for click-through, description + chapters, tags, 3 thumbnails, Shorts. */
export function PublishBody({ st }: { st: Story }) {
  const pub = st.publish;
  const m = useStoryMutations(st.id);
  const [title, setTitle] = useState<string | null>(null);
  const [desc, setDesc] = useState<string | null>(null);
  const [tags, setTags] = useState<string | null>(null);
  const busy = st.stages.publish?.status === "running";
  if (!pub)
    return (
      <Card>
        <CardContent className="pt-4 text-sm text-muted">
          Run Publish to get 3 titles scored for clicks, a description with chapters, tags, 3 thumbnails and 3
          Shorts cut from this episode.
        </CardContent>
      </Card>
    );
  const t = title ?? pub.title;
  const d = desc ?? pub.description;
  const tg = tags ?? pub.tags.join(", ");
  const dirty = title !== null || desc !== null || tags !== null;
  const save = () =>
    m.editPublish.mutate(
      {
        title: t,
        description: d,
        tags: tg
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean),
      },
      {
        onSuccess: () => {
          setTitle(null);
          setDesc(null);
          setTags(null);
        },
      },
    );
  const chk = pub.check;
  const err = m.editPublish.error ?? m.checkPublish.error;
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardContent className="flex flex-col gap-3 pt-4">
          <div className="flex items-center gap-2">
            <h3 className="font-medium">Title</h3>
            <span className={cn("font-mono text-xs", t.length > 100 ? "text-danger" : "text-muted")}>
              {t.length}/100
            </span>
            <div className="ml-auto flex gap-1">
              <CopyButton text={t} label="title" />
            </div>
          </div>
          <Input value={t} onChange={(e) => setTitle(e.target.value)} aria-label="Title" />
          <p className="text-xs text-muted">
            Phones show: <span className="text-text">{t.slice(0, MOBILE)}</span>
            {t.length > MOBILE && "…"}
          </p>
          <div className="flex flex-col gap-1">
            {pub.titles.map((o) => (
              <button
                key={o.text}
                onClick={() => setTitle(o.text)}
                className={cn(
                  "flex items-start gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2",
                  o.text === t && "bg-surface-2",
                )}
              >
                <span className="mt-0.5 shrink-0 rounded bg-accent/15 px-1.5 font-mono text-xs text-accent">
                  CTR {o.ctr}/10
                </span>
                <span>
                  {o.text}
                  {o.why && <span className="block text-xs text-muted">{o.why}</span>}
                </span>
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 pt-4">
          <div className="flex items-center gap-2">
            <h3 className="font-medium">Description</h3>
            <div className="ml-auto flex gap-1">
              <CopyButton
                text={
                  dirty
                    ? [
                        d,
                        pub.source,
                        pub.chapters_text && `⏱️ Chapters\n${pub.chapters_text}`,
                        pub.hashtags.join(" "),
                      ]
                        .filter(Boolean)
                        .join("\n\n")
                    : pub.full_description
                }
                label="description"
              />
            </div>
          </div>
          <textarea
            value={d}
            onChange={(e) => setDesc(e.target.value)}
            rows={7}
            className={area}
            aria-label="Description"
          />
          {pub.source && <p className="rounded-lg bg-surface-2 p-3 text-xs text-muted">{pub.source}</p>}
          {pub.made_for_kids != null && (
            <p className="text-sm">
              Audience in YouTube Studio:{" "}
              <b>{pub.made_for_kids ? "Yes, it's made for kids" : "No, it's not made for kids"}</b>
            </p>
          )}
          {pub.chapters_text && (
            <pre className="whitespace-pre-wrap rounded-lg bg-surface-2 p-3 text-xs text-muted">
              ⏱️ Chapters{"\n"}
              {pub.chapters_text}
              {"\n\n"}
              {pub.hashtags.join(" ")}
            </pre>
          )}
          <p className="text-xs text-muted">
            {pub.source ? "The source, chapters" : "Chapters"} and hashtags are added under your text when you
            copy.
          </p>
          <div className="flex items-center gap-2">
            <h3 className="font-medium">Tags</h3>
            <span className="font-mono text-xs text-muted">{tg.length}/500</span>
            <div className="ml-auto">
              <CopyButton text={tg} label="tags" />
            </div>
          </div>
          <textarea
            value={tg}
            onChange={(e) => setTags(e.target.value)}
            rows={2}
            className={area}
            aria-label="Tags"
          />
          <div className="flex flex-wrap gap-2">
            <Button disabled={!dirty || m.editPublish.isPending} onClick={save}>
              <Save size={16} /> Save
            </Button>
            <Button
              variant="secondary"
              disabled={m.checkPublish.isPending}
              onClick={() => m.checkPublish.mutate({ title: t, description: d })}
            >
              <Sparkles size={16} /> {m.checkPublish.isPending ? "Checking…" : "Check title & description"}
              <span className="text-xs opacity-80">≈ {usd(0.03)}</span>
            </Button>
          </div>
          {err && <p className="text-sm text-danger">{err.message}</p>}
          {chk && (
            <div
              className="flex flex-col gap-2 rounded-lg border border-border p-3 text-sm"
              aria-label="Check result"
            >
              <p>
                Title <b>{chk.title_score}/10</b> · Description <b>{chk.description_score}/10</b>
                <span className="text-xs text-muted"> — checked: {chk.title}</span>
              </p>
              <ul className="flex flex-col gap-0.5 text-xs">
                {(chk.checks ?? []).map((c) => (
                  <li key={c.name} className={c.ok ? "text-success" : "text-warning"}>
                    {c.ok ? "✓" : "✗"} {c.name}
                    {c.note && <span className="text-muted"> — {c.note}</span>}
                  </li>
                ))}
              </ul>
              {!!chk.better_titles?.length && (
                <div className="flex flex-col gap-1">
                  <span className="text-xs text-muted">Better titles (click to use):</span>
                  {chk.better_titles.map((b) => (
                    <button
                      key={b}
                      onClick={() => setTitle(b)}
                      className="rounded px-2 py-1 text-left hover:bg-surface-2"
                    >
                      {b}
                    </button>
                  ))}
                </div>
              )}
              {!!chk.description_fixes?.length && (
                <ul className="list-disc pl-5 text-xs text-muted">
                  {chk.description_fixes.map((f) => (
                    <li key={f}>{f}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 pt-4">
          <div className="flex items-center gap-2">
            <h3 className="font-medium">Thumbnails</h3>
            <span className="text-xs text-muted">click one to choose it</span>
            <Button
              size="sm"
              variant="ghost"
              className="ml-auto"
              disabled={busy}
              onClick={() => m.run.mutate({ stage: "publish", only: ["thumbs"] })}
            >
              <RefreshCw size={14} /> New thumbnails
            </Button>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {pub.thumbs.map((th, i) => (
              <div key={th.url} className="flex flex-col gap-1.5">
                <button
                  onClick={() => m.editPublish.mutate({ thumb: i })}
                  className={cn(
                    "relative overflow-hidden rounded-lg ring-2 ring-transparent",
                    pub.thumb === i && "ring-accent",
                  )}
                  aria-label={`Choose thumbnail ${i + 1}`}
                >
                  <img src={th.url} alt={th.headline} className="aspect-video w-full object-cover" />
                  {pub.thumb === i && (
                    <span className="absolute right-1.5 top-1.5 rounded-full bg-accent p-1 text-white">
                      <Check size={12} />
                    </span>
                  )}
                </button>
                <p className="text-xs text-muted">
                  {th.idea}
                  {th.source === "frame" && " (from a video frame: the art model was unavailable)"}
                </p>
                <a href={th.download}>
                  <Button size="sm" variant="secondary">
                    <Download size={14} /> Download
                  </Button>
                </a>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 pt-4">
          <div className="flex items-center gap-2">
            <h3 className="font-medium">Shorts</h3>
            <span className="text-xs text-muted">
              9:16 with Hindi captions; post them before or after the episode
            </span>
            <Button
              size="sm"
              variant="ghost"
              className="ml-auto"
              disabled={busy}
              onClick={() => m.run.mutate({ stage: "publish", only: ["shorts"] })}
            >
              <RefreshCw size={14} /> Remake Shorts
            </Button>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {pub.shorts.map((s) => (
              <div key={s.url} className="flex flex-col gap-1.5">
                <video
                  src={s.url}
                  controls
                  preload="none"
                  className="aspect-[9/16] w-full rounded-lg bg-black"
                />
                <div className="flex items-start gap-1 text-sm">
                  <span className="flex-1">{s.title}</span>
                  <CopyButton text={s.title} label={`Short ${s.n} title`} />
                </div>
                <p className="text-xs text-muted">
                  {Math.round(s.end - s.start)} s · from {Math.floor(s.start / 60)}:
                  {String(Math.floor(s.start % 60)).padStart(2, "0")}
                </p>
                <a href={s.download}>
                  <Button size="sm" variant="secondary">
                    <Download size={14} /> Download
                  </Button>
                </a>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
      {st.srt_url && (
        <a href={st.srt_url} className="self-start">
          <Button variant="ghost">
            <Download size={16} /> Hindi subtitles (.srt) for the upload
          </Button>
        </a>
      )}
    </div>
  );
}
