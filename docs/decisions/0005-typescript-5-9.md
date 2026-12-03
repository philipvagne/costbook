# 0005: TypeScript 5.9 instead of 7

**Context:** The Vite template installs TypeScript 7.0. `typescript-eslint` (needed for ESLint) supports TypeScript below 6.1, and `openapi-typescript` (generates the API types) supports only 5.x.

**Choice:** Pin TypeScript to `~5.9` (5.9.3 at time of writing).

**Why:** It is the newest version that both tools accept without forcing npm to ignore the version check. Forcing it could break lint or type generation in ways that are hard to explain. Trade-off: we miss TypeScript 7's speed. Revisit when both tools support a newer version: change the pin, run `npm run typecheck`, and update this note.
