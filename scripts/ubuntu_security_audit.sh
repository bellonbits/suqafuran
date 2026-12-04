#!/usr/bin/env bash
# ==============================================================================
# Suqafuran Ubuntu Server Security Audit Script
# Non-destructive: Performs read-only inspection of Ubuntu system security
# ==============================================================================

set -o pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m' # No Color

echo -e "\n${BOLD}${BLUE}======================================================${NC}"
echo -e "${BOLD}${BLUE}   Suqafuran Ubuntu Server Security Audit Report      ${NC}"
echo -e "${BOLD}${BLUE}======================================================${NC}\n"

WARNINGS=0
CRITICALS=0

# Helper to check pass/fail
report_pass() {
    echo -e " [${GREEN}PASS${NC}] $1"
}

report_warn() {
    echo -e " [${YELLOW}WARN${NC}] $1"
    ((WARNINGS++))
}

report_crit() {
    echo -e " [${RED}CRITICAL${NC}] $1"
    ((CRITICALS++))
}

# 1. Check UFW Firewall
echo -e "${BOLD}1. Firewall (UFW) Status:${NC}"
if command -v ufw >/dev/null 2>&1; then
    UFW_STATUS=$(sudo ufw status | head -n 1)
    if [[ "$UFW_STATUS" =~ "Status: active" ]]; then
        report_pass "UFW Firewall is ACTIVE"
        sudo ufw status verbose | grep -E "(22|80|443|5432|6379|9092)" || true
    else
        report_crit "UFW Firewall is INACTIVE! All listening ports may be exposed publicly."
    fi
else
    report_crit "UFW is not installed. Unfiltered incoming connections may be possible."
fi
echo ""

# 2. Check Exposed Database and Backend Ports
echo -e "${BOLD}2. Listening Ports & Public Exposure Check:${NC}"
OPEN_PORTS=$(ss -tulpn 2>/dev/null || netstat -tulpn 2>/dev/null)

# Check PostgreSQL (5432)
if echo "$OPEN_PORTS" | grep -q "0.0.0.0:5432"; then
    report_crit "PostgreSQL port 5432 is listening on 0.0.0.0 (EXPOSED TO PUBLIC INTERNET)!"
elif echo "$OPEN_PORTS" | grep -q ":5432"; then
    report_pass "PostgreSQL is bound safely to localhost or container network."
else
    echo -e " [INFO] PostgreSQL is not running locally on this host (may be in Docker/managed DB)."
fi

# Check Redis (6379)
if echo "$OPEN_PORTS" | grep -q "0.0.0.0:6379"; then
    report_crit "Redis port 6379 is listening on 0.0.0.0 without localhost restriction (HIGH RCE/DATA LEAK RISK)!"
elif echo "$OPEN_PORTS" | grep -q ":6379"; then
    report_pass "Redis is bound safely to localhost."
else
    echo -e " [INFO] Redis not detected locally on port 6379."
fi

# Check Kafka (9092)
if echo "$OPEN_PORTS" | grep -q "0.0.0.0:9092"; then
    report_crit "Kafka port 9092 is publicly listening on 0.0.0.0!"
elif echo "$OPEN_PORTS" | grep -q ":9092"; then
    report_pass "Kafka is bound safely."
fi
echo ""

# 3. SSH Configuration Hardening
echo -e "${BOLD}3. SSH Daemon Security (/etc/ssh/sshd_config):${NC}"
SSHD_CONFIG="/etc/ssh/sshd_config"
if [ -f "$SSHD_CONFIG" ]; then
    # Check Root Login
    ROOT_LOGIN=$(grep -E "^PermitRootLogin" "$SSHD_CONFIG" | awk '{print $2}')
    if [[ "$ROOT_LOGIN" == "no" ]]; then
        report_pass "PermitRootLogin is disabled ('no')"
    elif [[ "$ROOT_LOGIN" == "prohibit-password" || "$ROOT_LOGIN" == "without-password" ]]; then
        report_pass "PermitRootLogin allows keys only ('$ROOT_LOGIN')"
    else
        report_warn "PermitRootLogin is set to '$ROOT_LOGIN' (Recommend: PermitRootLogin no)"
    fi

    # Check Password Authentication
    PASS_AUTH=$(grep -E "^PasswordAuthentication" "$SSHD_CONFIG" | awk '{print $2}')
    if [[ "$PASS_AUTH" == "no" ]]; then
        report_pass "PasswordAuthentication is disabled (Key-only auth enforced)"
    else
        report_warn "PasswordAuthentication is enabled or unset (Brute-force risk! Recommend: PasswordAuthentication no)"
    fi
else
    echo -e " [INFO] SSH config file not found at $SSHD_CONFIG."
fi
echo ""

# 4. Fail2ban Brute-Force Protection
echo -e "${BOLD}4. Intrusion Prevention (Fail2ban):${NC}"
if systemctl is-active --quiet fail2ban 2>/dev/null; then
    report_pass "fail2ban service is ACTIVE"
    sudo fail2ban-client status 2>/dev/null || true
else
    report_warn "fail2ban is NOT active. Automated SSH/login brute-force attempts will not be blocked."
fi
echo ""

# 5. NGINX Hardening & Configuration
echo -e "${BOLD}5. NGINX Server Security:${NC}"
if command -v nginx >/dev/null 2>&1; then
    NGINX_TEST=$(sudo nginx -t 2>&1)
    if echo "$NGINX_TEST" | grep -q "successful"; then
        report_pass "NGINX configuration syntax is valid"
    else
        report_crit "NGINX configuration test failed: $NGINX_TEST"
    fi

    # Check server_tokens
    if grep -rn "server_tokens off;" /etc/nginx/ >/dev/null 2>&1; then
        report_pass "NGINX server_tokens is OFF (version hidden)"
    else
        report_warn "NGINX server_tokens off not found in /etc/nginx/ (server reveals version)"
    fi
else
    echo -e " [INFO] NGINX binary not installed directly on host (may be running in Docker)."
fi
echo ""

# 6. Automatic Security Updates
echo -e "${BOLD}6. OS Security Updates:${NC}"
if dpkg -s unattended-upgrades >/dev/null 2>&1; then
    report_pass "unattended-upgrades package is installed"
else
    report_warn "unattended-upgrades is not installed (Kernel and OS security patches require manual installation)"
fi
echo ""

# 7. Summary
echo -e "${BOLD}${BLUE}======================================================${NC}"
echo -e "${BOLD}Audit Summary:${NC}"
if [ $CRITICALS -eq 0 ] && [ $WARNINGS -eq 0 ]; then
    echo -e " ${GREEN}${BOLD}Server posture is STRONG. All automated checks passed.${NC}"
elif [ $CRITICALS -eq 0 ]; then
    echo -e " ${YELLOW}${BOLD}Server posture is MODERATE. $WARNINGS warnings found.${NC}"
else
    echo -e " ${RED}${BOLD}Server posture is INSECURE. $CRITICALS critical issues and $WARNINGS warnings found!${NC}"
fi
echo -e "${BOLD}${BLUE}======================================================${NC}\n"
