import { useEffect, useRef, useState } from "react";
import { Circle, Loader2, Pause, Play, RotateCcw, Square, X } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "./ui/button";
import { Label } from "./ui/input";
import { fmtClock, LiveUpload, pickFormat, type RecordKind } from "@/lib/recording";
import { cn } from "@/lib/utils";

type Phase = "setup" | "countdown" | "recording" | "paused" | "saving";

/**
 * Record the narration (audio) or the talking-head video (face-cam) straight into the project. The browser's
 * own voice processing is off: the raw sound is kept, and cleaned later (studio sound) where it can be undone.
 */
export function Recorder({
  projectId,
  kind,
  scriptUrl,
  onClose,
}: {
  projectId: string;
  kind: RecordKind;
  scriptUrl?: string;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const video = kind === "facecam";
  const preview = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const upload = useRef<LiveUpload | null>(null);
  const [cams, setCams] = useState<MediaDeviceInfo[]>([]);
  const [mics, setMics] = useState<MediaDeviceInfo[]>([]);
  const [cam, setCam] = useState("");
  const [mic, setMic] = useState("");
  const [level, setLevel] = useState(0);
  const [phase, setPhase] = useState<Phase>("setup");
  const [count, setCount] = useState(3);
  const [elapsed, setElapsed] = useState(0);
  const [bytes, setBytes] = useState({ sent: 0, pending: 0 });
  const [error, setError] = useState<string | null>(null);
  const [script, setScript] = useState<string | null>(null);
  const [prompter, setPrompter] = useState(false);
  const [speed, setSpeed] = useState(40); // teleprompter, px per second
  const prompterBox = useRef<HTMLDivElement>(null);
  const clock = useRef({ start: 0, before: 0 }); // recorded time = before + (now - start) while recording
  const { mime, ext } = pickFormat(kind);

  // ---- devices and preview
  const unsupported = !navigator.mediaDevices?.getUserMedia || !mime;
  const [opened, setOpened] = useState<MediaStream | null>(null); // the live stream, for the level meter

  // open (or reopen, after a device change) the camera / microphone
  useEffect(() => {
    if (unsupported) return;
    let stale = false;
    stream.current?.getTracks().forEach((t) => t.stop());
    navigator.mediaDevices
      .getUserMedia({
        video: video
          ? {
              deviceId: cam ? { exact: cam } : undefined,
              width: { ideal: 1920 },
              height: { ideal: 1080 },
              frameRate: { ideal: 30 },
            }
          : false,
        audio: {
          deviceId: mic ? { exact: mic } : undefined,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
          channelCount: 1,
        },
      })
      .then(async (s) => {
        if (stale) return s.getTracks().forEach((t) => t.stop());
        stream.current = s;
        if (preview.current) preview.current.srcObject = s;
        setOpened(s);
        const devices = await navigator.mediaDevices.enumerateDevices();
        setCams(devices.filter((d) => d.kind === "videoinput"));
        setMics(devices.filter((d) => d.kind === "audioinput"));
        setError(null);
      })
      .catch((e: unknown) =>
        setError(
          e instanceof DOMException && e.name === "NotAllowedError"
            ? "Allow camera and microphone access in the browser to record."
            : `Could not open the ${video ? "camera or microphone" : "microphone"}: ${String(e)}`,
        ),
      );
    return () => {
      stale = true;
    };
  }, [cam, mic, video, unsupported]);

  useEffect(
    () => () => {
      stream.current?.getTracks().forEach((t) => t.stop());
    },
    [],
  );

  // ---- microphone level
  useEffect(() => {
    if (!opened || !opened.getAudioTracks().length || typeof AudioContext === "undefined") return;
    const ctx = new AudioContext();
    const an = ctx.createAnalyser();
    an.fftSize = 1024;
    ctx.createMediaStreamSource(opened).connect(an);
    const buf = new Float32Array(an.fftSize);
    let raf = 0;
    const tick = () => {
      an.getFloatTimeDomainData(buf);
      let peak = 0;
      for (const v of buf) peak = Math.max(peak, Math.abs(v));
      setLevel(peak);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      void ctx.close();
    };
  }, [opened]);

  // ---- script for the teleprompter
  useEffect(() => {
    if (!scriptUrl) return;
    fetch(scriptUrl, { credentials: "same-origin" })
      .then((r) => (r.ok ? r.text() : null))
      .then((t) => setScript(t ? t.replace(/^#+\s*/gm, "") : null))
      .catch(() => setScript(null));
  }, [scriptUrl]);

  useEffect(() => {
    if (!prompter || phase !== "recording") return;
    let raf = 0;
    let last = performance.now();
    const step = (now: number) => {
      if (prompterBox.current) prompterBox.current.scrollTop += ((now - last) / 1000) * speed;
      last = now;
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [prompter, phase, speed]);

  // ---- timer and leaving the page mid-recording
  useEffect(() => {
    if (phase !== "recording") return;
    const t = setInterval(() => setElapsed(clock.current.before + Date.now() - clock.current.start), 250);
    return () => clearInterval(t);
  }, [phase]);

  useEffect(() => {
    if (phase !== "recording" && phase !== "paused" && phase !== "saving") return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [phase]);

  // ---- recording
  const begin = async () => {
    if (!stream.current) return;
    setError(null);
    try {
      const stamp = new Date().toISOString().slice(0, 16).replace("T", " ").replace(":", "-");
      upload.current = await LiveUpload.start(projectId, kind, `Recording ${stamp}.${ext}`, (sent, pending) =>
        setBytes({ sent, pending }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return;
    }
    setPhase("countdown");
    for (let i = 3; i > 0; i--) {
      setCount(i);
      await new Promise((r) => setTimeout(r, 1000));
    }
    const rec = new MediaRecorder(stream.current, {
      mimeType: mime,
      videoBitsPerSecond: video ? 8_000_000 : undefined,
      audioBitsPerSecond: 192_000,
    });
    rec.ondataavailable = (e) => upload.current?.push(e.data);
    recorder.current = rec;
    rec.start(2000); // a piece every 2 s, sent while recording
    clock.current = { start: Date.now(), before: 0 };
    setElapsed(0);
    if (prompterBox.current) prompterBox.current.scrollTop = 0;
    setPhase("recording");
  };

  const pause = () => {
    recorder.current?.pause();
    clock.current.before += Date.now() - clock.current.start;
    setPhase("paused");
  };

  const resume = () => {
    recorder.current?.resume();
    clock.current.start = Date.now();
    setPhase("recording");
  };

  const stopRecorder = () =>
    new Promise<void>((done) => {
      const rec = recorder.current;
      if (!rec || rec.state === "inactive") return done();
      rec.onstop = () => done();
      rec.stop();
    });

  const save = async () => {
    setPhase("saving");
    await stopRecorder();
    try {
      await upload.current?.finish();
      upload.current = null;
      await qc.invalidateQueries({ queryKey: ["projects", projectId] });
      onClose();
    } catch (e) {
      setError(`Saving failed: ${e instanceof Error ? e.message : String(e)}`);
      setPhase("paused");
    }
  };

  const retake = async () => {
    await stopRecorder();
    await upload.current?.discard();
    upload.current = null;
    setElapsed(0);
    setBytes({ sent: 0, pending: 0 });
    setPhase("setup");
  };

  const close = async () => {
    if (phase !== "setup" && !window.confirm("Throw this recording away?")) return;
    await stopRecorder();
    await upload.current?.discard();
    onClose();
  };

  const live = phase === "recording" || phase === "paused";
  const waiting = bytes.pending > 0;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={video ? "Record video" : "Record audio"}
      className="fixed inset-0 z-50 flex flex-col bg-bg/95 backdrop-blur"
    >
      <div className="flex items-center justify-between border-b border-border px-5 py-3">
        <div className="flex items-center gap-3">
          <span className="font-medium">
            {video ? "Record your talking-head video" : "Record your narration"}
          </span>
          {live && (
            <span className="flex items-center gap-2 font-mono text-sm">
              <Circle
                size={10}
                className={cn(
                  "fill-current",
                  phase === "recording" ? "animate-pulse text-danger" : "text-muted",
                )}
              />
              {fmtClock(elapsed)}
              <span className="text-xs text-muted">
                {waiting ? `sending… ${(bytes.pending / 1e6).toFixed(1)} MB` : "saved as you go"}
              </span>
            </span>
          )}
        </div>
        <Button variant="ghost" size="icon" aria-label="Close recorder" onClick={() => void close()}>
          <X size={18} />
        </Button>
      </div>

      <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-4 p-5">
        <div className="relative w-full max-w-4xl">
          {prompter && script && (
            <div
              ref={prompterBox}
              data-testid="teleprompter"
              className="absolute inset-x-0 top-0 z-10 h-40 overflow-hidden rounded-t-lg bg-black/75 px-8 py-4 text-center text-2xl leading-relaxed text-white"
            >
              <div className="whitespace-pre-wrap pb-40">{script}</div>
            </div>
          )}
          {video ? (
            <video
              ref={preview}
              autoPlay
              muted
              playsInline
              className="aspect-video w-full -scale-x-100 rounded-lg bg-black object-cover"
            />
          ) : (
            <div className="flex aspect-[3/1] w-full items-center justify-center rounded-lg bg-surface-2">
              <video ref={preview} autoPlay muted playsInline hidden />
              <span className="text-sm text-muted">Microphone</span>
            </div>
          )}
          {phase === "countdown" && (
            <div className="absolute inset-0 flex items-center justify-center text-8xl font-bold text-white drop-shadow">
              {count}
            </div>
          )}
        </div>

        <div className="flex w-full max-w-4xl items-center gap-3" aria-label="Microphone level">
          <span className="text-xs text-muted">Mic</span>
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2">
            <div
              className={cn(
                "h-full transition-[width] duration-75",
                level > 0.9 ? "bg-danger" : "bg-success",
              )}
              style={{ width: `${Math.min(100, level * 100)}%` }}
            />
          </div>
          {level > 0.9 && <span className="text-xs text-danger">too loud</span>}
        </div>

        {phase === "setup" && (
          <div className="flex w-full max-w-4xl flex-wrap items-end gap-4">
            {video && (
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="rec-cam">Camera</Label>
                <select
                  id="rec-cam"
                  className="rounded-md border border-border bg-surface px-2 py-1.5 text-sm"
                  value={cam}
                  onChange={(e) => setCam(e.target.value)}
                >
                  {cams.map((d, i) => (
                    <option key={d.deviceId} value={d.deviceId}>
                      {d.label || `Camera ${i + 1}`}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="rec-mic">Microphone</Label>
              <select
                id="rec-mic"
                className="rounded-md border border-border bg-surface px-2 py-1.5 text-sm"
                value={mic}
                onChange={(e) => setMic(e.target.value)}
              >
                {mics.map((d, i) => (
                  <option key={d.deviceId} value={d.deviceId}>
                    {d.label || `Microphone ${i + 1}`}
                  </option>
                ))}
              </select>
            </div>
            {script && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={prompter} onChange={(e) => setPrompter(e.target.checked)} />
                Teleprompter (your script, scrolling near the camera)
              </label>
            )}
          </div>
        )}

        {prompter && script && phase !== "setup" && (
          <label className="flex items-center gap-2 text-sm text-muted">
            Scroll speed
            <input
              type="range"
              min={10}
              max={120}
              value={speed}
              onChange={(e) => setSpeed(Number(e.target.value))}
              aria-label="Teleprompter speed"
            />
          </label>
        )}

        {(unsupported || error) && (
          <p className="max-w-4xl text-sm text-danger">
            {unsupported
              ? "This browser can't record here. Use a recent Chrome, Edge, Firefox or Safari."
              : error}
          </p>
        )}

        <div className="flex gap-3">
          {phase === "setup" && (
            <Button onClick={() => void begin()} disabled={unsupported || (!!error && !stream.current)}>
              <Circle size={14} className="fill-current text-danger" /> Start recording
            </Button>
          )}
          {phase === "recording" && (
            <Button variant="secondary" onClick={pause}>
              <Pause size={16} /> Pause
            </Button>
          )}
          {phase === "paused" && (
            <Button variant="secondary" onClick={resume}>
              <Play size={16} /> Resume
            </Button>
          )}
          {live && (
            <>
              <Button onClick={() => void save()}>
                <Square size={14} className="fill-current" /> Stop and use this take
              </Button>
              <Button variant="ghost" onClick={() => void retake()}>
                <RotateCcw size={16} /> Retake
              </Button>
            </>
          )}
          {phase === "saving" && (
            <Button disabled>
              <Loader2 size={16} className="animate-spin" /> Saving the last seconds…
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
