#!/data/data/com.termux/files/usr/bin/bash
# Lets Claude (the assistant) work on this Android tablet over SSH through an encrypted
# Cloudflare quick tunnel. Only the holder of the matching private key can log in
# (key authentication only; the tunnel address alone is not enough).
# Run in Termux:   bash -c "$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/claude/computer-check-optimization-l2lweg/deploy/termux-connect.sh)"
# Stop access:     pkill cloudflared; pkill sshd   (and delete ~/.ssh/authorized_keys line 'claude-to-tablet')
set -e
KEY='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPmoOE6Kej7iZLbFqUE9pYxVeZQjc/Afixd7Zyd77WAu claude-to-tablet'

echo "== [1/4] Updating Termux (1-3 minutes)..."
yes | pkg upgrade -y -o Dpkg::Options::="--force-confnew" >/dev/null 2>&1 || true
echo "== [2/4] Installing openssh + cloudflared..."
pkg install -y openssh cloudflared >/dev/null 2>&1 || pkg install -y openssh cloudflared

echo "== [3/4] Allowing only Claude's key (no passwords)..."
mkdir -p ~/.ssh && chmod 700 ~/.ssh
touch ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys
grep -q 'claude-to-tablet' ~/.ssh/authorized_keys || echo "$KEY" >> ~/.ssh/authorized_keys
mkdir -p "$PREFIX/etc/ssh"
grep -q '^PasswordAuthentication no' "$PREFIX/etc/ssh/sshd_config" 2>/dev/null || echo 'PasswordAuthentication no' >> "$PREFIX/etc/ssh/sshd_config"
pkill sshd 2>/dev/null || true
sshd
termux-wake-lock 2>/dev/null || true

echo "== [4/4] Opening the encrypted tunnel... (keep Termux open)"
pkill cloudflared 2>/dev/null || true
cloudflared tunnel --no-autoupdate --url ssh://localhost:8022 2>&1 | tee "$HOME/tunnel.log" | \
  grep --line-buffered -o 'https://[a-z0-9-]*\.trycloudflare\.com' | while read -r u; do
    echo
    echo "=================================================="
    echo "  SEND THIS TO CLAUDE:   ${u#https://}"
    echo "=================================================="
    echo "  (keep this window open - closing Termux closes the connection)"
  done
