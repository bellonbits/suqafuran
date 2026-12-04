#!/usr/bin/env bash
# ==============================================================================
# Suqafuran Ubuntu Server Security Hardening Script
# Fixes: UFW firewall, Fail2ban, SSH brute-force protection
# ==============================================================================

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m'

echo -e "\n${BOLD}${BLUE}======================================================${NC}"
echo -e "${BOLD}${BLUE}   Suqafuran Ubuntu Server Security Hardening         ${NC}"
echo -e "${BOLD}${BLUE}======================================================${NC}\n"

# Verify running as root
if [ "$EUID" -ne 0 ]; then
    echo -e "${RED}Please run this script as root (sudo ./ubuntu_server_harden.sh)${NC}"
    exit 1
fi

# Step 1: Install prerequisites (ufw, fail2ban)
echo -e "${BOLD}1. Installing / Updating fail2ban and ufw...${NC}"
apt-get update -qq
apt-get install -y -qq ufw fail2ban
echo -e "${GREEN}✓ Packages installed.${NC}\n"

# Step 2: Configure UFW (Firewall)
echo -e "${BOLD}2. Configuring UFW Firewall...${NC}"
# CRITICAL: Always allow SSH first to avoid getting locked out!
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp comment 'SSH'
ufw allow 80/tcp comment 'HTTP'
ufw allow 443/tcp comment 'HTTPS'

# Enable UFW non-interactively
echo "y" | ufw enable
ufw status verbose
echo -e "${GREEN}✓ UFW Firewall configured and active.${NC}\n"

# Step 3: Configure Fail2ban
echo -e "${BOLD}3. Configuring Fail2ban for SSH Protection...${NC}"
cat << 'EOF' > /etc/fail2ban/jail.local
[DEFAULT]
bantime  = 1h
findtime = 10m
maxretry = 5

[sshd]
enabled = true
port    = ssh
backend = systemd
EOF

systemctl enable fail2ban
systemctl restart fail2ban
echo -e "${GREEN}✓ Fail2ban is active (auto-bans after 5 failed login attempts).${NC}\n"

# Step 4: Secure SSH Configuration
echo -e "${BOLD}4. Hardening SSH Daemon...${NC}"
SSHD_CONFIG="/etc/ssh/sshd_config"

# Create a backup first
cp "$SSHD_CONFIG" "${SSHD_CONFIG}.bak.$(date +%F)"

# Set PermitRootLogin to prohibit-password (allows SSH keys, blocks password brute-force)
if grep -q "^PermitRootLogin" "$SSHD_CONFIG"; then
    sed -i 's/^PermitRootLogin.*/PermitRootLogin prohibit-password/' "$SSHD_CONFIG"
else
    echo "PermitRootLogin prohibit-password" >> "$SSHD_CONFIG"
fi

# Verify sshd config syntax before restarting
if sshd -t; then
    systemctl reload ssh || systemctl reload sshd
    echo -e "${GREEN}✓ SSH configuration hardened (Keys allowed, direct root password guessing disabled).${NC}"
else
    echo -e "${RED}SSHD configuration syntax error! Restoring backup...${NC}"
    cp "${SSHD_CONFIG}.bak.$(date +%F)" "$SSHD_CONFIG"
    systemctl reload ssh || systemctl reload sshd
fi

echo -e "\n${BOLD}${GREEN}======================================================${NC}"
echo -e "${BOLD}${GREEN}   Server Hardening Completed Successfully!           ${NC}"
echo -e "${BOLD}${GREEN}======================================================${NC}\n"
