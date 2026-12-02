# Barangay Connect Design Direction

A simple, daylight-first civic portal styled in the CIT University institutional Maroon and Gold palette for everyday barangay residents and barangay workers.

## Palette and Typography

- **CIT-U Maroon (`#800000`, hover `#5e0000`, sidebar `#690000`)**: Primary buttons, active navigation rail, brand mark, links, focus outlines, and Completed status badges (`10.95:1` contrast with white text).
- **CIT-U Gold (`#f4b400`, soft `#fef7dc`, dark gold ink `#6e4a00`)**: Institutional accent bars, avatar borders, active rail stripe, Pending status indicators (`7.2:1` contrast on soft gold), and secondary chart slice. White text is never placed directly on yellow/gold.
- **Daylight Neutrals**: Warm paper ground (`#f7f5f2`), white operational cards (`#ffffff`), soft table header inset (`#f0ece8`), hairline dividers (`#ddd5ce`), dark ink (`#1f1616`), and muted secondary ink (`#5e5050`).
- **Typography**: Locally hosted `Manrope Variable` bundled through esbuild (zero third-party font requests), `16px` base body copy, `tabular-nums` on reference codes, dates, and counters.

## Interaction and Accessibility

- **Server-rendered Django templates + lightweight Alpine.js (`~57 KB` bundle)**: No React, no WebGL scenes, no scroll-jacking, and no heavy animation frameworks.
- **Navigation**: Fixed `15.5rem` Maroon sidebar on desktop (`> 64rem`); responsive 4-item bottom navigation bar with safe-area padding on tablets and phones (`<= 64rem`).
- **Ergonomics**: Minimum `44×44px` (`2.75rem`) touch targets on buttons, links, and filters; `48px` (`3rem`) form fields; visible `:focus-visible` outlines; accessible Show/Hide password toggles; and automatic focus on `[data-error-summary]`.
- **Resilience**: Native `<details>`/`<summary>` FAQ help desk, server-rendered validation errors, Chart.js lazy-loaded only on the staff dashboard, and strict `prefers-reduced-motion: reduce` compliance.
