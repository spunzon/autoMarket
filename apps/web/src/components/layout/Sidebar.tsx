"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  Brain,
  Settings,
  Activity,
  Bitcoin,
  Database,
  ChevronDown,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useState } from "react";

const dataChildren = [
  { href: "/data", label: "Overview" },
  { href: "/data/price", label: "Price" },
  { href: "/data/derivatives", label: "Derivatives" },
  { href: "/data/macro", label: "Macro" },
  { href: "/data/sentiment", label: "Sentiment" },
  { href: "/data/features", label: "Features" },
  { href: "/data/health", label: "Health" },
];

export function Sidebar() {
  const pathname = usePathname();
  const [dataExpanded, setDataExpanded] = useState(true);
  const isDataActive = pathname.startsWith("/data");

  return (
    <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-sidebar-border bg-sidebar md:flex">
      {/* Brand */}
      <div className="flex h-16 items-center gap-2 border-b border-sidebar-border px-6">
        <Bitcoin className="h-6 w-6 text-primary" />
        <span className="text-lg font-semibold text-foreground">BTC Predictor</span>
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-1 px-3 py-4">
        {/* Dashboard */}
        <Link
          href="/"
          className={cn(
            "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
            pathname === "/"
              ? "bg-accent text-accent-foreground"
              : "text-sidebar-foreground hover:bg-accent hover:text-accent-foreground"
          )}
        >
          <LayoutDashboard className="h-4 w-4" />
          <span>Dashboard</span>
        </Link>

        {/* Data Explorer group */}
        <div>
          <button
            onClick={() => setDataExpanded((v) => !v)}
            className={cn(
              "flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
              isDataActive
                ? "text-accent-foreground"
                : "text-sidebar-foreground hover:bg-accent hover:text-accent-foreground"
            )}
          >
            <Database className="h-4 w-4" />
            <span>Data Explorer</span>
            <ChevronDown
              className={cn(
                "ml-auto h-4 w-4 transition-transform",
                (dataExpanded || isDataActive) && "rotate-180"
              )}
            />
          </button>
          {(dataExpanded || isDataActive) && (
            <div className="ml-4 mt-1 space-y-0.5 border-l border-border pl-3">
              {dataChildren.map((child) => {
                const isActive = pathname === child.href;
                return (
                  <Link
                    key={child.href}
                    href={child.href}
                    className={cn(
                      "block rounded-lg px-3 py-1.5 text-sm transition-colors",
                      isActive
                        ? "bg-accent text-accent-foreground"
                        : "text-sidebar-foreground hover:bg-accent hover:text-accent-foreground"
                    )}
                  >
                    {child.label}
                  </Link>
                );
              })}
            </div>
          )}
        </div>

        {/* Models */}
        <Link
          href="/models"
          className={cn(
            "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
            pathname === "/models"
              ? "bg-accent text-accent-foreground"
              : "text-sidebar-foreground hover:bg-accent hover:text-accent-foreground"
          )}
        >
          <Brain className="h-4 w-4" />
          <span>Models</span>
        </Link>

        {/* Settings (disabled) */}
        <div className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm text-muted-foreground/50 cursor-not-allowed">
          <Settings className="h-4 w-4" />
          <span>Settings</span>
          <span className="ml-auto rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            Soon
          </span>
        </div>
      </nav>

      {/* Footer */}
      <div className="border-t border-sidebar-border px-6 py-4">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Activity className="h-3 w-3" />
          <span>Collecting every 5 min</span>
        </div>
      </div>
    </aside>
  );
}
