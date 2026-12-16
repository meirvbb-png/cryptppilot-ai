"""Read-only explanation of the desk snapshot.

This module must not open, change, or close a paper trade. The chat box calls `answer`
and nothing else.
"""


def answer(question, snap):
    q = (question or "").strip()
    if not q:
        raise ValueError("empty question")
    q = q[:500]
    low = q.lower()
    refuse = any(w in low for w in (
        "buy", "sell", "close", "order", "cancel", "flatten", "leverage",
        "קנה", "מכור", "סגור", "פקוד", "מינוף",
    ))
    agents = {a["id"]: a for a in snap.get("agents") or []}
    lines = []
    if refuse:
        lines.append("I can't place, change, or close orders. I can only explain what the agents are doing.")
    if snap.get("replay"):
        lines.append("This view is a replay fixture, not the live paper book.")
    summary = snap.get("summary") or {}
    if summary:
        lines.append(
            f"Paper equity ${summary.get('equity')} · drawdown {summary.get('drawdown_pct')}% from the peak · "
            f"heat {summary.get('heat_pct')}% of a {summary.get('heat_cap')}% cap · {summary.get('open')} open."
        )
    wanted = [a for a in (snap.get("agents") or []) if a["id"] in low or a["name"].lower() in low]
    show = wanted or list(agents.values())
    for a in show:
        lines.append(f"{a['name']} ({a.get('signal') or a.get('tone')}): {a.get('reason') or a.get('status')}")
    positions = snap.get("positions") or []
    if positions and (not wanted or any(w in low for w in ("position", "trade", "book", "פוזי", "עסקה"))):
        for p in positions[:6]:
            side = "long" if p["side"] > 0 else "short"
            lines.append(
                f"{p['coin']} {side} from {p['entry']:.6g}, stop {p['sl']:.6g}"
                + (f", target {p['tp']:.6g}" if p.get("tp") else "")
                + f", {p.get('r', 0):+.2f}R, unrealized ${p.get('upnl', 0):.2f}."
            )
    if not lines:
        lines.append("Nothing is open, and the agents are idle.")
    return dict(answer=" ".join(lines), src="rules", can_trade=False)
