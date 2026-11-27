# AI Learning Studio Frontend

This is the Next.js frontend for AI Learning Studio.

## Run locally

From the `frontend` directory:

```powershell
npm ci
npm run dev
```

Open http://localhost:3000 in your browser.

Configure `frontend/.env.local` using `frontend/.env.local.example`:

```env
NEXT_PUBLIC_SUPABASE_URL=...
NEXT_PUBLIC_SUPABASE_ANON_KEY=...
NEXT_PUBLIC_API_URL=http://localhost:8000
```

The backend must be running separately on port 8000.

## Checks

```powershell
npx tsc --noEmit
npm run lint
npm run build
```

Deployment and hosting are future work for this project.
