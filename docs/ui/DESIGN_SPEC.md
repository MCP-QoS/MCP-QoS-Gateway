# MCP-QoS console — design reference specification

The product console (`ui/`, served by the gateway at `/ui/`) is separate from the Research Lab
(`lab/web`). This spec records what was taken from the reference screenshots and how it is applied.

## 1. Reading the references

| Reference | What it does well | Taken | Left out |
|---|---|---|---|
| Grafana-style MCP dashboards (tool execution, tokens, rate limiting, overview) | Panels with a small title top-left; line charts with a legend of coloured dashes below; stat tiles with a large number and a faint sparkline; bar gauges per item; one panel grid | Panel anatomy, stat tile with sparkline, bar gauge for per-backend utilisation, legend below charts | Emoji section headers, pie charts, red gradient fills, saturated multi-colour legends of 15 series |
| Netdata (anomalies, AI insights, logs, metrics) | Dense but calm dark UI; left navigation in groups; top toolbar with a Live/Paused control and time range; status counters (Live / Stale / Offline); legend as value tiles under charts (colour bar + name + current value); monospace log tables | Grouped sidebar, Live/Paused + interval control in the top bar, value-tile legends, monospace data tables, status counters | Icon-only rail with letter avatars, right-hand filter panel (no use for it here), stacked area charts |
| MCP UI marketing | Restraint: near-black (not pure black) surfaces, thin borders, monospace labels | Monospace for numbers and identifiers, thin borders instead of shadows | Decorative ASCII backgrounds |
| Get MCP Ads (cockpit, scorecard, launcher, naming audit) | Neutral cards with 12 px radius; muted secondary text; small delta pills in green/amber; segmented chips for filters; clear tables with status badges (Fix / Rewrite); one primary action per view | Card radius and spacing, pills and badges, segmented controls, table styling, single primary button per page | Handwritten annotations, brand illustrations, marketing copy |

Where they conflict (Grafana's colour density vs. the Ads cards' restraint), the console follows
the calmer one: colour is reserved for status and for the three QoS tiers.

## 2. Tokens

All colours are CSS variables in `ui/src/styles/tokens.css`; components never use literal colours.

| Token | Dark (True Black) | Light | Use |
|---|---|---|---|
| `--bg` | `#09090b` | `#fafafa` | page canvas |
| `--sidebar-bg` | `#050505` | `#ffffff` | navigation rail |
| `--surface` | `#111113` | `#ffffff` | cards, dialogs, drawers |
| `--surface-2` | `#18181b` | `#f4f4f5` | inputs, table headers, hover |
| `--border` | `#262629` | `#e4e4e7` | card and table borders |
| `--border-strong` | `#36363b` | `#d4d4d8` | inputs, focus-adjacent |
| `--text` | `#f5f5f5` | `#09090b` | primary text |
| `--text-muted` | `#a1a1aa` | `#52525b` | secondary text |
| `--text-dim` | `#71717a` | `#71717a` | labels, disabled |
| `--primary-bg` / `--primary-fg` | `#f5f5f5` / `#09090b` | `#09090b` / `#ffffff` | monochrome primary CTA |
| `--ok` / `--warn` / `--err` | `#34d399` / `#fbbf24` / `#f87171` | `#15803d` / `#b45309` / `#b91c1c` | status |
| `--tier-interactive` / `--tier-batch` / `--tier-background` | `#2dd4bf` / `#f59e0b` / `#a78bfa` | `#0d9488` / `#b45309` / `#6d28d9` | the three tiers, everywhere |

Each status colour has a `-soft` background variant (10–12 % alpha) for pills and banners.

## 3. Brand, Type, Spacing, Shape

- Brand: official MCP-QoS isometric cube (`assets/logo-black.png` on light, `assets/logo-white.png` on dark, stored in `ui/public/` and served under `/ui/`).
- Sans: Inter, then the system UI stack. Mono: JetBrains Mono, SF Mono, ui-monospace (numbers,
  identifiers, URLs, log rows). Numbers use tabular figures.
- Scale: 11 (labels, uppercase), 12 (table, secondary), 13 (body), 15 (card values), 16 (page
  title), 26 (stat value).
- Spacing on a 4 px grid: 4, 8, 12, 16, 20, 24, 32.
- Radius: 6 controls, 8 cards, 999 pills. Borders 1 px. Minimal hairline surfaces in dark mode; soft
  elevation shadow on cards in light mode; modals and drawers get elevation shadows in both.

## 4. Components

Card (title, optional subtitle and actions, body), Stat (label, value, unit, sparkline, sub-text),
Pill/Badge (neutral, ok, warn, err, accent, tier), Button (primary, secondary, ghost, danger; sizes sm/md),
Input/Select/Toggle/Segmented, Table (sticky header, zebra-free, hover row, monospace cells),
LineChart (SVG: grid, axes, crosshair tooltip, value-tile legend), BarGauge, EmptyState, ErrorState,
Skeleton loader, Modal, Confirm dialog, Toast, Tooltip (on hover and focus).

## 5. Layout

- Sidebar 232 px with four groups (Operate, Security, Observe, Configure) and the gateway status at the
  bottom; collapses to a 64 px icon rail under 1100 px and to a drawer under 760 px.
- Top bar: page title and description, Live/Paused, refresh interval, theme toggle.
- Content: max width 1440 px, responsive card grid (`auto-fit, minmax`).

## 6. Data rules

- Every number comes from the gateway (`/healthz`, `/control/*`, `/trust/state`). Time series are
  built in the browser from successive `/control/state` polls and say so ("since this page opened").
- With no traffic, charts are replaced by an empty state ("Waiting for MCP traffic") with the command
  to connect a client, never a flat line of zeros.
- A control is shown only if it changes something real.
