# Faceless agents — free daily system

This folder is one small repository. GitHub runs it every day for free.
No server, no paid API, no Claude plan, no computer left on.

## What runs by itself

Every day at 05:20 Warsaw (GitHub Actions, free):

1. Read each agent in `agents/`.
2. Take stories from `agents/<agent>/queue/` that have not been posted yet.
3. Download the photos from Wikimedia Commons.
4. Make the voice with Piper, a free local voice (no online service) and the video with ffmpeg.
5. Upload the video to Buffer and schedule the posts at the agent's slots.
   - Instagram + TikTok: 12:30 and 18:00 Warsaw
   - YouTube: 12:30 and 18:00 Warsaw (direct upload, not Buffer)
6. Update the dashboard (`docs/index.html`) and save the state.

State (what is scheduled, what is posted) is kept in `state/<agent>.json`.

## What is NOT automatic

- **The stories.** I write them in our chat and add them to the queue.
  Text, photo choice, credits, captions are a creative job, so a human-style
  assistant does it. The cloud only builds and posts.
- **The accounts.** You must create each social account (phone/email check)
  and connect it to Buffer.

## Setup (one time, about 15 minutes)

1. Make a free GitHub account: https://github.com/signup
2. Make a new **public** repository, for example `faceless-agents`.
   Public = free Actions minutes and free dashboard hosting.
3. On the repository page: **Add file -> Upload files**. Drag the contents
   of this folder (`agents`, `pipeline`, `assets`, `fonts`, `.github`,
   `docs`, `state`, `examples`, `README.md`). Commit.
   (Or upload the ZIP / let me push it for you, see below.)
4. **Settings -> Secrets and variables -> Actions -> New repository secret**:
   - Name: `BUFFER_KEY_BEYOND_REASON`
   - Value: the Buffer API key of that agent's Buffer account.
   For another agent `my_agent` the secret name is `BUFFER_KEY_MY_AGENT`.
5. **Settings -> Pages**: Source = `Deploy from a branch`, Branch = `main`,
   folder = `/docs`. Save.
   Dashboard address: `https://<your-name>.github.io/faceless-agents/`
6. **Actions** tab -> enable workflows -> `Daily posts` -> **Run workflow**.
   It runs the same steps as the daily run, and the dashboard updates.

## Adding an agent

1. New social accounts for the agent: Instagram, TikTok, YouTube.
   One agent = 3 channels = one free Buffer account (free plan limit).
2. Connect the 3 channels in that Buffer account. Copy the Buffer API key.
3. Add the secret `BUFFER_KEY_<AGENT_ID_UPPER>` in GitHub.
4. New folder `agents/<agent_id>/` with `agent.json` (channel ids, voice,
   slots) and `AGENT.md` (content rules). I can add this folder for you
   when you send me the channel ids.
5. Add story files to `agents/<agent_id>/queue/`.

## YouTube direct upload (free, automatic)

Buffer's free plan blocks YouTube. So YouTube uses the free YouTube Data API
from the same daily run instead of Buffer.

It turns on by itself when these GitHub secrets exist:

- `YT_CLIENT_ID` — from your Google Cloud project (one project serves all agents).
- `YT_CLIENT_SECRET` — same project.
- `YT_REFRESH_TOKEN_<AGENT_ID_UPPER>` — one per YouTube channel, for example
  `YT_REFRESH_TOKEN_BEYOND_REASON` and `YT_REFRESH_TOKEN_DEADLY_RULES`.

Without them the run skips YouTube and logs one line. Nothing else breaks.

Setup, once per Google account (channel):

1. Google Cloud Console: make a project (free).
2. APIs and Services -> Library -> enable **YouTube Data API v3**.
3. OAuth consent screen: External, add your Google account as a test user.
4. Credentials -> Create credentials -> OAuth client ID -> Desktop app.
   Copy the client ID and client secret.
5. Open https://developers.google.com/oauthplayground -> gear icon ->
   tick "Use your own OAuth credentials" -> paste client ID and secret.
6. Scope: `https://www.googleapis.com/auth/youtube.upload` -> Authorize with
   the Google account that owns the YouTube channel -> Exchange authorization
   code for tokens -> copy the refresh token.
7. Save the 3 secrets in GitHub (and the client id/secret once per repo).
8. Repeat steps 5-7 with the other channel's Google account to get its own
   refresh token.

Each agent uploads two Shorts per day at the `youtube` slots (12:30 and 18:00
Warsaw). `youtube.maxPerRun` (2) caps uploads per daily run, because Google
gives 10,000 free API units a day per project and one upload costs 1,600
(= 6 uploads a day for both channels together; 2 + 2 = 4 is safe).
A future slot is uploaded as private with a publish time, so YouTube makes it
public by itself. The video is marked as AI-made content (`synthetic` in
`agent.json`).

Google gives 100 uploads per day in a free upload bucket (1 unit each), and
public uploads work without the audit when the code sends
`privacyStatus: "public"`, which this code does. A manual test on 30 Dec 2026
confirmed that a scheduled upload became public by itself. If Google ever locks
your uploads as private, reply to the API request email and wait for review.

## Trend watcher (free)

`pipeline/trends.py` runs before the agents each day. It reads Google News RSS
(no key) and YouTube most popular videos (needs the optional `YT_API_KEY`
secret), then writes the top hot words to `state/trends.json`. The hook picker
gives a small bonus to hooks that use a hot word. Story facts never change.
The dashboard shows the hot words in a "Trend watch" card.

## Letting me push for you

If you save a GitHub token as a project secret in Freebuff
(Settings -> Project settings -> Secrets, name `GITHUB_TOKEN`, fine-grained
token with Contents read/write on the repository), I can push new stories,
new agents and fixes directly. You then only write: "add 7 new stories for
agent 1". Without the token I give you the files, and you upload them.

## Costs and limits

- GitHub Actions on a public repository: free (unlimited minutes).
- GitHub Pages dashboard: free for public repositories.
- Piper voice: free and local (model downloaded on the runner). Wikimedia Commons photos: free, licence noted in credits.
- Buffer free plan: 3 channels per account, about 10 scheduled posts per
  channel. The runner keeps at most `buffer.maxScheduled` (10) scheduled
  posts per channel; extra queue stories are scheduled by later daily runs
  as slots free up.
- YouTube: 2 uploads per channel per day (4 for both channels). More would
  pass Google's free daily API limit of 6 uploads per project.
- GitHub disables a scheduled workflow after ~60 days without repository
  activity. The daily dashboard commit keeps it active; a new story batch
  also resets the counter.

## Files

- `pipeline/run.py` — daily runner (build + schedule) and `--test` mode.
- `pipeline/build.py` — ffmpeg video builder.
- `pipeline/buffer_api.py` — Buffer upload + schedule.
- `pipeline/dashboard.py` — writes `docs/index.html`.
- `pipeline/trends.py` — trend watcher, writes `state/trends.json`.
- `pipeline/hooks.py` — hook scorer and picker, reads `playbook.json`.
- `agents/<id>/agent.json` — voice, slots, Buffer channel ids.
- `agents/<id>/AGENT.md` — content rules for that agent.
- `agents/<id>/queue/*.json` — ready stories.
- `examples/story_example.json` — a full story file to copy.
- `assets/bed.mp3` — background music bed (generated).
- `fonts/` — Anton (captions, hook).
