import { Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { RequireAuth } from "./lib/auth";
import { LoginPage } from "./pages/Login";
import { BrandPage } from "./pages/Brand";
import { CoversPage } from "./pages/Covers";
import { ShortsPage } from "./pages/Shorts";
import { PlaceholderPage } from "./pages/Placeholder";
import { ProjectDetailPage } from "./pages/ProjectDetail";
import { ProjectSetupPage } from "./pages/ProjectSetup";
import { ProjectsPage } from "./pages/Projects";
import { SettingsPage } from "./pages/Settings";
import { TopicsPage } from "./pages/Topics";
import { KidsBiblePage, KidsHomePage, KidsWorkspacePage } from "./kidsniche/pages";
import { HomeRedirect } from "./kidsniche/section";
import { StoriesHomePage, StoryCastPage } from "./storystudio/pages";
import { StoryWorkspacePage } from "./storystudio/workspace";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/:id" element={<ProjectDetailPage />} />
        <Route path="/projects/:id/setup" element={<ProjectSetupPage />} />
        <Route path="/projects/:id/covers" element={<CoversPage />} />
        <Route path="/projects/:id/shorts" element={<ShortsPage />} />
        <Route path="/topics" element={<TopicsPage />} />
        <Route path="/brand" element={<BrandPage />} />
        <Route path="/usage" element={<PlaceholderPage title="Usage" phase="phase 8" />} />
        <Route path="/settings" element={<SettingsPage />} />
        {/* Kids Studio (separate module: src/kidsniche) */}
        <Route path="/kids" element={<KidsHomePage />} />
        <Route path="/kids/bible" element={<KidsBiblePage />} />
        <Route path="/kids/episodes/:id" element={<KidsWorkspacePage />} />
        <Route path="/stories" element={<StoriesHomePage />} />
        <Route path="/stories/cast" element={<StoryCastPage />} />
        <Route path="/stories/:id" element={<StoryWorkspacePage />} />
      </Route>
      <Route path="*" element={<HomeRedirect />} />
    </Routes>
  );
}
