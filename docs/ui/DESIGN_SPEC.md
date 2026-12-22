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

| Token | Dark | Light | Use |
|---|---|---|---|
| `--bg` | `#0f1115` | `#f6f7f9` | page |
| `--surface` | `#161920` | `#ffffff` | cards, sidebar |
| `--surface-2` | `#1c2028` | `#f1f3f6` | inputs, table headers, hover |
| `--border` | `#262b35` | `#e3e6eb` | card and table borders |
| `--border-strong` | `#343a46` | `#cfd4dc` | inputs, focus-adjacent |
| `--text` | `#e6e8ec` | `#14171c` | primary text |
| `--text-muted` | `#9aa3b2` | `#555e6c` | secondary text |
| `--text-dim` | `#6b7383` | `#7d8694` | labels, disabled (still ≥ 4.5:1 on surface for 12 px+ text in light; dim text is never used for essential data) |
| `--accent` | `#6b93f5` | `#2f6be0` | primary action, focus ring, links |
| `--ok` / `--warn` / `--err` | `#3fb97b` / `#e2b340` / `#ef6b63` | `#1e8e57` / `#9a6700` / `#c93a33` | status |
| `--tier-interactive` / `--tier-batch` / `--tier-background` | `#6b93f5` / `#e2b340` / `#a98bf0` | `#2f6be0` / `#b7791f` / `#7b55d1` | the three tiers, everywhere |

Each status colour has a `-soft` background variant (12 % alpha) for pills and banners.

## 3. Type, spacing, shape

- Sans: Inter, then the system UI stack. Mono: JetBrains Mono, SF Mono, ui-monospace (numbers,
  identifiers, URLs, log rows). Numbers use tabular figures.
- Scale: 11 (labels, uppercase 0.06em), 12 (table, secondary), 13 (body), 15 (card values), 18 (page
  title), 28 (stat value).
- Spacing on a 4 px grid: 4, 8, 12, 16, 20, 24, 32.
- Radius: 6 controls, 10 cards, 999 pills. Borders 1 px. No shadows in dark mode; one soft shadow on
  cards in light mode; modals and menus get an elevation shadow in both.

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
