import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { Recorder } from "@/components/Recorder";
import { fmtClock, LiveUpload } from "@/lib/recording";

afterEach(() => vi.restoreAllMocks());

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

it("streams pieces in order, resumes after a dropped connection, then completes", async () => {
  let received = 0;
  let dropOnce = true;
  const calls: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push(`${method} ${url.replace("/api", "")}`);
    if (url.endsWith("/projects/p1/uploads")) {
      expect(JSON.parse(String(init?.body))).toMatchObject({ kind: "facecam", live: true });
      return json({ id: "u1", received: 0, size: 1, kind: "facecam", chunk_size: 1 });
    }
    if (method === "PUT") {
      const n = (init?.body as Blob).size;
      expect(url).toContain(`offset=${received}`);
      received += n;
      if (dropOnce && received > 5) {
        dropOnce = false; // the server got it, but the reply was lost
        throw new TypeError("network down");
      }
      return json({ id: "u1", received });
    }
    if (method === "GET") return json({ id: "u1", received });
    if (url.endsWith("/complete")) return json({ id: "a1", kind: "facecam" });
    return json({});
  });
  vi.spyOn(globalThis, "setTimeout").mockImplementation(((fn: () => void) => {
    fn();
    return 0;
  }) as unknown as typeof setTimeout);

  const seen: number[] = [];
  const up = await LiveUpload.start("p1", "facecam", "Recording.webm", (sent) => seen.push(sent));
  up.push(new Blob(["abc"]));
  up.push(new Blob(["defg"]));
  up.push(new Blob(["hi"]));
  const asset = await up.finish();
  expect(asset).toMatchObject({ id: "a1" });
  expect(received).toBe(9); // every byte once, in order — the lost reply was not sent twice
  expect(calls.at(-1)).toBe("POST /uploads/u1/complete");
  expect(seen.at(-1)).toBe(9);
});

it("a retake discards the recording on the server", async () => {
  const fetchMock = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input, init) =>
      String(input).endsWith("/uploads")
        ? json({ id: "u9", received: 0 })
        : init?.method === "DELETE"
          ? new Response(null, { status: 204 })
          : json({}),
    );
  const up = await LiveUpload.start("p1", "audio", "r.webm");
  await up.discard();
  expect(fetchMock).toHaveBeenLastCalledWith(
    "/api/uploads/u9",
    expect.objectContaining({ method: "DELETE" }),
  );
});

it("says so when the browser cannot record", () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Recorder projectId="p1" kind="facecam" onClose={() => {}} />
    </QueryClientProvider>,
  );
  expect(screen.getByRole("dialog", { name: "Record video" })).toBeInTheDocument();
  expect(screen.getByText(/can't record here/)).toBeInTheDocument();
});

it("formats the recording clock", () => {
  expect(fmtClock(65_000)).toBe("1:05");
  expect(fmtClock(3_725_000)).toBe("1:02:05");
});
