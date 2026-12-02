#!/data/data/com.termux/files/usr/bin/bash
# Install + start the bots on an Android tablet (Termux). Termux's own Python packages do not match each other
# (pandas is built for another Python), so the system runs in a small Debian (proot-distro) where every
# library - including LightGBM for bot 4 - installs as a ready-made wheel. Only this tablet can open the app.
# Run in Termux:  bash -c "$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/claude/computer-check-optimization-l2lweg/deploy/tablet-install.sh)"
set -e
yes | pkg install -y proot-distro >/dev/null 2>&1
proot-distro list 2>/dev/null | grep -q "debian.*installed" || proot-distro install debian
proot-distro login debian -- bash -c '
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq python3 python3-venv git libgomp1 ca-certificates >/dev/null
cd /root
[ -d cryptppilot-ai ] || git clone -q --depth 1 -b claude/computer-check-optimization-l2lweg https://github.com/meirvbb-png/cryptppilot-ai.git
cd cryptppilot-ai && git pull -q || true
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt && cp requirements.txt .venv/installed.txt
[ -f .env ] || cp .env.example .env
sed -i "/^HOST=/d; s/^APP_TOKEN=.*/APP_TOKEN=/" .env && echo "HOST=127.0.0.1" >> .env'
cp "$0" ~/tablet-install.sh 2>/dev/null || true
cat > ~/bots.sh <<'B'
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock 2>/dev/null
if pgrep -f "python -m app" >/dev/null; then echo "Bots already running - open http://localhost:8000"; exit 0; fi
nohup proot-distro login debian -- bash -c "cd /root/cryptppilot-ai && exec bash start.sh" > ~/bots.log 2>&1 &
echo "Starting... in ~2 minutes open http://localhost:8000 in Chrome"
B
chmod +x ~/bots.sh && ~/bots.sh
