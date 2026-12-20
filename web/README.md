# Redline web

Next.js (App Router) frontend for Redline. It talks only to the FastAPI backend in `../backend`: every `/api/*` request is proxied by a Next rewrite, so the browser stays same-origin and the session cookie just works.

## Run locally

```bash
# backend on :8000 first (see ../backend/README.md), then:
cp .env.example .env.local   # BACKEND_URL=http://localhost:8000
npm install
npm run dev                  # http://localhost:3000
```

Demo accounts (after `python -m redline.seed` in the backend), password `redline-demo` for all three:
- `demo@redline.dev` (owner)
- `reviewer@redline.dev`
- `viewer@redline.dev`

`BACKEND_URL` is read when `next build` runs, because rewrites are compiled into the build output. Rebuild after you change it. In Docker, pass it as a build arg:

```bash
docker build --build-arg BACKEND_URL=http://api:8000 -t redline-web .
docker run -p 3000:3000 redline-web
```

## Screens

| Route | What it does |
| --- | --- |
| `/login` | Sign in or sign up. One-click demo accounts. |
| `/w/:id` | Comparisons list with live status, finding counts, review progress, model and cost. Upload panel for reviewers and owners. |
| `/w/:id/c/:cid` | The review screen. Findings on the left with filters, Original and Revised PDFs side by side with citation highlights. Accept or reject (`j`/`k`/`a`/`r`), security banner, re-run with another model, CSV export, and an Ask drawer with clickable citations. |
| `/w/:id/members` | Members and roles; owners can add, change roles and remove. |
| `/w/:id/usage` | Metered usage events and their Meterline delivery status. |
| `/evals` | The latest eval report, with models side by side, per-document numbers, the prompt-injection test and every error case. |

## Layout

- `lib/` holds the API client (`api.ts`), the TS mirror of the backend schemas (`types.ts`), the session context, the polling `useResource` hook and formatters.
- `components/review/` holds the review screen pieces. The PDF pane is `pdf-pane.tsx`: react-pdf, client-only through `next/dynamic`, lazy page rendering and highlight overlays. Overlays are drawn in PDF points with a top-left origin, scaled by `renderedWidth / page.width`.
- `app/` holds the routes. The workspace routes share a layout that loads the session and renders the top nav.

```bash
npm run build && npm run lint
```
