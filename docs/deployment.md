# Deploying on Vercel

One Vercel project runs both parts as [Services](https://vercel.com/docs/services)
(beta): the web app, and the API with no public address. `vercel.json` at the
repository root defines them. The database is the Supabase project.

```
 student ──► web (apps/web) ──private address──► api (apps/api) ──► Supabase, Gemini
```

## Set up once

1. Import the repository. Keep the **root directory at the repository root** and
   the framework preset on **Services**.
2. Settings, Environment Variables: turn on **access to system environment
   variables**, and add the variables below.
3. Settings, Deployment Protection: keep it on until the golden-set gate passes
   and the demo content is replaced ([roadmap](roadmap.md#gono-go-gate)).
4. Check that the functions run in Mumbai (`bom1`), near the database.

| Variable | Needed | What it is |
|---|---|---|
| `API_INTERNAL_TOKEN` | yes | A long random value. Without it every question is refused |
| `DATABASE_URL` | yes | The Supabase session pooler address, with `sslmode=require` |
| `GEMINI_API_KEY` | for new answers | Without it only cached answers are served |
| `SUPABASE_URL` | for "Keep my progress" | With the next one. Both unset: the option is not shown |
| `SUPABASE_ANON_KEY` | for "Keep my progress" | The publishable key |
| `TAVILY_API_KEY` | for web results | Without it only the Wikipedia fallback is searched |
| `NEXT_PUBLIC_SITE_URL` | with your own domain | Read at build: redeploy after changing it |

Do not set `AGRILOK_API_URL`: Vercel fills it in. `APP_ENV` is production and
`DATABASE_POOL_SIZE` is 2 by default there (`apps/api/main.py`). Every variable
is visible to both services, on the server only.

## For each release

1. Apply new migrations **before** merging code that needs them:
   `uv run agrilok-db migrate --url <address>`. Read the target it prints.
2. To show newer notices: run the crawler, then
   `uv run python scripts/bundle_notices.py`, and commit the change.
3. Merge. Then check Home, a question, "Keep my progress" on and off, and Updates.
4. After a change to the support check: `uv run agrilok-ingest answers recheck`.

## Known limits

- The rate limits in memory (Ask, search, sign-up) and the pace of model
  requests are counted per instance, and Vercel decides how many run. The daily
  quota is counted in the database and holds. A shared store is needed before a
  public launch. Until then, add a Vercel firewall rate limit on `POST /api/me`.
- Page reads wait 5 seconds for the API. A first visit after a quiet spell may
  find it still starting, and shows its "not available" state until reloaded.
