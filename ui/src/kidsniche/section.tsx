import { Navigate, useLocation } from "react-router-dom";
import { BookOpen, Clapperboard, Settings } from "lucide-react";
import { useMe } from "@/lib/auth";

/** Top-level section switch (Tech | Kids). The choice is remembered per user on this device. */
export type Section = "tech" | "kids";

export const KIDS_NAV = [
  { to: "/kids", label: "Episodes", icon: Clapperboard },
  { to: "/kids/bible", label: "Series Bible", icon: BookOpen },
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
    return localStorage.getItem(storageKey(userId)) === "kids" ? "kids" : "tech";
  } catch {
    return "tech";
  }
}

/** Which section the current page belongs to (Settings is shared: it keeps the remembered one). */
export function useSection(): Section {
  const { pathname } = useLocation();
  const { data: me } = useMe();
  if (pathname.startsWith("/kids")) return "kids";
  if (pathname.startsWith("/settings")) return storedSection(me?.user.id);
  return "tech";
}

/** Landing redirect: opens the section used last. */
export function HomeRedirect() {
  const { data: me, isLoading } = useMe();
  if (isLoading) return null;
  return <Navigate to={storedSection(me?.user.id) === "kids" ? "/kids" : "/projects"} replace />;
}
