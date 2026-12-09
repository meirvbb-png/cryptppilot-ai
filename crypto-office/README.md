# Crypto Office

A small office of AI agents for crypto **research** (read-only: no trading, no private keys).
A manager agent splits your request between role agents (`agents/*/role.md`); each runs through the
`claude` CLI on your own Claude subscription, with real public MEXC data (`tools/market.mjs`).
Each agent keeps notes in its `memory.md`.

Run (needs Node 22+ and a logged-in `claude` CLI):

    node server.mjs        # http://127.0.0.1:8787

Add an agent: create `agents/<name>/role.md` (first line `# Title`).
