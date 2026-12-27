---
name: video-vision
description: Analyze viral videos (TikTok, YouTube, Instagram Reels, or local files) into structured breakdown reports, accumulate them into a persistent cross-video pattern library via graphify, and draft new scripts that apply the learned patterns. Use for "/video-vision analyze <url>", "/video-vision script <topic>", or "/video-vision patterns".
argument-hint: "analyze <url-or-path> | script <topic> | patterns [--niche X]"
allowed-tools: Bash, Read, Agent, AskUserQuestion
user-invocable: true
---

# /video-vision

Orchestrates two existing skills — it does not reimplement either:

- **`watch`** (ingestion: downloads/reads a video, extracts frames, pulls transcript) — invoke it exactly as its own SKILL.md describes. Found at `C:\Users\Dell\.claude\plugins\marketplaces\claude-video\skills\watch\SKILL.md`; read it and follow its `SKILL_DIR` resolution, setup preflight, and invocation steps verbatim. On Windows use `python`, not `python3`, per that skill's own note.
- **`graphify`** (persistent pattern library: builds/queries a knowledge graph from a folder of markdown) — invoke it exactly as its own SKILL.md describes, found at `C:\Users\Dell\.claude\skills\graphify\SKILL.md`.

All commands below run with the current working directory set to this project's root: `pattern-library/` (the folder holding `raw/` and `graphify-out/`, inside the maxmoneysix-campaign repo). If the user invokes this from elsewhere, `cd` there first (or resolve paths absolute to it).

## `/video-vision analyze <url-or-path> [--niche NICHE] [--platform tiktok|youtube|reels|local]`

**Step 1 — watch the video.** Run the `watch` skill on `<url-or-path>` (default detail: `balanced`, unless the user asked for something else). Read every frame path it returns plus the transcript, exactly as `watch`'s own Step 3/4 describe.

**Step 2 — write the breakdown report.** Using the frames + transcript as evidence, write `raw/<slug>.md` (`<slug>` = short kebab-case id from the title/topic, deduplicate by appending `-2`, `-3` etc. if taken). Frontmatter:

```yaml
---
source_url: <the url, or "local:<filename>">
platform: <tiktok|youtube|reels|local, inferred if not given>
niche: <NICHE if given, else your best inferred topic tag>
date: <today, YYYY-MM-DD>
---
```

Then these sections, **always in this exact order and with these exact headings** — consistency here is what lets graphify's extraction cluster the same concept (e.g. "pattern interrupt") across different video reports instead of treating each report as unrelated:

1. `## Hook` — what happens in the first 1-3 seconds. Quote the verbatim opening line and/or describe the opening visual. Name *why* it stops the scroll.
2. `## Structure` — beat-by-beat outline with timestamps (`t=MM:SS`).
3. `## Pacing` — cut frequency, visual density, any dead air, how it compares to the platform norm.
4. `## Retention devices` — name the specific techniques used (open loop, pattern interrupt, curiosity gap, payoff delay, escalation, etc.) with the timestamp where each occurs. Use the same technique names across reports — do not invent a new name for a technique you've already named in an earlier report; check `raw/` for prior usage first if unsure.
5. `## Audio and text overlay` — music/sound choices, on-screen text/captions and how they're used.
6. `## CTA` — what it asks the viewer to do and where.
7. `## Why it worked` — a synthesis hypothesis connecting the above, not a restatement of them.

Do not write a section as "N/A" or skip evidence you have — if `watch` genuinely couldn't get a transcript or frames, say so plainly in the relevant section rather than fabricating detail (no-stubs rule: an honest gap beats a fake-complete report).

**Step 3 — fold into the graph.** From the `pattern-library/` root:
- First time ever (no `graphify-out/graph.json` yet): run the full `graphify` pipeline on `raw/` per its SKILL.md Steps 1-9.
- Every subsequent analysis: run `graphify raw --update` (incremental) per its `references/update.md` flow.

Report to the user: the report path, and a one-line summary of what changed in the graph (new nodes/communities, or "merged into existing X community").

## `/video-vision script <topic> [--niche NICHE] [--platform ...]`

**Step 1 — query the pattern library.** If `graphify-out/graph.json` doesn't exist yet, tell the user there's nothing analyzed yet and suggest running `/video-vision analyze` first — do not fabricate patterns from general knowledge and present them as if they came from the library. If it exists, run:

```
graphify query "What hook and retention patterns work best for <topic/niche>?"
```

If that returns nothing relevant (niche too narrow), fall back to a broader query against the whole corpus and say so.

**Step 2 — draft the script.** Write an outline/script for `<topic>` that applies 2-4 concrete patterns from the query result. For each beat, cite which source report/video it's drawn from (e.g. "Hook: cold-open question, per `raw/some-video.md`"). This is what makes it a script grounded in the library rather than generic advice.

**Step 3 — save.** Write to `scripts/<slug>.md` with a frontmatter line listing the source reports it drew from.

## `/video-vision patterns [--niche NICHE]`

Read `graphify-out/GRAPH_REPORT.md` directly (no rebuild, no new analysis) and paste the **God Nodes**, **Surprising Connections**, and **Suggested Questions** sections to the user, filtered to `NICHE` if the user's reports carry niche tags matching it. If `graphify-out/` doesn't exist yet, say so — don't invent a summary.

## Honesty

Never present a script or report section as complete when the underlying evidence (frames, transcript, or graph query) came back empty or failed. Say what's missing and why, per the no-stubs/no-placeholders rule.
