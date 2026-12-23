import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { StoriesHomePage } from "./pages";
import { StoryWorkspacePage } from "./workspace";
import { STAGES } from "./api";

afterEach(() => vi.restoreAllMocks());

function mockApi(routes: Record<string, unknown>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const path = String(input).replace(/^\/api/, "");
    return new Response(JSON.stringify(path in routes ? routes[path] : {}), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
}

function renderAt(path: string, routePath: string, ui: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path={routePath} element={ui} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const emptyLib = {
  characters: [],
  locations: [],
  sarvam_configured: false,
  voices: [],
  survey: {},
  templates: [],
  character_schema: { properties: {}, "x-palette": { skin: {}, hair: {}, cloth: {} } },
};

it("guides setup: starter cast and the Sarvam key", async () => {
  mockApi({ "/story/library": emptyLib, "/story/stories": [] });
  renderAt("/stories", "/stories", <StoriesHomePage />);
  expect(await screen.findByRole("button", { name: /add the starter cast/i })).toBeInTheDocument();
  expect(screen.getByText(/add the Sarvam API key/i)).toBeInTheDocument();
});

it("shows premises with originality blocks and later stages locked", async () => {
  const stages = Object.fromEntries(STAGES.map((s, i) => [s, { status: i === 0 ? "review" : "locked" }]));
  mockApi({
    "/story/stories/x1": {
      id: "x1", title: "", target_s: 30, brief: "", stage: "premise", stages, cost_usd: 0.01, budget_usd: 4,
      finished: false, created_at: null, final_url: null, animatic_url: null, premise: {},
      premises: [
        { title: "दीये की कीमत", logline: "Raju breaks Dadi's old diya.", hook: "A crash.", genre: "festival story",
          originality: { ok: true, reasons: [], closest: null, score: 0 } },
        { title: "भेस", logline: "A rich man in disguise.", hook: "?", genre: "rich/poor",
          originality: { ok: false, reasons: ["overused formula"], closest: null, score: 0 } },
      ],
      outline: {}, screenplay: {}, judge: {}, meta: {}, lines: [], scenes: [], estimates: {}, final_download: null, srt_url: null,
    }, // prettier-ignore
  });
  renderAt("/stories/x1", "/stories/:id", <StoryWorkspacePage />);
  expect(await screen.findByText("दीये की कीमत")).toBeInTheDocument();
  expect(screen.getByText("blocked")).toBeInTheDocument();
  expect(screen.getByText("overused formula")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /final video/i })).toBeDisabled();
});

it("the publish pack shows scored titles, the mobile cut, thumbnails and Shorts; choosing a thumbnail saves it", async () => {
  const stages = Object.fromEntries(
    STAGES.map((s) => [s, { status: s === "publish" ? "review" : "approved" }]),
  );
  const long = "जिसे भिखारन समझकर भगाया, वही निकली पूरे होटल की मालकिन! | Hindi Kahani";
  const fetch = mockApi({
    "/story/stories/p1": {
      id: "p1", title: "t", target_s: 1200, brief: "", stage: "publish", stages, cost_usd: 3.4, budget_usd: 4,
      finished: true, created_at: null, final_url: "/v.mp4", animatic_url: null, premise: {}, premises: [],
      outline: {}, screenplay: {}, judge: {}, meta: {}, lines: [], scenes: [], estimates: {}, final_download: null,
      srt_url: "/s.srt",
      publish: {
        titles: [{ text: long, ctr: 8, why: "insult ↔ power" }, { text: "दूसरा", ctr: 6, why: "" }],
        title: long, description: "एक बड़ी शादी…", chapters_text: "0:00 शुरुआत\n1:07 मजबूरी", tags: ["hindi kahani"],
        hashtags: ["#hindikahani"], thumb: 0, check: null, full_description: "एक बड़ी शादी…",
        thumbs: [0, 1, 2].map((i) => ({ idea: `idea ${i}`, headline: "h", sub: "s", source: "ai", url: `/t${i}.jpg`, download: `/d${i}` })),
        shorts: [{ n: 1, title: "अम्मा का सच #shorts", hook: "h", start: 731, end: 780, url: "/sh1.mp4", download: "/sd1" }],
      },
    }, // prettier-ignore
  });
  renderAt("/stories/p1", "/stories/:id", <StoryWorkspacePage />);
  expect(await screen.findByText("CTR 8/10")).toBeInTheDocument();
  expect(screen.getByText(/^Phones show:/).querySelector("span")?.textContent).toBe(long.slice(0, 45));
  expect(screen.getByText("49 s · from 12:11")).toBeInTheDocument();
  screen.getByRole("button", { name: "Choose thumbnail 3" }).click();
  await vi.waitFor(() =>
    expect(
      fetch.mock.calls.some(
        ([u, init]) =>
          String(u).endsWith("/story/stories/p1/publish") && (init as RequestInit)?.body === '{"thumb":2}',
      ),
    ).toBe(true),
  );
});

it("suggests the next format from the channel mix, warns against it and flags festivals (decision #189)", async () => {
  const plan = {
    mix: { first_person_mystery: 65, devotional_katha: 25, dialogue_drama: 10 },
    counts: { first_person_mystery: 6 },
    window: 6,
    suggested: "devotional_katha",
    why: "the most behind its share of the mix",
    default: "first_person_mystery",
    warnings: { first_person_mystery: "would make 7 of the last 7 episodes (100%); the mix says 65%" },
    festivals: [
      {
        name: "दिवाली",
        date: "2027-10-29",
        from: "2027-10-08",
        to: "2027-10-15",
        status: "due",
        planned: false,
      },
      {
        name: "होली",
        date: "2028-03-11",
        from: "2028-02-19",
        to: "2028-02-26",
        status: "later",
        planned: false,
      },
    ],
  };
  mockApi({
    "/story/library": {
      ...emptyLib,
      formats: {
        first_person_mystery: "Village mystery (a man remembers)",
        devotional_katha: "Devotional katha (a devotee tested)",
        dialogue_drama: "Dialogue drama (a wrong)",
      },
      default_format: "first_person_mystery",
      format_plan: plan,
      lengths: { devotional_katha: [720, 1080, 1500] },
      default_length: { devotional_katha: 1080 },
    },
    "/story/stories": [],
  });
  renderAt("/stories", "/stories", <StoriesHomePage />);
  expect(await screen.findByText(/Suggested next:/)).toBeInTheDocument();
  expect(screen.getByText(/would make 7 of the last 7/)).toBeInTheDocument();
  expect(screen.getByText(/दिवाली on 2027-10-29/)).toBeInTheDocument();
  expect(screen.queryByText(/होली/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /use it/i }));
  expect(screen.getByLabelText("Format")).toHaveValue("devotional_katha");
  expect(screen.getByLabelText("Length")).toHaveValue("1080");
  expect(screen.getByRole("option", { name: "25 min episode" })).toBeInTheDocument();
  expect(screen.queryByText(/would make 7/)).not.toBeInTheDocument();
});
