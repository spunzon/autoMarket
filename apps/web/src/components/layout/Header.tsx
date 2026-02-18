"use client";

import { Bitcoin, Menu } from "lucide-react";
import { useBtcPrice } from "@/hooks/use-btc-price";
import { cn } from "@/lib/utils";
import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutDashboard, TrendingUp, Brain, Settings } from "lucide-react";

const mobileNavItems = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard, enabled: true },
  { href: "/predictions", label: "Predictions", icon: TrendingUp, enabled: false },
  { href: "/models", label: "Models", icon: Brain, enabled: false },
  { href: "/settings", label: "Settings", icon: Settings, enabled: false },
];

export function Header() {
  const { data } = useBtcPrice();
  const [mobileOpen, setMobileOpen] = useState(false);
  const pathname = usePathname();

  return (
    <>
      <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-border bg-background/80 px-6 backdrop-blur-sm">
        {/* Mobile menu button */}
        <button
          className="md:hidden text-muted-foreground hover:text-foreground"
          onClick={() => setMobileOpen(!mobileOpen)}
        >
          <Menu className="h-5 w-5" />
        </button>

        <h1 className="text-lg font-semibold">Dashboard</h1>

        {/* BTC price ticker */}
        {data && (
          <div className="flex items-center gap-3">
            <Bitcoin className="h-4 w-4 text-primary" />
            <span className="font-mono text-sm font-medium">
              $
              {Number(data.lastPrice).toLocaleString(undefined, {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </span>
            <span
              className={cn(
                "font-mono text-xs",
                Number(data.priceChangePercent) >= 0 ? "text-primary" : "text-destructive"
              )}
            >
              {Number(data.priceChangePercent) >= 0 ? "+" : ""}
              {Number(data.priceChangePercent).toFixed(2)}%
            </span>
          </div>
        )}
      </header>

      {/* Mobile navigation overlay */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div className="fixed inset-0 bg-black/50" onClick={() => setMobileOpen(false)} />
          <nav className="fixed inset-y-0 left-0 w-64 bg-sidebar p-4 space-y-1">
            <div className="flex items-center gap-2 px-3 py-4 mb-4 border-b border-sidebar-border">
              <Bitcoin className="h-6 w-6 text-primary" />
              <span className="text-lg font-semibold text-foreground">BTC Predictor</span>
            </div>
            {mobileNavItems.map((item) => {
              const Icon = item.icon;
              const isActive = pathname === item.href;
              if (!item.enabled) {
                return (
                  <div
                    key={item.href}
                    className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm text-muted-foreground/50 cursor-not-allowed"
                  >
                    <Icon className="h-4 w-4" />
                    <span>{item.label}</span>
                  </div>
                );
              }
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className={cn(
                    "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
                    isActive
                      ? "bg-accent text-accent-foreground"
                      : "text-sidebar-foreground hover:bg-accent hover:text-accent-foreground"
                  )}
                >
                  <Icon className="h-4 w-4" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>
      )}
    </>
  );
}
