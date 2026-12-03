#!/data/data/com.termux/files/usr/bin/bash
# Auto-update loop for the tablet: pulls the latest code from GitHub every minute and restarts the apps on it.
# This is how Claude "installs on the tablet" with NO tunnel and NO blocks — Claude pushes to GitHub, the tablet
# pulls. The tablet's Israeli IP reaches Binance/Bybit/MEXC freely, so every agent (incl. 🐋 positioning) has data.
#
# Run once in Termux:
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/claude/computer-check-optimization-l2lweg/deploy/tablet-autoupdate.sh)"
# Keep the Termux window open. Stop: Ctrl+C.
BRANCH="claude/computer-check-optimization-l2lweg"
termux-wake-lock 2>/dev/null                               # keep Android from sleeping the loop
# make sure the apps are installed and running first
[ -f ~/bots.sh ] || bash -c "$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/$BRANCH/deploy/tablet-install.sh)"
echo "=================================================================="
echo "  עדכון אוטומטי פעיל. הטבלט ימשוך כל קוד חדש שאני דוחף, כל דקה."
echo "  השאר את החלון הזה פתוח. לעצור: Ctrl+C"
echo "=================================================================="
LAST=""
while true; do
  NEW=$(proot-distro login debian -- bash -c "
    cd /root/cryptppilot-ai 2>/dev/null || exit 0
    git fetch -q origin $BRANCH 2>/dev/null
    LOCAL=\$(git rev-parse HEAD 2>/dev/null)
    REMOTE=\$(git rev-parse origin/$BRANCH 2>/dev/null)
    if [ \"\$LOCAL\" != \"\$REMOTE\" ]; then
      git reset --hard -q origin/$BRANCH
      # reinstall deps only when requirements.txt changed
      cmp -s requirements.txt .venv/installed.txt || { .venv/bin/pip install -q -r requirements.txt && cp requirements.txt .venv/installed.txt; }
      echo \"\$REMOTE\"
    fi
  ")
  if [ -n "$NEW" ] && [ "$NEW" != "$LAST" ]; then
    echo "[$(date +%H:%M)] קוד חדש נמשך (${NEW:0:7}) — מפעיל מחדש…"
    pkill -f '^\.venv/bin/python -m sigapp' 2>/dev/null
    pkill -f '^\.venv/bin/python -m app' 2>/dev/null
    ~/bots.sh >/dev/null 2>&1
    LAST="$NEW"
  fi
  sleep 60
done
