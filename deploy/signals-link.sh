#!/data/data/com.termux/files/usr/bin/bash
# Secure https link to the signals app on this tablet (Cloudflare quick tunnel). The app asks for the access code
# printed below; the full link already contains it - share it only with yourself. Stop: Ctrl+C (or close Termux).
# Run in Termux:  bash -c "$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/claude/computer-check-optimization-l2lweg/deploy/signals-link.sh)"
command -v cloudflared >/dev/null || pkg install -y cloudflared >/dev/null 2>&1
TOK="$PREFIX/var/lib/proot-distro/containers/debian/rootfs/root/cryptppilot-ai/signals_data/token.txt"
for i in $(seq 1 30); do [ -f "$TOK" ] && curl -s -m 3 http://127.0.0.1:8100/ >/dev/null && break; [ $i = 1 ] && { echo "Starting the signals app..."; ~/bots.sh >/dev/null 2>&1; }; sleep 5; done
[ -f "$TOK" ] || { echo "The signals app is not running - run ./bots.sh and try again."; exit 1; }
CODE=$(cat "$TOK")
echo "Opening the secure link... (keep this window open)"
cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8100 2>&1 | grep --line-buffered -o 'https://[a-z0-9-]*\.trycloudflare\.com' | while read -r u; do
  echo
  echo "=================================================================="
  echo "  Signals app link (opens directly):"
  echo "  $u/?token=$CODE"
  echo
  echo "  Access code (if asked):  $CODE"
  echo "=================================================================="
  echo "  (works while this window is open; a new link each time)"
done
