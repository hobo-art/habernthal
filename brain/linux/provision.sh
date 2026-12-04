#!/usr/bin/env bash
# Habernthal HomeOS Brain — Ubuntu 24.04 LTS Server Provisioning Script
# Target hardware: Acer Aspire 7 A715-42G-R0DS (Ryzen 5 5500U, GTX 1650, Intel AX200, Realtek GbE)
#
# Usage:
#   sudo bash brain/linux/provision.sh [--with-nvidia] [--with-tailscale] [--hostname habernthal]
#
# Idempotent: safe to re-run after updates.

set -euo pipefail

HOSTNAME_TARGET="habernthal"
WITH_NVIDIA=false
WITH_TAILSCALE=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-nvidia) WITH_NVIDIA=true; shift ;;
    --with-tailscale) WITH_TAILSCALE=true; shift ;;
    --hostname) HOSTNAME_TARGET="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: sudo bash $0 [--with-nvidia] [--with-tailscale] [--hostname habernthal]"
      exit 0
      ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

if [[ $EUID -ne 0 ]]; then
  echo "Please run as root (sudo bash $0 ...)." >&2
  exit 1
fi

PRIMARY_USER="${SUDO_USER:-govind}"
if ! id "$PRIMARY_USER" &>/dev/null; then
  echo "User '$PRIMARY_USER' does not exist." >&2
  exit 1
fi

echo "=== Habernthal HomeOS Brain Provisioning ==="
echo "Host: $HOSTNAME_TARGET | User: $PRIMARY_USER | NVIDIA: $WITH_NVIDIA | Tailscale: $WITH_TAILSCALE"

# 1. Hostname & timezone
echo "[1/8] Setting hostname ($HOSTNAME_TARGET) and Europe/Berlin timezone..."
hostnamectl set-hostname "$HOSTNAME_TARGET"
timedatectl set-timezone Europe/Berlin || true

# 2. Core packages (pure headless server — zero desktop environment)
echo "[2/8] Installing core server packages..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y \
  avahi-daemon avahi-utils \
  bluez bluetooth \
  curl wget git jq tmux htop \
  exfatprogs parted cloud-guest-utils \
  ethtool wakeonlan \
  lm-sensors nvme-cli \
  python3 python3-venv python3-pip \
  restic rclone sqlite3 \
  ufw unattended-upgrades

# Ensure avahi (.local mDNS) & bluetooth are enabled
systemctl enable --now avahi-daemon
systemctl enable --now bluetooth
usermod -aG bluetooth "$PRIMARY_USER" || true

# 3. 24/7 Lid-Closed Server Mode (ignore lid switch + disable sleep/hibernate)
echo "[3/8] Configuring 24/7 lid-closed server mode..."
mkdir -p /etc/systemd/logind.conf.d
cat >/etc/systemd/logind.conf.d/99-habernthal-server.conf <<'EOF'
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
IdleAction=ignore
EOF
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
systemctl restart systemd-logind || true

# Blank built-in laptop panel after 60s of idle console so the screen stays dark & cool
if grep -q '^GRUB_CMDLINE_LINUX_DEFAULT=' /etc/default/grub; then
  if ! grep -q 'consoleblank=60' /etc/default/grub; then
    sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT="\([^"]*\)"/GRUB_CMDLINE_LINUX_DEFAULT="\1 consoleblank=60"/' /etc/default/grub
    update-grub
  fi
fi

# 4. Wake-on-LAN on wired Ethernet (Realtek r8169)
echo "[4/8] Enabling Wake-on-LAN on wired Ethernet (if present)..."
ETH_IFACE=$(ip -o link show | awk -F': ' '$2 ~ /^(en|eth)/ {print $2; exit}')
if [[ -n "${ETH_IFACE:-}" ]]; then
  cat >/etc/systemd/system/habernthal-wol.service <<EOF
[Unit]
Description=Enable Wake-on-LAN on ${ETH_IFACE}
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/sbin/ethtool -s ${ETH_IFACE} wol g

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable --now habernthal-wol.service || true
  echo "  -> Enabled WoL on $ETH_IFACE"
else
  echo "  -> No wired Ethernet interface detected yet (will configure once plugged in)."
fi

# 5. Firewall (UFW)
echo "[5/8] Configuring UFW firewall (LAN + SSH + mDNS + HomeOS)..."
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp comment 'SSH'
ufw allow from 192.168.0.0/24 to any port 8080 proto tcp comment 'HomeOS LAN UI/API'
ufw allow from 192.168.0.0/24 to any port 5353 proto udp comment 'mDNS Avahi'
ufw allow in on tailscale0 comment 'Tailscale tailnet'
ufw --force enable

# 6. Automatic security updates & user linger (so user systemd services run without login)
echo "[6/8] Enabling unattended security updates & user systemd linger..."
dpkg-reconfigure -f noninteractive unattended-upgrades || true
loginctl enable-linger "$PRIMARY_USER"

# 7. HomeOS data directories
echo "[7/8] Creating /srv/homeos directories..."
install -d -o "$PRIMARY_USER" -g "$PRIMARY_USER" -m 0750 \
  /srv/homeos \
  /srv/homeos/db \
  /srv/homeos/media \
  /srv/homeos/backups \
  /srv/homeos/secrets

# 8. Optional: Headless NVIDIA driver (GTX 1650 CUDA for local Whisper/OCR) & Tailscale
if [[ "$WITH_NVIDIA" == "true" ]]; then
  echo "[8a] Installing headless NVIDIA driver for GTX 1650..."
  apt-get install -y ubuntu-drivers-common
  apt-get install -y nvidia-headless-550-server nvidia-utils-550-server || \
    ubuntu-drivers install --gpgpu
fi

if [[ "$WITH_TAILSCALE" == "true" ]]; then
  echo "[8b] Installing Tailscale..."
  if ! command -v tailscale &>/dev/null; then
    curl -fsSL https://tailscale.com/install.sh | sh
  fi
  echo "  -> Run 'sudo tailscale up --ssh' interactively to authenticate this Brain."
fi

echo ""
echo "=== Provisioning complete! ==="
echo "Hostname: $(hostname) (reachable as ${HOSTNAME_TARGET}.local on LAN)"
echo "Verify:   hostnamectl; ufw status; systemctl status avahi-daemon bluetooth --no-pager"
if [[ "$WITH_NVIDIA" == "true" ]]; then
  echo "Note:     Reboot once ('sudo reboot') so the NVIDIA kernel module loads, then check 'nvidia-smi'."
fi
