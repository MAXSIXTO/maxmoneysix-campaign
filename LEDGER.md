# LEDGER — PROJECT WEALTH SIX (MAXMONEYSIX revenue pipeline)

One row per task. No secrets, no customer data, no private links.
Session: 2026-12-27/28. Worker: Hermes (local).

## QUEUE STATUS

| Task | Worker | Changes | Test evidence | URL | PASS / FAIL / BLOCKED | Next action | Resources used |
|---|---|---|---|---|---|---|---|
| P0 Recover Codex handoff | Hermes local | Created LEDGER.md; recovered all handoff artifacts (see below) | Codex session log parsed; Verification.md cross-checked against repos, branches and files on disk | https://github.com/MAXSIXTO/maxmoneysix-campaign | PASS | Continue P1 | $0 |
| P1 Casa buyer-specific access | Hermes local | Retired shared static gate code (MAXMONEY6, was readable in page source); per-buyer access codes (SHA-256 hashes only in repo, 100-code private pool); gate re-verifies on every load so revocation works; revoke→commit→push→Vercel redeploy path; store ZIP replaced with access-code build (same filename, description stays accurate); reina-bonus-fulfillment task extended with planner-code assign/email/revoke flow | 34 offline checks PASS (sha256 vectors vs node+hashlib, eligibility fixtures, pool lifecycle, revocation, codes.js consistency); Playwright persistence re-verified on new build (desktop 1366px + mobile 390px, refresh + reopen: daily/weekly/monthly/annual/notes all true); live browser: wrong code denied, shared code denied, valid code unlocks, persists reload, ?k= link unlocks + strips param; local file:// gate test PASS; live revocation verified end-to-end on 2 deployments (assign→revoke→push→redeploy→denied); store API read-back: exactly 2 files (new CASA build + original VERIFIED zip); product page 200 with cart control | https://la-reina-de-la-casa.vercel.app/phone/ | PASS (code + synthetic + live-gate) — BLOCKED: real-buyer receipt/delivery email needs 1 real order ($0 spend limit forbids test purchase; shop has 0 orders) | First real order exercises the email leg; rollback: git revert b39041e 2b2eca5 bdb9c5c, push, re-attach prior ZIP (local copy kept in Documents/MAXMONEYSIX-Commerce-20261227/) | $0 |

## P0 ARTIFACT LOCATIONS (recovered)

- Codex handoff session (final report): `~/.codex/sessions/2026/12/27/rollout-2026-12-27T17-49-13-*.jsonl`
- Verification report: `~/Documents/MAXMONEYSIX-Commerce-20261227/Verification.md`
- Four offline campaign drafts: `~/Documents/MAXMONEYSIX-Commerce-20261227/Campaigns.csv`
- Tested Casa release ZIP: `~/Documents/MAXMONEYSIX-Commerce-20261227/CASA_History_Update_1569253.zip`
- Campaign repo: `MAXSIXTO/maxmoneysix-campaign` (local `~/DEV/maxmoneysix-campaign`); Render service https://maxmoneysix-campaign.onrender.com
- Planner product repo: `MAXSIXTO/reina-planner-factory`; deployed working clone `~/Documents/MAXMONEYSIX-Commerce-20261227/source` (branch commerce/casa-mobile-fix-20261227 = origin/master). Deploy: push to master auto-deploys 3 Vercel projects (la-reina-de-la-casa, reina-planner-factory, reina-planner-vercel)
- Fulfillment task (apparel gifts): `~/.claude/scheduled-tasks/reina-bonus-fulfillment/SKILL.md`; inventory pool `~/OneDrive/Moved_From_Laptop/Downloads/LAREINACLAUDE/fourthwall-automation/` (giveaway_links.csv, processed_orders.txt)
- Eligibility checker: `tools/check_reina_gifts.py` on branch `commerce/casa-archive-qa-20261227` of the planner repo clone (commit 41989a1) — NOT on master
- Hustle Bot recovered build: `~/Downloads/MAXMONEYSIX_HUSTLE_BOT.html` (28,181 B, flat gold); alternates `C:/Dev/bots-to-sell/12-hustle-bots-html/maxmoneysix_caption_machine.html` (28,953 B, flat gold)
- Requested `MAXMONEYSIX_HUSTLE_BOT_METALLIC_GOLD.html`: MISSING (searched Downloads, Desktop, Documents, OneDrive, C:/Dev, repos) — P2 must rebuild metallic styling
- Standalone Cartel planner: NOT FOUND (59-listing audit found only the Cartel hoodie; local NARCO_PLANNER.html is "La Agenda · MAXMONEYSIX", not a verified Cartel planner release) — P3 pending approved price
- Fourthwall Platform API works with existing env credentials (read products/orders/giveaway packages; upload digital files) — verified in Codex session 2026-12-27

## CARRIED STATE (from Codex Verification.md 2026-12-27 — do not redo)

- Casa persistence + ZIP deployment: PASS (desktop/mobile history, restart, refresh; 3 Vercel deployments HTTP 200)
- Casa access gate: FAIL — shared static code `MAXMONEY6` visible in page source
- Hustle Bot: listing/cover live, 16/16 combos PASS at 2 widths; delivered file styling = flat gold, metallic build MISSING
- Apparel gifts: 50 Fourthwall single-use links verified (25 planner + 25 hustlebot) for exactly 2 product IDs (Casa tee 7c6eb3ee…, Casa crop hoodie 6ef0d4ec…); synthetic duplicate/cancel checks PASS; live send untested (zero orders)
- Zero Fourthwall orders as of 2026-12-27 (read-only query)
- Ads Manager: connector uninstalled, browser host unavailable → BLOCKED; 4 campaign drafts offline; GA4 present, no OpenAI purchase attribution
