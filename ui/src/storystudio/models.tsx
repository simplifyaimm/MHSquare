import { useState } from "react";
import { Cpu, FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  type ModelRoute,
  type StorySettings,
  type StorySummary,
  useBlindTestMutations,
  useBlindTests,
  useSaveStorySettings,
  useStorySettings,
} from "./api";

const STAGE_NAMES: Record<string, string> = {
  premise: "Premises",
  outline: "Outline",
  screenplay: "Screenplay (with reviews and rewrites)",
  scenes: "Scenes",
  hero: "Hero moments",
  illustrate: "Storyboard",
  publish: "Titles and description",
  pictures: "Scene pictures",
  thumbnails: "Outfits and thumbnails",
};
const PROVIDER_NAMES: Record<string, string> = {
  anthropic: "Anthropic API",
  gemini: "Gemini API",
  sarvam: "Sarvam",
  openrouter: "OpenRouter (old route)",
};
const PICTURE = new Set(["pictures", "thumbnails"]);
const field = "h-8 rounded-lg border border-border bg-surface-2 px-2 text-sm";

/** Which provider and model each Story stage uses, and which may wait for a half-price batch (decision #190). */
export function ModelRoutesCard() {
  const q = useStorySettings();
  if (!q.data?.values) return null;
  return <RoutesEditor key={JSON.stringify(q.data.values["story.models"])} s={q.data} />;
}

function RoutesEditor({ s }: { s: StorySettings }) {
  const save = useSaveStorySettings();
  const [open, setOpen] = useState(false);
  const [routes, setRoutes] = useState<Record<string, ModelRoute>>(
    (s.values["story.models"] as Record<string, ModelRoute>) ?? {},
  );
  const stages = s.route_stages ?? Object.keys(routes);
  const keys = s.keys ?? {};
  const set = (stage: string, r: Partial<ModelRoute>) =>
    setRoutes({ ...routes, [stage]: { ...routes[stage], ...r } });
  return (
    <Card>
      <CardHeader className="flex flex-row items-center">
        <CardTitle className="flex items-center gap-2">
          <Cpu size={18} /> Models and batches
        </CardTitle>
        <Button variant="ghost" className="ml-auto" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Edit"}
        </Button>
      </CardHeader>
      {open && (
        <CardContent className="flex flex-col gap-3 text-sm">
          <p className="text-muted">
            Keys come from Settings → AI providers. A batch costs half and usually returns within a few hours;
            the episode waits and then carries on by itself. If a direct provider is down, the old OpenRouter
            route is used.
          </p>
          {stages.map((stage) => {
            const r = routes[stage] ?? { provider: "openrouter", model: "", batch: false };
            const providers = (s.providers ?? []).filter(
              (p) => !PICTURE.has(stage) || p === "gemini" || p === "openrouter",
            );
            const canBatch =
              stage !== "thumbnails" &&
              (PICTURE.has(stage) ? r.provider === "gemini" : r.provider === "anthropic");
            return (
              <div key={stage} className="flex flex-wrap items-center gap-2">
                <span className="w-56">{STAGE_NAMES[stage] ?? stage}</span>
                <select
                  aria-label={`Provider for ${stage}`}
                  className={field}
                  value={r.provider}
                  onChange={(e) => set(stage, { provider: e.target.value, batch: false })}
                >
                  {providers.map((p) => (
                    <option key={p} value={p}>
                      {PROVIDER_NAMES[p] ?? p}
                      {keys[p] === false ? " (no key)" : ""}
                    </option>
                  ))}
                </select>
                {r.provider !== "openrouter" && (
                  <Input
                    aria-label={`Model for ${stage}`}
                    value={r.model}
                    onChange={(e) => set(stage, { model: e.target.value.trim() })}
                    className="h-8 w-56"
                  />
                )}
                <label className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    aria-label={`Batch ${stage}`}
                    checked={r.batch && canBatch}
                    disabled={!canBatch}
                    onChange={(e) => set(stage, { batch: e.target.checked })}
                  />
                  batch (half price)
                </label>
              </div>
            );
          })}
          <div className="flex items-center gap-3">
            <Button onClick={() => save.mutate({ "story.models": routes })} disabled={save.isPending}>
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

const TEST_STAGES = ["premise", "outline", "screenplay", "illustrate", "publish"];

/** The same task on several models; answers shown as A, B, C, with the models told only after the pick. */
export function BlindTestCard({ stories }: { stories: StorySummary[] }) {
  const tests = useBlindTests();
  const m = useBlindTestMutations();
  const settings = useStorySettings();
  const [open, setOpen] = useState(false);
  const [story, setStory] = useState("");
  const [stage, setStage] = useState("premise");
  const models = (settings.data?.values?.["story.blind_test_models"] as ModelRoute[] | undefined) ?? [];
  const latest = Array.isArray(tests.data) ? tests.data[0] : undefined;
  return (
    <Card>
      <CardHeader className="flex flex-row items-center">
        <CardTitle className="flex items-center gap-2">
          <FlaskConical size={18} /> Blind model test
        </CardTitle>
        <Button variant="ghost" className="ml-auto" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Open"}
        </Button>
      </CardHeader>
      {open && (
        <CardContent className="flex flex-col gap-3 text-sm">
          <p className="text-muted">
            Runs an episode&apos;s last real prompt for a stage on{" "}
            {models.map((x) => x.model).join(", ") || "the test models"}. Costs a few cents to about $1; not
            charged to the episode.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Episode to test"
              className={field}
              value={story}
              onChange={(e) => setStory(e.target.value)}
            >
              <option value="">Choose an episode</option>
              {stories.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title || "Untitled"}
                </option>
              ))}
            </select>
            <select
              aria-label="Stage to test"
              className={field}
              value={stage}
              onChange={(e) => setStage(e.target.value)}
            >
              {TEST_STAGES.map((x) => (
                <option key={x} value={x}>
                  {STAGE_NAMES[x] ?? x}
                </option>
              ))}
            </select>
            <Button
              disabled={!story || m.start.isPending}
              onClick={() => m.start.mutate({ story_id: story, stage })}
            >
              Run test
            </Button>
            {m.start.error && <span className="text-danger">{m.start.error.message}</span>}
          </div>
          {latest && (
            <div className="flex flex-col gap-2">
              <span className="font-medium">
                {latest.story_title} · {STAGE_NAMES[latest.stage] ?? latest.stage}
                {latest.status === "running" && " · asking the models…"}
              </span>
              <div className="grid gap-3 lg:grid-cols-3">
                {latest.answers.map((a) => (
                  <div
                    key={a.label}
                    className="flex flex-col gap-2 rounded-lg border border-border bg-surface-2 p-3"
                  >
                    <div className="flex items-center gap-2">
                      <span className="text-base font-semibold">{a.label}</span>
                      {a.model && (
                        <span className="text-xs text-muted">
                          {a.model} · ${(a.cost_usd ?? 0).toFixed(3)}
                        </span>
                      )}
                      {latest.picked === a.label && <span className="text-xs text-success">your pick</span>}
                    </div>
                    {a.error ? (
                      <p className="text-danger">{a.error}</p>
                    ) : (
                      <pre className="max-h-96 overflow-auto whitespace-pre-wrap text-xs">{a.text}</pre>
                    )}
                    {latest.status === "done" && !latest.picked && !a.error && (
                      <Button
                        variant="secondary"
                        onClick={() => m.pick.mutate({ id: latest.id, label: a.label })}
                      >
                        This one is best
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      )}
    </Card>
  );
}
