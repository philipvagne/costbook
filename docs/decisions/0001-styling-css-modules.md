# 0001: Styling with plain CSS Modules

**Context:** M0 needed a styling approach. Options: plain CSS, Tailwind, a component library.

**Choice:** Plain CSS with CSS Modules (one `.module.css` file per component) and a small shared stylesheet for colours and spacing.

**Why:** The developer is new to React, so we keep new concepts few. The app is mostly forms and tables. Nothing extra to install or explain. Trade-off: we build forms and tables ourselves and check accessibility by hand. If the M3 review table gets painful, we can add a small headless library for just that part.
