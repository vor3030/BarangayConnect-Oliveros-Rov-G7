# Barangay Connect — Design System (`DESIGN.md`)

## 1. Design Philosophy: Simple Daylight Civic Portal (CIT University Palette)

Barangay Connect is designed for everyday barangay residents (including senior citizens and mobile-first users) and barangay workers who process document requests daily:

- **Bright, High-Contrast Daylight Surfaces:** Warm paper ground (`#f7f5f2`) paired with pure white cards (`#ffffff`), hairline borders (`#ddd5ce`), and dark charcoal ink (`#1f1616`) keeps every form, table, and status tracker legible under bright daylight and low-end mobile screens.
- **CIT University Institutional Identity:** Official Maroon (`#800000`, hover `#5e0000`, portal rail `#690000`) anchors primary actions, navigation, and institutional markers. Official Gold (`#f4b400`, soft `#fef7dc`, dark gold ink `#6e4a00`) highlights institutional accents, active bars, and pending review indicators without ever pairing white text on yellow.
- **Plain Civic Language & Zero Heavy Effects:** No dark-mode twilight backdrops, WebGL canvases, lighting switchers, scroll-jacking, or decorative hover gimmicks. Every screen leads straight to the user's task.

---

## 2. Color Tokens (`accounts/static/accounts/theme.css`)

### Institutional Maroon & Gold
| Token | Value | Role |
|---|---|---|
| `--bc-maroon` | `#800000` | Primary buttons, links, focus outlines, brand mark, Completed badge (`10.95:1` with white text) |
| `--bc-maroon-deep` | `#5e0000` | Primary button hover & active rail text |
| `--bc-maroon-dark` | `#470000` | Deep rail border & avatar contrast surface |
| `--bc-maroon-soft` | `#f9eded` | Subtle hover fills, icon wells, soft callouts |
| `--bc-maroon-border` | `#dfb8b8` | Accent card & badge borders |
| `--bc-sidebar` | `#690000` | Authenticated desktop sidebar & mobile bottom navigation bar |
| `--bc-gold` | `#f4b400` | Top institutional stripe, active border accents, avatar rings, secondary chart slice |
| `--bc-gold-soft` | `#fef7dc` | Pending badge background & staff remarks box |
| `--bc-gold-border` | `#e5c465` | Pending badge & warning border |
| `--bc-gold-ink` | `#6e4a00` | Accessible gold ink on light/soft gold backgrounds (`7.2:1` contrast) |

### Daylight Neutrals & Semantic Feedback
| Token | Value | Role |
|---|---|---|
| `--bc-background` | `#f7f5f2` | Page ground (warm paper) |
| `--bc-surface` | `#ffffff` | Cards, forms, tables, top bars |
| `--bc-inset` | `#f0ece8` | Table header tint & secondary button hover |
| `--bc-border` | `#ddd5ce` | Card & table hairline dividers |
| `--bc-control-border` | `#9f8f8a` | Secondary button border |
| `--bc-field-border` | `#7d6e6a` | Text input, select, and textarea border |
| `--bc-ink` | `#1f1616` | Primary text (`16.4:1` on white) |
| `--bc-muted` | `#5e5050` | Secondary labels, helper text, timestamps (`7.4:1` on white) |
| `--bc-success` / `--bc-success-bg` | `#135334` / `#e8f5ee` | Success notices & Approved status |
| `--bc-error` / `--bc-error-bg` | `#9e1c1c` / `#fdf1f1` | Validation errors, destructive buttons & Rejected status |

---

## 3. Typography & Hierarchy

- **Font Family:** Single humanist sans-serif — `"Manrope Variable", "Segoe UI", system-ui, -apple-system, sans-serif` (self-hosted WOFF2 bundled locally via esbuild).
- **Scale & Readability:**
  - Base body text: `1rem` (`16px`) / `1.6` line-height, `text-wrap: pretty`
  - Headings: `text-wrap: balance`, `h1` `clamp(1.75rem, 2.8vw, 2.35rem)` (landing `h1` `clamp(2.15rem, 4.2vw, 3.25rem)`)
  - Numeric alignment: `font-variant-numeric: tabular-nums` on REQ IDs, dates, counts, copy totals, and contact numbers.

---

## 4. Layout & Accessibility Standards

- **Touch & Input Ergonomics:** Minimum `44×44px` (`2.75rem`) hit targets on all buttons, links, filter pills, and navigation controls; `48px` (`3rem`) form fields with clear focus rings (`box-shadow: 0 0 0 3px rgba(128, 0, 0, 0.22)` and `:focus-visible`).
- **Responsive Navigation:**
  - Desktop (`> 64rem`): Fixed `15.5rem` CIT-U Maroon sidebar with white active pill and gold accent stripe + crisp white top breadcrumb bar.
  - Tablet & Mobile (`<= 64rem`): Clean top brand header + bottom CIT-U Maroon navigation bar (`Overview | Requests/Queue | Profile | Help`) with `env(safe-area-inset-bottom)` safe-area padding.
  - Zero horizontal overflow verified across `375px`, `390px`, `768px`, `1024px`, and `1366px`.
- **Lightweight Progressive Enhancement:**
  - `portal.js` (`~57 KB` minified) provides Alpine.js dashboard filtering (`dashboardFilter`), staff quick-remark presets (`reviewPresets`), accessible Show/Hide password toggles, and automatic focus on `[data-error-summary]`.
  - Chart.js (`account-chart.js`) is lazy-loaded only on the staff dashboard for the Active vs. Inactive resident doughnut chart.
  - Native `<details>`/`<summary>` FAQ help desk and server-rendered forms work without JavaScript.
  - Full `prefers-reduced-motion: reduce` support (`transition: none !important`, zero animation).
