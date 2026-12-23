import { useState } from "react";
import { CalendarDays, Plus, Settings2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  useSaveStorySettings,
  useStorySettings,
  type FestivalAlert,
  type FormatPlan,
  type StorySettings,
} from "./api";

/** The Stories channel's strategy (decision #189): format mix, festival calendar, competitor titles. */

const STATUS: Record<FestivalAlert["status"], string> = {
  due: "make it now: the 2–3 week window is open",
  soon: "the window opens soon",
  late: "the window has passed: publish as soon as you can",
  later: "later",
};

/** The format the mix suggests next, and a warning when the chosen one goes against it. */
export function FormatAdvice({
  plan,
  format,
  labels,
  onUse,
}: {
  plan?: FormatPlan;
  format: string;
  labels: Record<string, string>;
  onUse: (k: string) => void;
}) {
  if (!plan) return null;
  const short = (k: string) => (labels[k] ?? k).split(" (")[0];
  const warn = plan.warnings[format];
  return (
    <div className="flex flex-col gap-1 text-xs">
      <span className="text-muted">
        Suggested next: <b className="text-foreground">{short(plan.suggested)}</b> ({plan.why}
        {plan.window ? `; last ${plan.window}: ` : ""}
        {plan.window
          ? Object.entries(plan.mix)
              .map(([k, pct]) => `${short(k)} ${plan.counts[k] ?? 0} (mix ${pct}%)`)
              .join(", ")
          : ""}
        )
        {plan.suggested !== format && (
          <button type="button" className="ml-2 text-accent underline" onClick={() => onUse(plan.suggested)}>
            use it
          </button>
        )}
      </span>
      {warn && (
        <span className="text-warning">
          ⚠ {short(format)} {warn}
        </span>
      )}
    </div>
  );
}

export function FestivalAlerts({ plan }: { plan?: FormatPlan }) {
  const shown = (plan?.festivals ?? []).filter((a) => a.status !== "later");
  if (!shown.length) return null;
  return (
    <Card className="border-accent/40">
      <CardContent className="flex flex-col gap-1 text-sm">
        <span className="flex items-center gap-2 font-medium">
          <CalendarDays size={16} /> Devotional episodes due
        </span>
        {shown.map((a) => (
          <span key={a.name + a.date} className={a.planned ? "text-muted" : undefined}>
            {a.name} on {a.date}: publish a devotional katha between {a.from} and {a.to} —{" "}
            {a.planned ? "one is already started" : STATUS[a.status]}
          </span>
        ))}
      </CardContent>
    </Card>
  );
}

export function StorySettingsCard() {
  const q = useStorySettings();
  if (!q.data?.values) return null;
  // the editor starts from the saved values; a save reloads them and starts it afresh
  return <SettingsEditor key={JSON.stringify(q.data.values)} s={q.data} />;
}

function SettingsEditor({ s }: { s: StorySettings }) {
  const save = useSaveStorySettings();
  const v = s.values;
  const [open, setOpen] = useState(false);
  const [mix, setMix] = useState<Record<string, number>>(v["story.format_mix"]);
  const [def, setDef] = useState(v["story.default_format"]);
  const [fests, setFests] = useState(v["story.festivals"]);
  const [titles, setTitles] = useState(v["story.competitor_titles"].join("\n"));
  const labels = s.labels;
  const total = Object.values(mix).reduce((a, b) => a + (b || 0), 0);
  const submit = () =>
    save.mutate({
      "story.format_mix": mix,
      "story.default_format": def,
      "story.festivals": fests.filter((f) => f.name.trim() && f.date),
      "story.competitor_titles": titles
        .split("\n")
        .map((t) => t.trim())
        .filter(Boolean),
    });
  return (
    <Card>
      <CardHeader className="flex flex-row items-center">
        <CardTitle className="flex items-center gap-2">
          <Settings2 size={18} /> Channel strategy
        </CardTitle>
        <Button variant="ghost" className="ml-auto" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Edit"}
        </Button>
      </CardHeader>
      {open && (
        <CardContent className="flex flex-col gap-4 text-sm">
          <section className="flex flex-col gap-2">
            <span className="font-medium">Format mix (share of episodes; 0 = off)</span>
            {Object.keys(mix).map((k) => (
              <label key={k} className="flex items-center gap-3">
                <Input
                  type="number"
                  min={0}
                  max={100}
                  aria-label={`Share of ${k}`}
                  value={mix[k]}
                  onChange={(e) => setMix({ ...mix, [k]: Math.max(0, +e.target.value) })}
                  className="h-8 w-20"
                />
                <span className="w-10 text-right text-muted">
                  {total ? Math.round(((mix[k] || 0) * 100) / total) : 0}%
                </span>
                <span>{labels[k] ?? k}</span>
              </label>
            ))}
            <label className="flex items-center gap-2">
              New episodes start as
              <select
                aria-label="Default format"
                className="h-8 rounded-lg border border-border bg-surface-2 px-2"
                value={def}
                onChange={(e) => setDef(e.target.value)}
              >
                {Object.keys(mix)
                  .filter((k) => mix[k] > 0 && !labels[k]?.includes("not made yet"))
                  .map((k) => (
                    <option key={k} value={k}>
                      {(labels[k] ?? k).split(" (")[0]}
                    </option>
                  ))}
              </select>
            </label>
          </section>

          <section className="flex flex-col gap-2">
            <span className="font-medium">
              Festival calendar (a devotional katha is due 2–3 weeks before)
            </span>
            {fests.map((f, i) => (
              <div key={i} className="flex items-center gap-2">
                <Input
                  aria-label="Festival name"
                  value={f.name}
                  placeholder="दिवाली"
                  onChange={(e) =>
                    setFests(fests.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))
                  }
                  className="h-8 w-48"
                />
                <Input
                  type="date"
                  aria-label="Festival date"
                  value={f.date}
                  onChange={(e) =>
                    setFests(fests.map((x, j) => (j === i ? { ...x, date: e.target.value } : x)))
                  }
                  className="h-8 w-44"
                />
                <Button
                  variant="ghost"
                  aria-label="Remove festival"
                  onClick={() => setFests(fests.filter((_, j) => j !== i))}
                >
                  <Trash2 size={14} />
                </Button>
              </div>
            ))}
            <Button
              variant="ghost"
              className="self-start"
              onClick={() => setFests([...fests, { name: "", date: "" }])}
            >
              <Plus size={14} /> Add festival
            </Button>
          </section>

          <section className="flex flex-col gap-2">
            <span className="font-medium">
              Competitor titles (premise research: one per line; a premise that copies one is refused)
            </span>
            <textarea
              aria-label="Competitor titles"
              value={titles}
              onChange={(e) => setTitles(e.target.value)}
              rows={5}
              className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm focus:border-accent focus:outline-none"
              placeholder="Paste titles of other channels' videos, one per line"
            />
          </section>

          <div className="flex items-center gap-3">
            <Button onClick={submit} disabled={save.isPending}>
              Save
            </Button>
            {save.isSuccess && !save.isPending && <span className="text-success">Saved.</span>}
            {save.error && <span className="text-danger">{save.error.message}</span>}
          </div>
        </CardContent>
      )}
    </Card>
  );
}
