import { useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, ArrowRight, AudioLines, Check, Loader2, Play } from "lucide-react";
import { ScriptCheckPanel } from "@/components/ScriptCheckPanel";
import { ScriptLibraryPicker } from "@/components/ScriptLibraryPicker";
import { UploadSlot } from "@/components/UploadSlot";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { usePatchProject, useProject, useStartIngest, type Project } from "@/lib/projects";
import { useNarrationText, useTTS, useVoiceNarration, useVoices } from "@/lib/shots";
import { cn } from "@/lib/utils";

const STEPS = ["Script", "Narration", "Characters", "Style", "Start"] as const;

export function ProjectSetupPage() {
  const { id = "" } = useParams();
  const { data: p, isLoading, error } = useProject(id);
  const [step, setStep] = useState(0);

  if (isLoading) return <p className="text-muted">Loading…</p>;
  if (error || !p) return <p className="text-danger">{error?.message ?? "Not found"}</p>;
  if (p.status !== "draft" && p.status !== "failed") return <Navigate to={`/projects/${id}`} replace />;

  const has = (k: string) => p.assets.some((a) => a.kind === k);
  const version = !!p.source_project_id; // Hinglish version: the script is optional, the narration required
  const done = [has("script") || version, has("audio") || has("facecam"), true, true, false];

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6">
      <div className="flex items-center gap-3">
        <Link to="/projects" className="text-muted hover:text-text" aria-label="Back to projects">
          <ArrowLeft size={20} />
        </Link>
        <h1 className="truncate text-2xl font-semibold tracking-tight">{p.name}</h1>
      </div>

      <ol className="flex gap-1 overflow-x-auto">
        {STEPS.map((s, i) => (
          <li key={s} className="flex-1">
            <button
              onClick={() => setStep(i)}
              className={cn(
                "flex w-full min-w-16 flex-col gap-1.5 text-left text-xs",
                i === step ? "text-text" : "text-muted hover:text-text",
              )}
            >
              <span
                className={cn(
                  "h-1 rounded-full",
                  i === step ? "bg-accent" : done[i] ? "bg-success/60" : "bg-surface-2",
                )}
              />
              <span className="flex items-center gap-1">
                {done[i] && i !== step && <Check size={12} className="text-success" />}
                {s}
              </span>
            </button>
          </li>
        ))}
      </ol>

      <Card>
        <CardContent className="flex flex-col gap-6">
          {step === 0 && version && (
            <>
              <VersionNote p={p} />
              <UploadSlot
                projectId={p.id}
                kind="script"
                accept=".md,.txt"
                label="Hinglish script (optional)"
                hint="Helps line the English shots up with your Hinglish narration and is used for the YouTube details. Without it the English script is used."
                assets={p.assets.filter((a) => a.kind === "script")}
              />
            </>
          )}
          {step === 0 && !version && (
            <>
              <UploadSlot
                projectId={p.id}
                kind="script"
                accept=".md,.txt"
                label="Script"
                hint="The script you recorded from. Used for intent when planning shots."
                assets={p.assets.filter((a) => a.kind === "script")}
              />
              <ScriptLibraryPicker projectId={p.id} />
              <ScriptCheckPanel p={p} />
              {p.assets.some((a) => a.kind === "script") && (
                <Link to={`/projects/${p.id}/covers`} className="text-sm text-accent hover:underline">
                  Design cover photos for this script →
                </Link>
              )}
            </>
          )}
          {step === 1 && <NarrationStep p={p} />}
          {step === 2 && (
            <UploadSlot
              projectId={p.id}
              kind="character_ref"
              accept=".png,.jpg,.jpeg,.webp"
              label="Character references (optional, up to 3)"
              hint="Used to keep a recurring character consistent in AI clips."
              assets={p.assets.filter((a) => a.kind === "character_ref")}
              multiple
              max={3}
            />
          )}
          {step === 3 && <StyleStep p={p} />}
          {step === 4 && <StartStep p={p} ready={done[0] && done[1]} />}
        </CardContent>
      </Card>

      <div className="flex justify-between">
        <Button variant="ghost" disabled={step === 0} onClick={() => setStep((s) => s - 1)}>
          <ArrowLeft size={16} /> Back
        </Button>
        {step < STEPS.length - 1 && (
          <Button variant="secondary" onClick={() => setStep((s) => s + 1)}>
            Next <ArrowRight size={16} />
          </Button>
        )}
      </div>
    </div>
  );
}

function VersionNote({ p }: { p: Project }) {
  return (
    <p className="rounded-lg border border-accent/30 bg-accent/10 p-3 text-sm">
      Hinglish version of{" "}
      <Link to={`/projects/${p.source_project_id}`} className="text-accent hover:underline">
        the English video
      </Link>
      . Upload your Hinglish narration (next step) and, if you have it, the Hinglish script. After the usual
      audio clean-up and cut review, the English shots are matched to your narration and re-rendered at its
      timing: the visuals and their on-screen text stay the same, and no AI cost per shot.
    </p>
  );
}

function NarrationStep({ p }: { p: Project }) {
  const patch = usePatchProject(p.id);
  const [offset, setOffset] = useState(String(p.facecam_offset_ms));
  const hasCam = p.assets.some((a) => a.kind === "facecam");
  const scriptUrl = p.assets.find((a) => a.kind === "script")?.url;
  return (
    <>
      <UploadSlot
        projectId={p.id}
        kind="audio"
        accept=".wav,.m4a,.mp3,.webm"
        record
        scriptUrl={scriptUrl}
        label={
          p.source_project_id
            ? "Hinglish narration audio"
            : "Narration audio (optional with a talking-head video)"
        }
        hint="Your recorded voice-over. It gets cleaned and normalised to −14 LUFS. Skip it if you upload a talking-head video below: its own sound is used."
        assets={p.assets.filter((a) => a.kind === "audio")}
      />
      <VoiceNarration p={p} />
      {!p.source_project_id && <DraftNarration p={p} />}
      <UploadSlot
        projectId={p.id}
        kind="facecam"
        accept=".mp4,.mov,.webm,.mkv"
        record
        scriptUrl={scriptUrl}
        label="Talking-head video (optional — skip it for a faceless video)"
        hint="You on camera. Long videos show it as the circle (bottom-right), Shorts below the animation. On its own it is enough: its sound becomes the narration. With separate audio, record both at the same time; the same cuts are applied to it. Without it the video is faceless: the visuals use the whole frame and Shorts get more room for the animation."
        assets={p.assets.filter((a) => a.kind === "facecam")}
      />
      {hasCam && (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="offset">Face-cam offset (ms)</Label>
          <div className="flex gap-2">
            <Input
              id="offset"
              type="number"
              inputMode="numeric"
              className="max-w-40 font-mono"
              value={offset}
              onChange={(e) => setOffset(e.target.value)}
            />
            <Button
              variant="secondary"
              disabled={Number(offset) === p.facecam_offset_ms || patch.isPending}
              onClick={() => patch.mutate({ facecam_offset_ms: Math.round(Number(offset) || 0) })}
            >
              Save
            </Button>
          </div>
          <p className="text-xs text-muted">
            Positive if the video started recording before the audio. Leave 0 if they started together.
          </p>
        </div>
      )}
    </>
  );
}

function StyleStep({ p }: { p: Project }) {
  const patch = usePatchProject(p.id);
  const [notes, setNotes] = useState(p.style_notes);
  const s = p.ingest_settings;
  const [fillers, setFillers] = useState(s.fillers.join(", "));
  const [silence, setSilence] = useState(String(s.silence_ms));
  const dirty =
    notes !== p.style_notes || fillers !== s.fillers.join(", ") || Number(silence) !== s.silence_ms;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="notes">Style notes (optional)</Label>
        <textarea
          id="notes"
          rows={5}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="e.g. clean dark-mode diagrams, neon violet/cyan accents, calm documentary pacing"
          className="rounded-lg border border-border bg-surface-2 p-3 text-sm focus:border-accent focus:outline-none"
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="fillers">Filler words to remove</Label>
          <Input
            id="fillers"
            className="font-mono"
            value={fillers}
            onChange={(e) => setFillers(e.target.value)}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="silence">Shorten pauses longer than (ms)</Label>
          <Input
            id="silence"
            type="number"
            min={200}
            max={5000}
            className="font-mono"
            value={silence}
            onChange={(e) => setSilence(e.target.value)}
          />
        </div>
      </div>
      {patch.error && <p className="text-sm text-danger">{patch.error.message}</p>}
      <div className="flex justify-end">
        <Button
          variant="secondary"
          disabled={!dirty || patch.isPending}
          onClick={() =>
            patch.mutate({
              style_notes: notes,
              ingest_settings: {
                ...s,
                fillers: fillers
                  .split(",")
                  .map((f) => f.trim().toLowerCase())
                  .filter(Boolean),
                silence_ms: Number(silence) || 600,
              },
            })
          }
        >
          Save
        </Button>
      </div>
    </div>
  );
}

function StartStep({ p, ready }: { p: Project; ready: boolean }) {
  const start = useStartIngest(p.id);
  const navigate = useNavigate();
  return (
    <div className="flex flex-col items-start gap-4">
      <p className="text-sm text-muted">
        mhsquare cleans the audio, transcribes it with word timestamps, and proposes filler and silence cuts
        for you to review. Transcription runs locally and costs nothing.
      </p>
      {p.status === "failed" && p.error && (
        <p className="w-full rounded-lg border border-danger/30 bg-danger/10 p-3 font-mono text-xs text-danger">
          {p.error}
        </p>
      )}
      {!ready && (
        <p className="text-sm text-warning">
          {p.source_project_id
            ? "Upload the Hinglish narration audio first."
            : "Upload the script and the narration audio or a talking-head video first."}
        </p>
      )}
      <Button
        size="lg"
        disabled={!ready || start.isPending}
        onClick={() => start.mutate(undefined, { onSuccess: () => navigate(`/projects/${p.id}`) })}
      >
        <Play size={16} /> {p.status === "failed" ? "Retry ingest" : "Start ingest"}
      </Button>
      {start.error && <p className="text-sm text-danger">{start.error.message}</p>}
    </div>
  );
}

function DraftNarration({ p }: { p: Project }) {
  const voices = useVoices();
  const tts = useTTS(p.id);
  const [voice, setVoice] = useState("Kore");
  const running = p.ingest_step === "tts";
  const hasScript = p.assets.some((a) => a.kind === "script");
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-dashed border-border p-4">
      <div className="flex items-center gap-2 text-sm font-medium">
        <AudioLines size={16} className="text-accent-2" /> Just testing the script? Quick draft voice
      </div>
      <p className="text-xs text-muted">
        Reads your script aloud (draft quality) and uses it as the narration. Replace it with your own
        recording later.
      </p>
      <div className="flex flex-wrap gap-2">
        <select
          value={voice}
          onChange={(e) => setVoice(e.target.value)}
          className="h-10 rounded-lg border border-border bg-surface-2 px-3 text-sm"
          aria-label="Voice"
        >
          {(voices.data?.voices ?? ["Kore"]).map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        <Button
          variant="secondary"
          disabled={!hasScript || running || tts.isPending}
          onClick={() => tts.mutate(voice)}
        >
          {running ? <Loader2 size={16} className="animate-spin" /> : <AudioLines size={16} />}
          {running ? "Generating narration…" : "Generate draft narration"}
        </Button>
      </div>
      {!hasScript && <p className="text-xs text-warning">Upload the script first (step 1).</p>}
      {p.error?.startsWith("Draft narration") && <p className="text-xs text-danger">{p.error}</p>}
      {tts.error && <p className="text-xs text-danger">{tts.error.message}</p>}
    </div>
  );
}

/** Faceless videos without a recording: the script's narration read by the creator's ElevenLabs voice. */
function VoiceNarration({ p }: { p: Project }) {
  const scriptId = p.assets.find((a) => a.kind === "script")?.id;
  const info = useNarrationText(p.id, scriptId);
  const speak = useVoiceNarration(p.id);
  const [voice, setVoice] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const running = p.ingest_step === "tts";
  const d = info.data;
  const voiceId = voice ?? d?.voice_id ?? "";
  const body = text ?? d?.text ?? "";
  const lang = d?.language === "hinglish" ? "Hinglish" : "English";
  const validVoice = /^[A-Za-z0-9]{8,64}$/.test(voiceId.trim());
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-dashed border-accent/40 p-4">
      <div className="flex items-center gap-2 text-sm font-medium">
        <AudioLines size={16} className="text-accent" /> No recording? Generate the narration with your
        ElevenLabs voice
      </div>
      <p className="text-xs text-muted">
        Reads the {lang} script aloud in your voice and uses it as the narration audio. Only the spoken lines
        are read: notes, packaging and “On screen” cues are left out. Check the text first.
      </p>
      {d && !d.has_script && (
        <p className="text-xs text-warning">
          Upload the {p.source_project_id ? "Hinglish " : ""}script first (step 1).
        </p>
      )}
      {d && !d.elevenlabs_configured && (
        <p className="text-xs text-warning">
          Add your ElevenLabs API key in{" "}
          <Link to="/settings" className="underline">
            Settings
          </Link>{" "}
          first.
        </p>
      )}
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="voice-id">{lang} voice ID</Label>
        <Input
          id="voice-id"
          className="max-w-80 font-mono"
          value={voiceId}
          placeholder="ElevenLabs voice ID"
          onChange={(e) => setVoice(e.target.value)}
        />
        <p className="text-xs text-muted">
          {d?.voice_id
            ? voiceId.trim() === d.voice_id
              ? "Your default voice (Settings). Paste another ID to use a different voice."
              : "A custom voice for this video."
            : "No default voice yet: paste a voice ID, or set defaults in Settings."}
        </p>
      </div>
      {d?.has_script && (
        <div className="flex flex-col gap-1.5">
          <button
            type="button"
            className="self-start text-xs text-accent underline"
            onClick={() => setOpen(!open)}
          >
            {open ? "Hide" : "Check"} the text to read ({body.length.toLocaleString()} characters)
          </button>
          {open && (
            <textarea
              aria-label="Narration text"
              rows={12}
              value={body}
              onChange={(e) => setText(e.target.value)}
              className="rounded-lg border border-border bg-surface-2 p-3 text-sm focus:border-accent focus:outline-none"
            />
          )}
        </div>
      )}
      <div>
        <Button
          disabled={
            !d?.has_script ||
            !d.elevenlabs_configured ||
            !validVoice ||
            !body.trim() ||
            running ||
            speak.isPending
          }
          onClick={() => speak.mutate({ voice: voiceId.trim(), text: body })}
        >
          {running ? <Loader2 size={16} className="animate-spin" /> : <AudioLines size={16} />}
          {running ? "Generating narration…" : "Generate narration"}
        </Button>
      </div>
      <p className="text-xs text-muted">
        ElevenLabs charges per character, from your ElevenLabs plan. The result replaces the narration audio
        above.
      </p>
      {p.error?.startsWith("Narration failed") && <p className="text-xs text-danger">{p.error}</p>}
      {speak.error && <p className="text-xs text-danger">{speak.error.message}</p>}
    </div>
  );
}
