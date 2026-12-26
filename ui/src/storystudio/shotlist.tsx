import { useState } from "react";
import { Check, Paintbrush, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useStoryMutations, type Story } from "./api";
import { usd } from "./pages";

/** The episode's cost per stage, next to the previous episode's (#191). */
export function CostCard({ st }: { st: Story }) {
  const c = st.costs;
  if (!c || !Object.keys(c.lines).length) return null;
  const prev = c.previous;
  const keys = Object.keys(c.labels).filter((k) => c.lines[k] || prev?.lines[k]);
  return (
    <Card>
      <CardContent className="flex flex-col gap-2 pt-4 text-sm">
        <span className="font-medium">Cost per stage</span>
        <table className="w-full max-w-xl text-left">
          <thead className="text-xs text-muted">
            <tr>
              <th className="py-1 font-normal">Stage</th>
              <th className="py-1 font-normal">This episode</th>
              {prev && (
                <th className="py-1 font-normal" title={prev.title}>
                  Previous episode
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {keys.map((k) => {
              const now = c.lines[k] ?? 0;
              const was = prev?.lines[k] ?? 0;
              return (
                <tr key={k} className="border-t border-border">
                  <td className="py-1">{c.labels[k] ?? k}</td>
                  <td className="py-1">{now ? usd(now) : "—"}</td>
                  {prev && (
                    <td className="py-1 text-muted">
                      {was ? usd(was) : "—"}
                      {now > 0 && was > 0 && (
                        <span className={now <= was ? " text-success" : " text-warning"}>
                          {" "}
                          ({now <= was ? "−" : "+"}
                          {usd(Math.abs(now - was))})
                        </span>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
            <tr className="border-t border-border font-medium">
              <td className="py-1">Total</td>
              <td className="py-1">{usd(st.cost_usd)}</td>
              {prev && <td className="py-1 text-muted">{usd(prev.total)}</td>}
            </tr>
          </tbody>
        </table>
        {prev && <span className="text-xs text-muted">Previous: {prev.title}</span>}
      </CardContent>
    </Card>
  );
}

/** The planned shots: read and approve before any picture is painted; afterwards, repaint chosen shots (#191). */
export function ShotListCard({ st }: { st: Story }) {
  const m = useStoryMutations(st.id);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [note, setNote] = useState("");
  const [clips, setClips] = useState<string | null>(null);
  const [subtle, setSubtle] = useState<string | null>(null);
  const list = st.shotlist ?? [];
  if (!list.length) return null;
  const pending = !!st.shotlist_pending;
  const busy = ["running", "batched"].includes(st.stages.scenes?.status ?? "");
  const locked = st.stages.scenes?.status === "approved";
  const total = list.reduce((n, sc) => n + sc.shots.filter((s) => s.same_as == null).length, 0);
  const heroes = list.reduce((n, sc) => n + sc.shots.filter((s) => s.hero).length, 0);
  const subtles = list.reduce((n, sc) => n + sc.shots.filter((s) => s.subtle).length, 0);
  const err = m.approveShotlist.error ?? m.repaint.error ?? m.setClips.error ?? m.run.error;
  const toggle = (ref: string) => {
    const next = new Set(picked);
    if (next.has(ref)) next.delete(ref);
    else next.add(ref);
    setPicked(next);
  };
  return (
    <Card>
      <CardContent className="flex flex-col gap-3 pt-4 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">Shot list</span>
          <span className="text-xs text-muted">
            {total} new pictures · {heroes} animated clip{heroes === 1 ? "" : "s"} · {subtles} small-movement
            clip
            {subtles === 1 ? "" : "s"}
          </span>
          <label className="ml-auto flex items-center gap-2 text-xs text-muted">
            Clips this episode
            <Input
              type="number"
              min={0}
              max={6}
              className="h-8 w-16"
              value={clips ?? String(st.clips_per_episode ?? 3)}
              onChange={(e) => setClips(e.target.value)}
              onBlur={() => {
                if (clips !== null && Number(clips) !== st.clips_per_episode)
                  m.setClips.mutate({ clips: Number(clips) }, { onSuccess: () => setClips(null) });
              }}
              disabled={locked}
            />
          </label>
          <label className="flex items-center gap-2 text-xs text-muted">
            Small movements
            <Input
              type="number"
              min={0}
              max={10}
              className="h-8 w-16"
              value={subtle ?? String(st.subtle_clips ?? 4)}
              onChange={(e) => setSubtle(e.target.value)}
              onBlur={() => {
                if (subtle !== null && Number(subtle) !== st.subtle_clips)
                  m.setClips.mutate(
                    { clips: st.clips_per_episode ?? 3, subtle: Number(subtle) },
                    { onSuccess: () => setSubtle(null) },
                  );
              }}
              disabled={locked}
            />
          </label>
          {pending && (
            <Button
              variant="success"
              disabled={busy || m.approveShotlist.isPending}
              onClick={() => m.approveShotlist.mutate()}
            >
              <Check size={16} /> Approve shot list & paint
            </Button>
          )}
        </div>
        {pending && (
          <p className="text-xs text-muted">
            Nothing is painted yet. Read the shots; approve to paint them all (as one half-price batch when
            the batch setting is on). Clips go at the hook, the turn and the climax; small movements (5 s,
            about $0.18 each) are spread through the middle and are made only while every picture is still
            paid for.
          </p>
        )}
        {!pending && !locked && (
          <div className="flex flex-wrap items-center gap-2">
            <Input
              placeholder="Note for the repaint, e.g. “Papa has a moustache, no beard”"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="h-9 max-w-md"
            />
            <Button
              size="sm"
              variant="secondary"
              disabled={!picked.size || busy || m.repaint.isPending}
              onClick={() =>
                m.repaint.mutate(
                  { shots: [...picked], note },
                  {
                    onSuccess: (r) => {
                      setPicked(new Set());
                      if (r.marked.length) m.run.mutate({ stage: "scenes" });
                    },
                  },
                )
              }
            >
              <Paintbrush size={14} /> Repaint {picked.size || ""} selected
            </Button>
            {m.repaint.data?.capped.length ? (
              <span className="text-xs text-warning">
                {m.repaint.data.capped.join(", ")} kept: already painted {m.repaint.data.cap} times
              </span>
            ) : null}
          </div>
        )}
        {err && <p className="text-danger">{err.message}</p>}
        <div className="flex flex-col gap-3">
          {list.map((sc) => (
            <div key={sc.scene} className="flex flex-col gap-1">
              <span className="text-xs font-medium text-muted">Scene {sc.scene + 1}</span>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {sc.shots
                  .filter((s) => s.same_as == null)
                  .map((s) => {
                    const ref = `${sc.scene}:${s.k}`;
                    return (
                      <div
                        key={ref}
                        className="flex flex-col gap-1 rounded-lg border border-border bg-surface-2 p-2"
                      >
                        {s.url ? (
                          <img src={s.url} alt={s.picture} className="w-full rounded-md" loading="lazy" />
                        ) : null}
                        <div className="flex items-center gap-2 text-xs text-muted">
                          <span>{s.camera}</span>
                          {s.hero && (
                            <span className="flex items-center gap-1 text-accent-2">
                              <Sparkles size={12} /> clip
                            </span>
                          )}
                          {s.subtle && (
                            <span className="flex items-center gap-1 text-accent-2">
                              <Sparkles size={12} /> small movement
                            </span>
                          )}
                          {s.flashback && <span>flashback</span>}
                          {(s.paints ?? 0) > 1 && <span>painted {s.paints}×</span>}
                          {s.reused && <span className="text-warning">kept an earlier picture</span>}
                          {!pending && !locked && s.url && (
                            <label className="ml-auto flex items-center gap-1">
                              <input
                                type="checkbox"
                                checked={picked.has(ref)}
                                onChange={() => toggle(ref)}
                                aria-label={`Repaint scene ${sc.scene + 1} shot ${s.k + 1}`}
                              />
                              repaint
                            </label>
                          )}
                        </div>
                        <p className="text-xs">{s.picture}</p>
                        {s.safe_changes?.length ? (
                          <p className="text-xs text-muted">Reworded: {s.safe_changes.join("; ")}</p>
                        ) : null}
                      </div>
                    );
                  })}
              </div>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
