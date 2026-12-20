"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState, useSyncExternalStore } from "react";

import { Wordmark } from "@/components/Wordmark";
import { getToken, logout, me, onUnauthorized } from "@/lib/api";

const NAV_LINKS = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/loads", label: "Loads" },
  { href: "/carriers", label: "Carriers" },
  { href: "/emails", label: "Review queue" },
];

// The token lives in localStorage, which the server cannot read: render nothing there.
const subscribeToNothing = () => () => undefined;
const hasTokenOnServer = () => false;
const hasToken = () => getToken() !== null;

export default function WorkspaceLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const loggedIn = useSyncExternalStore(subscribeToNothing, hasToken, hasTokenOnServer);
  const [userEmail, setUserEmail] = useState<string | null>(null);

  // Any 401 from the API clears the token; send the user back to login.
  useEffect(() => onUnauthorized(() => router.replace("/login")), [router]);

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    me()
      .then((user) => setUserEmail(user.email))
      .catch(() => undefined);
  }, [router]);

  function handleLogout() {
    logout();
    router.replace("/login");
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div className="flex flex-wrap items-center gap-6">
            <Link href="/dashboard">
              <Wordmark className="text-2xl" />
            </Link>
            <nav className="flex flex-wrap gap-1">
              {NAV_LINKS.map(({ href, label }) => {
                const active = pathname === href || pathname.startsWith(`${href}/`);
                return (
                  <Link
                    key={href}
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={`rounded-full px-4 py-1.5 text-sm font-semibold transition ${
                      active
                        ? "bg-linear-to-r from-[#4F46E5] to-[#9333EA] text-white shadow-md shadow-indigo-200"
                        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    }`}
                  >
                    {label}
                  </Link>
                );
              })}
            </nav>
          </div>
          <div className="flex items-center gap-4">
            {userEmail && <span className="text-sm text-slate-500">{userEmail}</span>}
            <button type="button" onClick={handleLogout} className="btn-secondary">
              Log out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-8">{loggedIn ? children : null}</main>
    </div>
  );
}
