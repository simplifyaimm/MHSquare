import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { AppShell } from "@/components/AppShell";
import { KidsHomePage, KidsWorkspacePage } from "./pages";
import { STAGES, type Episode } from "./api";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

const me = { user: { id: "u1", email: "me@example.com" }, csrf_token: "t" };

function mockApi(routes: Record<string, unknown>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const path = String(input).replace(/^\/api/, "");
    const body = path in routes ? routes[path] : {};
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
}

function renderAt(path: string, ui: React.ReactNode, routePath = path) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path={routePath} element={ui} />
          <Route path="*" element={<p>elsewhere</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it("offers to create the series when there is none", async () => {
  mockApi({ "/kids/series": [] });
  renderAt("/kids", <KidsHomePage />);
  expect(await screen.findByText("Start the kids series")).toBeInTheDocument();
});

it("shows the stage stepper with later stages locked", async () => {
  const stages = Object.fromEntries(STAGES.map((s, i) => [s, { status: i === 0 ? "ready" : "locked" }]));
  const ep: Episode = {
    id: "e1", series_id: "s1", number: 1, title_en: "", title_hi: "", topic: "Bees", format: "story", objective: "", theme: null,
    stage: "idea", stages: stages as Episode["stages"], budget_usd: 5, cost_usd: 0, paused: null, updated_at: null,
  }; // prettier-ignore
  mockApi({
    "/kids/episodes/e1/detail": {
      ...ep,
      outputs: {},
      scenes: [],
      lines: [],
      shots: [],
      renders: [],
      shorts: { status: null, error: null, items: [] },
    },
    "/kids/episodes/e1/cost": { spent_usd: 0, budget_usd: 5, remaining_usd: 5, by: [] },
  });
  renderAt("/kids/episodes/e1", <KidsWorkspacePage />, "/kids/episodes/:id");
  expect(await screen.findByText("#1 Bees")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Story outline/ })).toBeDisabled();
  expect(screen.getByRole("button", { name: /Get 5 ideas from Opus/ })).toBeEnabled();
});

it("keeps the Tech navigation by default and remembers the Kids choice", async () => {
  mockApi({ "/auth/me": me });
  renderAt("/projects", <AppShell />, "*");
  expect(await screen.findAllByText("Projects")).not.toHaveLength(0);
  const kidsTabs = screen.getAllByRole("tab", { name: "Kids" });
  await userEvent.click(kidsTabs[0]);
  expect(localStorage.getItem("mh.section.u1")).toBe("kids");
});
