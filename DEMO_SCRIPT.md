# AURA — Hackathon Demo Script

A 3-5 minute walkthrough matched to the actual, verified implementation
(Phases 1-12). Every claim below corresponds to real code and real tests
— nothing here is aspirational.

**Setup before demoing:** `docker compose up --build` (or `uvicorn app.main:app --reload`
+ `streamlit run ui/streamlit_app.py` in two terminals), with a real
`ANTHROPIC_API_KEY` in `.env`. A real `NEWS_API_KEY` makes the news step
more interesting but is not required.

---

## 0:00 — Problem

> "Donors usually see a polished charity website and a big 'Donate Now'
> button — but nothing tells them whether the evidence behind that
> charity is current, consistent, or even complete. Is the filing three
> years old? Is there an unresolved allegation in the news? Nobody
> checks before they give."

## 0:30 — AURA introduction

> "AURA investigates a charity before a donation decision — like a
> due-diligence analyst, not a search engine. It pulls real IRS Form 990
> filings, calculates financial health deterministically, searches
> recent news, and has an AI Evidence Critic decide whether what it
> found is actually enough to trust."

Open the Streamlit dashboard. Point out the "charity name or EIN" input
— this is real, not a canned demo screen.

## 1:00 — Live investigation

Type a real charity name (e.g. "American Red Cross") and click **Start
Investigation**. While it runs, narrate the Investigation Status panel
as each stage actually completes:

- **Identity resolution** — matched against the real ProPublica
  Nonprofit Explorer registry, not a local database.
- **Filing Intelligence** — the real, most recent usable Form 990 for
  that EIN, with its filing year and freshness clearly labeled.
- **Financial Analysis** — ratios calculated by plain Python from the
  filing's own numbers, each showing `calculated` or `not_calculable`
  (never a silently-guessed 0).
- **News** — recent coverage, classified as `reported_allegation` /
  `regulatory_finding` / `reported_event` — never blurred together.
- **Evidence Critic** — Claude's read on whether all of that is
  sufficient, fresh, and consistent enough to trust.

## 2:00 — Agentic behavior (the "wow" moment)

Pick a charity likely to trigger a gap (an obscure one with a stale
filing, or use the DEMO_SCRIPT's suggested test case with `AURA_MCP_ENABLED=true`
and a filing whose source quality the Critic rates "weak"). Show:

> "Watch what happens when the evidence isn't good enough the first
> time."

Point at the **Investigation Timeline** tab: the Evidence Critic said
"needs more evidence," AURA's own deterministic planner (not Claude)
picked exactly one safe, allowlisted next step — fetch a newer filing,
broaden the news search window, or (if MCP is enabled) verify the
filing's source domain — executed it, and re-ran the Critic. This is
bounded (`AURA_MAX_INVESTIGATION_RETRIES`, default 2) — it can't loop
forever.

> "Claude never decides what to try next by free text — it only reports
> structured facts about the evidence. A fixed piece of Python code
> reads those facts and picks the next allowlisted action. Claude can't
> invent a new tool or a new action type even if it wanted to."

## 2:45 — Explainability

Switch to the **Final Verdict** tab:

- **Verdict** category (favorable / caution / significant concerns /
  insufficient evidence) and **confidence**.
- **Why** — each reason and concern cites a real `evidence_id` (e.g.
  `FIN-001`, `NEWS-002`) from the **Evidence Catalog** tab — click one
  to show it's a real, traceable source, not a hallucinated citation.
- **Limitations** and **unresolved questions** — shown explicitly, not
  hidden.

> "Every single claim in that verdict points back to a real piece of
> evidence AURA actually collected. If Claude tried to cite a source
> that isn't in the catalog, AURA discards the entire assessment rather
> than show it — that's tested directly."

## 3:30 — Safety

> "A few things AURA will never do, by construction, not just by
> instruction:"

- No invented financial numbers — a missing figure stays `null`,
  never becomes a fake zero.
- No numeric charity score, ever — the schema has no field that could
  hold one.
- No arbitrary tools — MCP (the optional external tool layer) has
  exactly one approved, read-only tool on a closed allowlist, with SSRF
  protection and bounded retries. Show `GET /health/mcp` in a terminal.
- No unlimited agent loop — the retry loop is hard-capped, and every
  investigation is exactly one Claude-orchestrated pass, never a
  recursive/open-ended agent.
- Allegations stay allegations — a `reported_allegation` never becomes
  "confirmed" anywhere in the pipeline.
- Insufficient evidence stays insufficient — if the Evidence Critic
  never completes, or explicitly says the evidence isn't enough, the
  final verdict is deterministically forced to `insufficient_evidence`
  **without even calling Claude again** — that override can't be
  reasoned around.

## 4:00 — Closing

> "AURA doesn't tell donors what they want to hear. It tells them what
> the available evidence actually supports — and says so honestly when
> it doesn't have enough. That's the whole point."

---

### Backup talking points (if asked)

- **"Is this production-ready?"** — Phase 12 added rate limiting,
  request size limits, a bounded LLM timeout, non-root Docker, CI, a
  clean `bandit`/`ruff` security scan, and 676+ passing tests across 12
  phases. See `PHASE_12_REPORT.md`.
- **"What's mocked vs. real?"** — ProPublica and NewsAPI.org calls are
  real; Claude calls are real when `ANTHROPIC_API_KEY` is set. The test
  suite mocks all three for determinism and to avoid burning API
  credits on every CI run — see `README.md` "Testing".
- **"Why no charity score?"** — deliberate design choice: a single
  number would hide exactly the nuance (freshness, source quality,
  conflicting evidence) that this project exists to surface.
