#!/data/data/com.termux/files/usr/bin/bash
# Install + start the bots (port 8000) and the signals app (port 8100) on an Android tablet (Termux). Termux's own Python packages do not match each other
# (pandas is built for another Python), so the system runs in a small Debian (proot-distro) where every
# library - including LightGBM for bot 4 - installs as a ready-made wheel. Only this tablet can open the app.
# Run in Termux:  bash -c "$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/claude/computer-check-optimization-l2lweg/deploy/tablet-install.sh)"
set -e
yes | pkg install -y proot-distro >/dev/null 2>&1
[ -d "$PREFIX/var/lib/proot-distro/containers/debian/rootfs" ] || [ -d "$PREFIX/var/lib/proot-distro/installed-rootfs/debian" ] || proot-distro install debian
proot-distro login debian -- bash -c '
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq python3 python3-venv git libgomp1 ca-certificates nodejs npm >/dev/null
cd /root
[ -d cryptppilot-ai ] || git clone -q --depth 1 -b claude/computer-check-optimization-l2lweg https://github.com/meirvbb-png/cryptppilot-ai.git
cd cryptppilot-ai && git pull -q || true
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt && cp requirements.txt .venv/installed.txt
(cd pinelab && npm install --silent --no-audit --no-fund) || echo "Pine Lab: npm install failed"
[ -f .env ] || cp .env.example .env
sed -i "/^HOST=/d; s/^APP_TOKEN=.*/APP_TOKEN=/" .env && echo "HOST=127.0.0.1" >> .env
[ -f sigapp.env ] || printf "SIG_HOST=127.0.0.1\nSIG_MIN_TURNOVER_FUT=1000000\nSIG_MIN_TURNOVER_SPOT=200000\n" > sigapp.env'
cp "$0" ~/tablet-install.sh 2>/dev/null || true
cat > ~/bots.sh <<'B'
#!/data/data/com.termux/files/usr/bin/bash
# Starts both apps on this tablet: bots http://localhost:8000  and  signals http://localhost:8100
termux-wake-lock 2>/dev/null
if ! pgrep -f "python -m app" >/dev/null; then
  nohup proot-distro login debian -- bash -c "cd /root/cryptppilot-ai && exec bash start.sh" > ~/bots.log 2>&1 &
fi
if ! pgrep -f "python -m sigapp" >/dev/null; then
  nohup proot-distro login debian -- bash -c "cd /root/cryptppilot-ai && while true; do .venv/bin/python -m sigapp; sleep 15; done" > ~/signals.log 2>&1 &
fi
echo "Bots: http://localhost:8000   Signals: http://localhost:8100"
B
chmod +x ~/bots.sh
# restart only the python processes (the restart loops bring them back on the new code in ~15 s)
pkill -f '^\.venv/bin/python -m sigapp' 2>/dev/null; pkill -f '^\.venv/bin/python -m app' 2>/dev/null
~/bots.sh
