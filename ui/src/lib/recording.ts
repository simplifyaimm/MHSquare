import { api } from "./api";
import type { Asset } from "./projects";

export type RecordKind = "audio" | "facecam";

type UploadState = { id: string; received: number };

/** The best format this browser can record, and the file extension the server expects for it. */
export function pickFormat(kind: RecordKind): { mime: string; ext: string } {
  const video = ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm", "video/mp4"];
  const audio = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
  const ok = (m: string) => typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(m);
  const mime = (kind === "facecam" ? video : audio).find(ok) ?? "";
  const ext = mime.includes("mp4") ? (kind === "facecam" ? "mp4" : "m4a") : "webm";
  return { mime, ext };
}

/**
 * Streams a recording to the server while it is being recorded: each piece MediaRecorder hands over is sent
 * in order (retried on a network blip, resuming from what the server has), so stopping only waits for the
 * last few seconds, and a crashed tab loses at most those.
 */
export class LiveUpload {
  private queue: Blob[] = [];
  private sending: Promise<void> | null = null;
  private state: UploadState | null = null;
  private failed: Error | null = null;
  sent = 0;

  private constructor(private readonly onProgress?: (sentBytes: number, pendingBytes: number) => void) {}

  static async start(
    projectId: string,
    kind: RecordKind,
    filename: string,
    onProgress?: (sentBytes: number, pendingBytes: number) => void,
  ): Promise<LiveUpload> {
    const u = new LiveUpload(onProgress);
    const r = await api<UploadState>(`/projects/${projectId}/uploads`, {
      method: "POST",
      body: JSON.stringify({ kind, filename, size: 1, live: true }),
    });
    u.state = { id: r.id, received: r.received };
    return u;
  }

  get id() {
    return this.state?.id ?? "";
  }

  push(piece: Blob) {
    if (!piece.size) return;
    this.queue.push(piece);
    this.report();
    this.sending ??= this.drain().finally(() => (this.sending = null));
  }

  private pending() {
    return this.queue.reduce((n, b) => n + b.size, 0);
  }

  private report() {
    this.onProgress?.(this.sent, this.pending());
  }

  private async drain() {
    while (this.queue.length && this.state) {
      const piece = this.queue[0];
      let tries = 0;
      for (;;) {
        try {
          const r = await api<UploadState>(`/uploads/${this.state.id}?offset=${this.state.received}`, {
            method: "PUT",
            body: piece,
            headers: { "Content-Type": "application/octet-stream" },
          });
          this.state.received = r.received;
          break;
        } catch (e) {
          if (++tries > 6) {
            this.failed = e instanceof Error ? e : new Error(String(e));
            throw this.failed;
          }
          await new Promise((res) => setTimeout(res, 300 * 2 ** tries));
          // the piece may have arrived before the connection dropped: ask where the server is
          const s = await api<UploadState>(`/uploads/${this.state.id}`).catch(() => null);
          if (s && s.received > this.state.received) {
            this.state.received = s.received;
            break;
          }
        }
      }
      this.queue.shift();
      this.sent += piece.size;
      this.report();
    }
  }

  /** Wait for every piece, then turn the recording into the project's audio / face-cam. */
  async finish(): Promise<Asset> {
    if (this.sending) await this.sending;
    if (this.queue.length) {
      this.sending = this.drain();
      await this.sending;
    }
    if (this.failed) throw this.failed;
    return api<Asset>(`/uploads/${this.id}/complete`, { method: "POST" });
  }

  /** Throw the recording away (a retake, or closing without keeping it). */
  async discard() {
    this.queue = [];
    const id = this.id;
    this.state = null;
    if (id) await api<void>(`/uploads/${id}`, { method: "DELETE" }).catch(() => undefined);
  }
}

export function fmtClock(ms: number) {
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}
