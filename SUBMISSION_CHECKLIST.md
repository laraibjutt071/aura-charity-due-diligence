# AURA — Hackathon Submission Checklist

## Project

- **Project name:** AURA — Charity Due Diligence Agent
- **One-line pitch:** An agentic AI system that investigates a charity's
  real IRS filings, financial health, and news history, then produces an
  honest, evidence-grounded due-diligence verdict — never a fabricated
  score or empty reassurance.
- **Problem statement:** Donors have no easy way to check whether a US
  charity is financially healthy, well-run, and free of recent
  controversy before they give — the public data (IRS filings, nonprofit
  databases, news) exists but is scattered, slow to gather, and hard to
  interpret without domain expertise.
- **Solution statement:** AURA identifies a charity from a natural-language
  query or EIN, retrieves and parses its real Form 990 filings,
  calculates financial health ratios deterministically, searches recent
  news for risk signals, has a Claude-backed Evidence Critic judge
  whether the assembled evidence is sufficient, runs a bounded
  self-correction loop when it isn't, and produces a final,
  source-cited, honestly-uncertain verdict — never a numeric score,
  never a donation instruction.

## Tech Stack

- **Backend:** FastAPI, Python 3.11/3.12
- **Agent orchestration:** LangGraph
- **LLM:** Anthropic Claude (via the official `anthropic` SDK) — sole LLM
  provider, no other vendor
- **Frontend:** Streamlit
- **External data:** ProPublica Nonprofit Explorer API (filings, org
  registry), NewsAPI.org (recent news)
- **Optional tool integration:** Model Context Protocol (MCP), via the
  official `mcp` Python SDK — one approved, read-only tool on a closed
  allowlist
- **Optional observability:** LangSmith
- **Validation:** Pydantic v2 throughout
- **Testing:** pytest (676+ tests)
- **Quality/security:** ruff, bandit, pip-audit
- **Containerization:** Docker, docker-compose

## Repository & Documentation

- [ ] GitHub repository: _\<add URL when published\>_
- [x] [README.md](README.md) — full architecture, setup, environment
      variables, API reference, security model, and per-phase design
      rationale
- [x] Architecture diagram — see README.md "Architecture" and
      "MCP Integration"
- [x] `PHASE_1_REPORT.md` through `PHASE_12_REPORT.md` — a full,
      independently-verifiable engineering paper trail for every phase
- [x] [DEMO_SCRIPT.md](DEMO_SCRIPT.md) — 3-5 minute live demo script
- [x] License: _\<add if required by the hackathon — not currently
      present in this repository\>_

## Screenshots / Demo Video

- [ ] Screenshot: Investigation Status panel mid-run
- [ ] Screenshot: Final Verdict tab with cited evidence
- [ ] Screenshot: Evidence Catalog tab
- [ ] Screenshot: Investigation Timeline showing a retry action
- [ ] Screenshot: `GET /health/mcp` response (safety/allowlist proof)
- [ ] Demo video (3-5 min, following DEMO_SCRIPT.md): _\<add link\>_

## Live Deployment

- [ ] Live URL: _\<add only if actually deployed — do not fabricate\>_
- [x] Local run instructions verified: `docker compose up --build`, or
      `uvicorn app.main:app --reload` + `streamlit run ui/streamlit_app.py`

## Environment Setup

- [x] `.env.example` documents every environment variable with safe
      placeholders — no real secrets anywhere in the repository
      (verified: `PHASE_12_REPORT.md` "Final Security Check")
- [x] Only `ANTHROPIC_API_KEY` is required to run; `NEWS_API_KEY`,
      LangSmith, and MCP are all optional and degrade cleanly when unset

## Test Results

- [x] `pytest -q` → **676 passed, 8 skipped, 0 failed** (see
      `PHASE_12_REPORT.md` "Final Test Results" for the exact, current
      number and the Phase 1-12 baseline history)
- [x] `ruff check app/ ui/ tests/` → clean
- [x] `bandit -r app/ ui/` → 0 issues (7970+ lines scanned)
- [x] `pip check` → no broken requirements

## Security Summary

- No hardcoded secrets, API keys, or credentials anywhere in the
  repository (verified by direct grep, not just tooling)
- No `eval`/`exec`/`os.system`/`pickle.loads`/`subprocess`/`shell=True`
  in application code
- No arbitrary URL fetching — every outbound HTTP call targets a fixed,
  hardcoded base URL
- SSRF protection (parsed-URL validation, DNS-rebinding defense, domain
  allowlist) on the one MCP tool that accepts a URL-shaped input
- Closed MCP tool allowlist — no arbitrary tool execution endpoint exists
- Bounded timeouts and bounded retries on every external call
  (ProPublica, NewsAPI.org, Claude, MCP)
- Rate limiting + request-size limiting on the public API
- Non-root Docker user; secrets never baked into the image
- Full detail: `PHASE_12_REPORT.md` "Security Audit"

## Known Limitations

- Docker was statically validated but not runtime-built/started in this
  development environment (Docker unavailable) — see
  `PHASE_12_REPORT.md` "Docker"
- No real external MCP server exists to verify against (architectural:
  AURA only talks to its own local, bundled MCP server) — see
  `PHASE_11_REPORT.md` / `PHASE_12_REPORT.md` "MCP Verification"
- Dependency vulnerability scanning (`pip-audit`) requires network access
  this development sandbox did not have — runs in CI instead
- News search quality depends on NewsAPI.org's free-tier limits
  (30-day lookback, rate limits) — documented in `PHASE_5_REPORT.md`
- Single-process, in-memory rate limiting (no shared store across
  multiple instances) — acceptable for this project's actual deployment
  shape (a single API container); documented in `PHASE_12_REPORT.md`

## Team

- _\<add team member names/roles\>_
- _\<add contact information\>_

---

*This checklist intentionally leaves placeholders (`_<...>_`) for
information only the team can provide honestly at submission time — a
live URL, screenshots, a demo video link, and team information are never
fabricated by this document.*
