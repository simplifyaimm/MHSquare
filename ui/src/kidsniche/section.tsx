import { Navigate, useLocation } from "react-router-dom";
import { BookOpen, Clapperboard, Settings, Users } from "lucide-react";
import { useMe } from "@/lib/auth";

/** Top-level section switch (Tech | Kids | Stories). The choice is remembered per user on this device. */
export type Section = "tech" | "kids" | "stories";

export const SECTION_HOME: Record<Section, string> = {
  tech: "/projects",
  kids: "/kids",
  stories: "/stories",
};

export const KIDS_NAV = [
  { to: "/kids", label: "Episodes", icon: Clapperboard },
  { to: "/kids/bible", label: "Series Bible", icon: BookOpen },
  { to: "/settings", label: "Settings", icon: Settings },
];

export const STORY_NAV = [
  { to: "/stories", label: "Stories", icon: Clapperboard },
  { to: "/stories/cast", label: "Cast & sets", icon: Users },
  { to: "/settings", label: "Settings", icon: Settings },
];

const storageKey = (userId: string | undefined) => `mh.section.${userId ?? "anon"}`;

export function rememberSection(userId: string | undefined, s: Section) {
  try {
    localStorage.setItem(storageKey(userId), s);
  } catch {
    /* private mode: not remembered */
  }
}

export function storedSection(userId: string | undefined): Section {
  try {
    const v = localStorage.getItem(storageKey(userId));
    return v === "kids" || v === "stories" ? v : "tech";
  } catch {
    return "tech";
  }
}

/** Which section the current page belongs to (Settings is shared: it keeps the remembered one). */
export function useSection(): Section {
  const { pathname } = useLocation();
  const { data: me } = useMe();
  if (pathname.startsWith("/kids")) return "kids";
  if (pathname.startsWith("/stories")) return "stories";
  if (pathname.startsWith("/settings")) return storedSection(me?.user.id);
  return "tech";
}

/** Landing redirect: opens the section used last. */
export function HomeRedirect() {
  const { data: me, isLoading } = useMe();
  if (isLoading) return null;
  return <Navigate to={SECTION_HOME[storedSection(me?.user.id)]} replace />;
}
