# Deploying CollabEdit on free plans

| Piece | Host | Free tier notes |
| --- | --- | --- |
| Web app | Vercel (Hobby) | Serves the React build; rewrites `/api/*` to Render |
| API | Render (free web service) | Docker; sleeps after ~15 idle minutes, ~30–60 s to wake |
| Postgres | Neon (free) | 0.5 GB |
| Redis | Render Key Value (free) | Private connection in the API region. Temporary data can be lost on restart |

Use Singapore for all three backend services. Deploy from `main` once it includes the
updated `render.yaml` and `apps/web/vercel.ts`. Keep real credentials out of Git and Vite.
Review all plan selections before creating services.

## Why the traffic is split this way

- **REST goes through Vercel** (`/api/*` rewrite), so the browser sees one site: the refresh cookie
  is first-party (`SameSite=Lax`) and needs no CORS.
- **The WebSocket goes straight to Render** (`VITE_WS_URL`), because Vercel rewrites cannot carry
  WebSockets. The socket authenticates with a one-time ticket, not a cookie (ADR 0006).

## Steps

### 1. Postgres on Neon
1. Create a project at <https://neon.tech> in **AWS Asia Pacific (Singapore)**.
2. Copy the connection string for the **direct** endpoint (host without `-pooler`). The pooled
   endpoint runs PgBouncer in transaction mode, which breaks asyncpg's prepared statements.
3. Paste it as-is later; the API converts `postgresql://…?sslmode=require&channel_binding=…` into
   the form asyncpg needs.

### 2. Redis on Render
The Blueprint creates a free private Key Value instance in Singapore and supplies its
internal Redis connection string to the API. Leave the public IP allow list empty.
[Render limits free Key Value to one instance per workspace](https://render.com/docs/free).
If the workspace already has one, pause and review the existing service before proceeding.

### 3. API on Render
1. In [Render](https://dashboard.render.com/) choose **New → Blueprint** and connect only
   the CollabEdit repository. Check that both services are free.
2. Supply the direct Neon URL in `DATABASE_URL`. Set `FRONTEND_URL` to your exact HTTPS website
   origin or temporarily use `https://example.invalid` until step 5. Render generates `JWT_SECRET`.
3. Deploy and copy the API hostname Render actually assigned. Open
   `https://<api-host>/api/readyz`. Check database, Redis and pub/sub all report `ok`.

### 4. Web app on Vercel
1. On [Vercel](https://vercel.com/) import this repository as a Vite project on the Hobby plan.
   Set the root directory to `apps/web`, build command to `npm run build` and output to `dist`.
2. Set `VITE_WS_URL=wss://<api-host>` for each deployment environment. Use the hostname from
   step 3 without any path. Leave `VITE_API_URL` unset. The [Vercel configuration](https://vercel.com/docs/project-configuration/vercel-ts)
   uses a literal HTTPS rewrite. If the Render host changes, update the rewrite, host check
   and tests in `apps/web/vercel.ts` and `apps/web/vercel.test.ts` alongside `VITE_WS_URL`.
3. Deploy and record the production website origin. Redeploy after changing build variables.

### 5. Connect them
1. On Render, set `FRONTEND_URL` to the exact Vercel URL (no trailing slash) and redeploy. It is
   used for CORS and for the `Origin` check on the cookie endpoints; a mismatch makes the silent
   refresh fail with `untrusted_origin` after every reload.

### 6. Optional health checks
Leave `COLLABEDIT_API_URL` unset to skip the scheduled GitHub Actions ping. A free service may
take time to start on the first visit. To enable checks for your own API, set the repository
variable under **Settings → Secrets and variables → Actions → Variables** to
`https://<api-host>` without a path. Run **Actions → Keep API awake → Run workflow** once
and compare the returned release with the deployed commit. The workflow makes a single request
and does not retry rate limits.

### 7. Email
[Render free web services block SMTP ports 25, 465 and 587](https://render.com/docs/free).
For HTTPS delivery, verify a sender in Brevo and enable transactional mail. In the Render API
environment, save `BREVO_API_KEY` and `MAIL_FROM` (the verified address alone) together and
redeploy. Keep the key out of Git and Vercel. Brevo takes precedence over SMTP.
Use Resend on an unverified account and confirm that the link opens the production website.
Check the Brevo transactional logs for delivery. An accepted request alone does not prove delivery.

Alternatively use the Gmail relay on Vercel. Store `GMAIL_USER` and `GMAIL_APP_PASSWORD`
only in Vercel production secrets. Set the same random `MAIL_RELAY_KEY` (at least 32 random
bytes encoded as hex) on Vercel production and Render. Never prefix secrets with `VITE_`.
Deploy Vercel first. An authenticated POST to `/api/mail-delivery` with bearer authorization
and JSON `{"verify":true}` checks SMTP login without sending mail (204). Enable the key on
Render after that check. Leave `BREVO_API_KEY` unset when using this relay.

### 8. More than one instance (optional, paid plans)
The API runs as any number of instances: they share live documents through Redis pub/sub
(ADR 0004), and migrations take turns on a Postgres lock. Things to know before scaling:

- **Redis connections:** each instance uses a small pool plus one subscriber connection. Check the connection limit for your plan.
- **No sticky sessions needed:** any instance can redeem any WebSocket ticket.
- **Readiness:** `/api/readyz` reports `pubsub`. An instance whose subscriber is down still
  serves its own clients, and catches up when it reconnects.

`docker compose --profile full` runs two instances behind nginx locally (README).

### 9. Sign in with Google (optional)
Without it the Google button is hidden. With it (ADR 0018):

1. <https://console.cloud.google.com> → project picker (top left) → **New project**, name it
   `CollabEdit` → **Create**, and select it.
2. Search bar: **OAuth consent screen** → **Get started**.
   - **App information:** app name `CollabEdit`, user support email: your address.
   - **Audience:** **External**.
   - **Contact information:** your address. Agree to the policy → **Create**.
3. **Data access** → **Add or remove scopes** → tick `openid`, `.../auth/userinfo.email` and
   `.../auth/userinfo.profile` → **Update** → **Save**. These are non-sensitive: no review.
4. **Branding** (Google requires these before publishing):
   - **Application home page:** `https://<your-web-host>`
   - **Application privacy policy link:** `https://<your-web-host>/privacy`
   - **Authorized domains** → **Add domain** → `<your-web-host>` → **Save**.
5. Keep the app in **Testing** during setup and add your own address under **Test users**.
6. **Clients** → **Create client**:
   - **Application type:** Web application. **Name:** `CollabEdit web`.
   - **Authorized redirect URIs**, both exactly:
     `https://<your-web-host>/api/auth/google/callback` and
     `http://localhost:5173/api/auth/google/callback`.
   - **Create**. The dialog shows the client ID and the **client secret, which Google never shows
     again**: copy both, or **Download JSON**, now.
7. Render → the API service → **Environment** → add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`
   → **Save changes** (it redeploys).
8. Check: `https://<your-render-service>.onrender.com/api/auth/options` answers `{"google":true}`, and the
   sign-in page shows **Continue with Google**.

The redirect URI is always `FRONTEND_URL` + `/api/auth/google/callback`. If the Vercel address
changes, add the new one in step 6 and update step 4. For local testing, put the same two variables in
`apps/api/.env`.

## Smoke test after deploying

1. `/api/readyz` → `{"status":"ok"}` with both checks `ok`.
2. Register, reload the page: still signed in (refresh cookie works through the rewrite).
3. Create a document, type, reload: text is still there (Postgres).
4. Share → create a link → open it in a private window as a second account: both cursors show
   and edits appear live (WebSocket to Render).
5. Remove that account in the Share dialog: its editor closes with "access removed".

## Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| Signed out after every reload | `FRONTEND_URL` on Render does not exactly match the Vercel URL |
| Editor stuck on "Syncing…" | `VITE_WS_URL` missing or wrong (must be `wss://…onrender.com`), or the API is waking |
| `readyz` shows database `error` | Pooled Neon URL used, or wrong password |
| Rate-limit 503 on login | Redis unreachable; login fails closed by design |
| No **Continue with Google** button | `GOOGLE_CLIENT_ID` or `GOOGLE_CLIENT_SECRET` missing on Render (`/api/auth/options` says `"google":false`) |
| Google: "invalid_client: The OAuth client was not found" | `GOOGLE_CLIENT_ID` is cut short: it starts with the project number and a dash (`123…-abc….apps.googleusercontent.com`). Copy it with the copy button, not by double-clicking |
| Google: "redirect_uri_mismatch" | The client's redirect URI is not exactly `FRONTEND_URL` + `/api/auth/google/callback` |
| **Publish app** greyed out on Google's Audience page | Home page and privacy policy links missing on the Branding page (step 9.4) |
| No verification or reset email | Check outbound SMTP rules and delivery settings in step 7 |
| Editors reconnect ~35 s after a deploy, not instantly | Expected: Render's edge does not forward the server's WebSocket close frame, so clients notice through the heartbeat (ADR 0012) |
| Startup fails: `REDIS_URL must start with redis://` | Pasted the whole `redis-cli -u …` command, or added quotes; paste only the `redis://…` URL |
