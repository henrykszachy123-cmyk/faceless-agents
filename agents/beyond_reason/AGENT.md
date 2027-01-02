# Agent: Beyond Reason (`beyond_reason`)

Faceless short-video agent. True stories that sound impossible.

## Content rules (what the story writer must follow)

- One real, named person (or real crew) who survived something impossible.
- The hook is a fact, not a question: "SHE FELL 3,000 m AND WALKED OUT".
- 50–70 s. 12–17 short sentences. Spoken, simple English.
- Every fact must be checked against 2+ sources (news, NASA, official reports).
- Photos: real archive photos from Wikimedia Commons only. Free licence:
  public domain, CC0, CC BY, CC BY-SA. The licence and author go in the
  YouTube description. Never use AI pictures of real people.
- On-screen chip: `TRUE STORY · <year>`. End card: one short line + credits line.
- Caption (TikTok / Instagram): 2 lines + hashtags.
- Description (YouTube): full story, sources, photo credits, music note.
- AI label ON (real photos, AI voice). Voice is labelled as AI in the description.

## Output (what the agent does every day)

- 12:30 Warsaw: video 1 -> Instagram + TikTok
- 18:00 Warsaw: video 2 -> Instagram + TikTok
- Voice: Piper local voice `en_US-ryan-high`, rate `-2%` (free, runs on the runner).
- YouTube: direct upload with the YouTube Data API at 12:30 and 18:00 Warsaw
  (2 Shorts per day; `youtube.maxPerRun` caps uploads per daily run).
  It is off until the secrets `YT_CLIENT_ID`, `YT_CLIENT_SECRET` and
  `YT_REFRESH_TOKEN_BEYOND_REASON` are set (Buffer's free plan blocks YouTube).
- Caption is used for IG/TikTok; description is used for YouTube.

## How to add stories

Put a JSON file in `queue/` (I write these). Fields:

- `id`, `title` (YouTube title), `hook` (use `|` for a line break), `chip`, `endcard` [big line, small line]
- `hooks` (optional): other hook variants for the same story. The runner scores them with `playbook.json` and uses the best one (see `pipeline/hooks.py`).
- `script`: list of sentences, in spoken order
- `photos`: list of Wikimedia Commons file titles (without `File:`)
- `scenes`: list of `[photo index (0-based), first sentence (1-based), last sentence (1-based)]`
- `caption` (IG/TikTok), `description` (YouTube)

The daily workflow builds the video (photos + voice + captions + music) and
schedules it in Buffer. Posted stories are recorded in `state/<agent>.json`.

## Buffer account

Uses the existing Beyond Reason Buffer account (free plan: 3 channels,
~10 scheduled posts per channel). Each new agent needs its own Buffer
account and its own secret `BUFFER_KEY_<AGENT_ID_UPPER>`.
