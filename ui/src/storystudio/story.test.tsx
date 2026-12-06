import { render, screen } from "@testing-library/react";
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
