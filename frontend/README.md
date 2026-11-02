# NaijaNews frontend

Next.js App Router shell for the public API. The home page fetches `/api/v1/health` on the server and shows its status. News features arrive in later milestones.

From `frontend/`, install with `pnpm install --frozen-lockfile`, then run `pnpm dev`. The server uses `API_INTERNAL_URL` when set and otherwise calls `http://127.0.0.1:5000`. Docker Compose sets the internal service URL to `http://api:5000`.

Run `pnpm lint`, `pnpm typecheck`, `pnpm test`, and `pnpm format:check` for local checks. After changing the public API schema, run `pnpm types` to regenerate `src/lib/api/schema.d.ts` from `docs/openapi/v1.json`.
