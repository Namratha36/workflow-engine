# Workflow Engine Frontend

React + Vite + TypeScript + Tailwind v4 + React Flow UI for the multi-tenant workflow engine.

## Setup

```powershell
cd frontend
npm install
npm run dev
```

The Vite dev server runs on `http://localhost:5173` and proxies `/api/*` to `http://localhost:8000` (stripping `/api`).

## Typecheck & Production Build

```powershell
npx tsc --noEmit
npm run build
```
