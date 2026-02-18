# Dashboard

## Overview

Next.js frontend with dark theme, live BTC data, and system health monitoring.

## Components

### Layout (`src/components/layout/`)
- `Sidebar` — Dark theme sidebar with navigation (lucide-react icons)
- `Header` — Sticky header with live BTC price ticker, mobile hamburger menu

### Dashboard (`src/components/dashboard/`)
- `BtcPriceCard` — Live price + 24h change/high/low
- `PriceChart` — Recharts AreaChart, 24h hourly candles, green/red coloring
- `SystemStatus` — ML API + Database + Redis health with color-coded dots

## Hooks (`src/hooks/`)
- `use-btc-price` — SWR, 30s auto-refresh
- `use-btc-klines` — SWR, 30s auto-refresh
- `use-health` — Aggregated health status

## API Routes

### `/api/health`
Aggregated health check:
- ML API (3s timeout)
- Database (Prisma singleton)
- Redis (connect + ping)
- Returns: `healthy` | `degraded` | `unhealthy`

## Styling
- Tailwind v4 with CSS `@theme inline` in `globals.css`
- Green primary (#22c55e), zinc-based dark palette
- shadcn/ui compatible CSS variables
