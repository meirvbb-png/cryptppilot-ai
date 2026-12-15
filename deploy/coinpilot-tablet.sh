#!/data/data/com.termux/files/usr/bin/bash
# CoinPilot on the tablet — standalone, no tunnel, no geo-blocks.
# The tablet's Israeli IP reaches Binance / Bybit / MEXC freely, so EVERY agent has data,
# including 🐋 crowd-positioning (Binance long/short) that the US cloud can't see.
#
# Run once in Termux (keep the window open):
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/claude/computer-check-optimization-l2lweg/deploy/coinpilot-tablet.sh)"
#
# What it does: installs what's missing, clones/updates the repo, runs CoinPilot on the tablet,
# opens it at  http://localhost:8300 , and every minute pulls any new code I push and restarts.
# No global `set -e` — a single transient failure shouldn't abort the whole launcher.
termux-wake-lock 2>/dev/null || true                     # FIRST: stop Android killing us mid-install
BRANCH="claude/computer-check-optimization-l2lweg"
REPO="https://github.com/meirvbb-png/cryptppilot-ai"
PORT=8300
# Access code: pass your own with  CP_TOKEN=... bash coinpilot-tablet.sh  (or as the first argument).
# If you don't pass one, the tablet makes its own and prints it below.
TOKEN="${CP_TOKEN:-$1}"
[ -n "$TOKEN" ] || TOKEN="$(cat /data/data/com.termux/files/usr/tmp/.cp_token 2>/dev/null || true)"
if [ -z "$TOKEN" ]; then
  TOKEN="$(tr -dc A-Za-z0-9 </dev/urandom | head -c 12)"
  echo "$TOKEN" > /data/data/com.termux/files/usr/tmp/.cp_token 2>/dev/null || true
fi

echo "== CoinPilot טבלט =="
echo "[1/4] מתקין כלים (proot-distro, git, curl)…"
yes | pkg update >/dev/null 2>&1 || true
pkg install -y proot-distro git curl >/dev/null 2>&1 || true

ROOTFS="${PREFIX:-/data/data/com.termux/files/usr}/var/lib/proot-distro/installed-rootfs/debian"

# Self-healing: a real health-check. If Debian can actually run a command, it's fine.
# If it's missing, half-installed, or locked ("busy") from an interrupted run, clean it
# out completely and install fresh — so the user only ever runs ONE command.
if proot-distro login debian -- true 2>/dev/null; then
  echo "[2/4] Debian מוכן ✓"
else
  echo "[2/4] מכין Debian (מנקה שאריות אם יש, ומתקין נקי — ~כמה דקות, אל תסגור/תנעל)…"
  pkill -9 proot 2>/dev/null || true          # kill any stuck proot from an interrupted run
  sleep 1
  proot-distro remove debian >/dev/null 2>&1 || true
  rm -rf "$ROOTFS" "$ROOTFS.lock" 2>/dev/null || true
  proot-distro install debian || {
    echo '  ❌ ההתקנה נקטעה. ודא שהמסך דלוק ו-Termux בחזית, ופשוט הרץ שוב את אותה פקודה — זה ינקה וימשיך.'
    exit 1; }
fi

run() { proot-distro login debian -- bash -lc "$1"; }

# first-time setup inside Debian: clone + venv + deps (visible, so a slow step doesn't look frozen)
echo "[3/4] מגדיר את האפליקציה (clone + ספריות, פעם ראשונה לוקח כמה דקות)…"
run "
  apt-get update -qq >/dev/null 2>&1 || true
  command -v python3 >/dev/null 2>&1 || apt-get install -y -qq python3 python3-venv python3-pip git >/dev/null 2>&1
  cd /root || exit 1
  [ -d cryptppilot-ai ] || git clone -q -b $BRANCH $REPO cryptppilot-ai || exit 1
  cd cryptppilot-ai && git fetch -q origin $BRANCH && git reset --hard -q origin/$BRANCH
  [ -d .venv ] || python3 -m venv .venv
  cmp -s coinpilot/requirements.txt .venv/cp-installed.txt 2>/dev/null || {
    .venv/bin/pip install -q -r coinpilot/requirements.txt && cp coinpilot/requirements.txt .venv/cp-installed.txt
  }
" || { echo '  ❌ ההגדרה נכשלה. הרץ שוב את אותה פקודה.'; exit 1; }
echo "[4/4] מפעיל…"

# Optional: AI news agent. Put your key in CP_LLM_KEY to turn it on. Stays private on the tablet.
# Works with any OpenAI-compatible provider — just set the three CP_LLM_* vars:
#   Groq (free, default):  CP_LLM_BASE=https://api.groq.com/openai/v1              CP_LLM_MODEL=openai/gpt-oss-120b
#   Google Gemini (free):  CP_LLM_BASE=https://generativelanguage.googleapis.com/v1beta/openai  CP_LLM_MODEL=gemini-2.0-flash
#     (get a free key at https://aistudio.google.com/apikey — no OAuth, no account-ban risk)
#   OpenAI:                CP_LLM_BASE=https://api.openai.com/v1                   CP_LLM_MODEL=gpt-4o-mini
# Persist settings so a reboot (Termux:Boot) restarts with the same token + news-agent key.
ENVFILE="$HOME/.coinpilot.env"
[ -f "$ENVFILE" ] && . "$ENVFILE" || true
LLM_KEY="${CP_LLM_KEY:-${LLM_KEY:-}}"
LLM_BASE="${CP_LLM_BASE:-${LLM_BASE:-https://api.groq.com/openai/v1}}"
LLM_MODEL="${CP_LLM_MODEL:-${LLM_MODEL:-openai/gpt-oss-120b}}"
{ echo "CP_TOKEN='$TOKEN'"; echo "LLM_KEY='$LLM_KEY'"; echo "LLM_BASE='$LLM_BASE'"; echo "LLM_MODEL='$LLM_MODEL'"; } > "$ENVFILE" 2>/dev/null || true

# Permanent connection: auto-start on every device boot (needs the free "Termux:Boot" app installed once).
mkdir -p "$HOME/.termux/boot" 2>/dev/null || true
cat > "$HOME/.termux/boot/coinpilot-boot.sh" <<BOOT 2>/dev/null || true
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock 2>/dev/null || true
. "$ENVFILE" 2>/dev/null || true
export CP_TOKEN CP_LLM_KEY="\$LLM_KEY" CP_LLM_BASE="\$LLM_BASE" CP_LLM_MODEL="\$LLM_MODEL"
exec bash -c "\$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/$BRANCH/deploy/coinpilot-tablet.sh)" >\$HOME/coinpilot-boot.log 2>&1
BOOT
chmod +x "$HOME/.termux/boot/coinpilot-boot.sh" 2>/dev/null || true

echo "=================================================================="
echo "  ✅ CoinPilot עולה על הטבלט — כל הסוכנים עם נתונים מלאים (כולל 🐋)."
echo "  פתח בדפדפן:  http://localhost:$PORT"
echo "  קוד גישה (להקליד בטופס, לא להוסיף לכתובת):  $TOKEN"
echo "  🔁 עדכון אוטומטי + הפעלה-בעלייה (Termux:Boot) פעילים."
echo "     ל-Termux:Boot: התקן פעם אחת את האפליקציה החינמית (F-Droid) ופתח אותה."
echo "  השאר את החלון פתוח. לעצור: Ctrl+C."
echo "=================================================================="

# Run the app in the FOREGROUND of a single long-lived proot session, so proot never
# tears the Debian guest down and kills Python (that was the 'terminated with signal 15').
# A git-update watcher runs as a background job INSIDE the same guest and restarts the app
# when new code is pushed; the foreground loop restarts the app if it ever exits.
exec proot-distro login debian -- bash -lc "
  cd /root/cryptppilot-ai || exit 1
  export CP_TOKEN='$TOKEN' CP_PORT='$PORT' CP_DATA_DIR=/root/coinpilot_data
  export CP_LLM_KEY='$LLM_KEY' CP_LLM_BASE='$LLM_BASE' CP_LLM_MODEL='$LLM_MODEL'
  ( while true; do
      sleep 60
      git fetch -q origin $BRANCH 2>/dev/null || continue
      L=\$(git rev-parse HEAD 2>/dev/null); R=\$(git rev-parse origin/$BRANCH 2>/dev/null)
      if [ -n \"\$R\" ] && [ \"\$L\" != \"\$R\" ]; then
        git reset --hard -q origin/$BRANCH
        cmp -s coinpilot/requirements.txt .venv/cp-installed.txt || { .venv/bin/pip install -q -r coinpilot/requirements.txt && cp coinpilot/requirements.txt .venv/cp-installed.txt; }
        echo '[עדכון] קוד חדש נמשך — מפעיל מחדש…'
        pkill -f coinpilot.main 2>/dev/null || true
      fi
    done ) &
  while true; do
    .venv/bin/python -m coinpilot.main
    echo '[אזהרה] האפליקציה נעצרה — מפעיל מחדש בעוד 3 שניות…'
    sleep 3
  done
"
