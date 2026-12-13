# Scout App

Phone app (PWA, Cloudflare Worker + KV) that shows reports of the `crypto-scout` agent (`.claude/agents/crypto-scout.md`).
The agent is Claude, run by a scheduled session (`agent/RUN.md`); it validates and publishes its report with `agent/post_report.py`.
The Worker only stores settings/requests and serves reports. No trading, no exchange keys.

- Build: `python3 build.py` → `dist/worker.js` (KV binding `KV`, secret `ACCESS_KEY`).
- Open the app once with `#key=<ACCESS_KEY>` in the URL; it is saved in the phone.
