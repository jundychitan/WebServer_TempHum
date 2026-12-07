#!/usr/bin/env bash
# =============================================================================
# Temperature & Humidity Monitoring portal: install or update on one server.
#
# Supported: Debian 13, Ubuntu 22.04 / 24.04 (tested); Debian 12 (untested).
# Installs Mosquitto, PostgreSQL, the backend (systemd service on port 8000),
# a nightly database backup and (optionally) the ufw firewall.
#
#   curl -fsSL https://raw.githubusercontent.com/jundychitan/WebServer_TempHum/claude/nice-feynman-xugjv9/deploy/install.sh -o install.sh
#   sudo bash install.sh
#
# Safe to run again: it pulls the latest code, updates dependencies, migrates
# the database and restarts the service. Passwords are generated on the first
# run only and kept in /etc/temphum/secrets (root only).
#
# Options (environment variables):
#   BRANCH=...            git branch to deploy (default below)
#   APP_PORT=8000         portal port
#   ENABLE_FIREWALL=yes   set to "no" to leave the firewall alone. The choice is
#                         remembered in /etc/temphum/install.conf for later runs.
#   PG_MEMORY_MB=...      size PostgreSQL for this much RAM (default: the server's RAM)
# =============================================================================
set -euo pipefail

REPO_URL=${REPO_URL:-https://github.com/jundychitan/WebServer_TempHum.git}
BRANCH=${BRANCH:-claude/nice-feynman-xugjv9}
APP_PORT=${APP_PORT:-8000}
MQTT_PORT=1883
ENABLE_FIREWALL_ARG=${ENABLE_FIREWALL:-}   # final value is decided after reading install.conf

APP_USER=temphum
APP_DIR=/opt/temphum
SRC_DIR=$APP_DIR/app
VENV=$APP_DIR/venv
ETC_DIR=/etc/temphum
SECRETS=$ETC_DIR/secrets
ENV_FILE=$ETC_DIR/temphum.env

step=0
say()  { step=$((step + 1)); printf '\n\033[1;34m[%d] %s\033[0m\n' "$step" "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '\033[1;33m    WARNING: %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
trap 'die "install.sh failed at line $LINENO (see the messages above). Fix the cause and run it again; it is safe to re-run."' ERR

cd /   # commands run as other users (postgres) must not start in /root

# Everything up to the final summary is also written to this log. It contains
# no passwords, so it is safe to share when asking for help.
LOG=/var/log/temphum-install.log
if [[ $EUID -eq 0 ]]; then
  : > "$LOG"; chmod 600 "$LOG"
  exec 3>&1 4>&2
  exec > >(tee -a "$LOG") 2>&1
fi

gen_password() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "${1:-20}"; }

# -----------------------------------------------------------------------------
say "Checking the system"
[[ $EUID -eq 0 ]] || die "run as root: sudo bash install.sh"
[[ -r /etc/os-release ]] || die "cannot identify the operating system"
. /etc/os-release
case "${ID:-}" in
  ubuntu|debian) info "OS: $PRETTY_NAME" ;;
  *) die "unsupported OS '$PRETTY_NAME' (use Ubuntu 22.04/24.04 or Debian 12)" ;;
esac
command -v systemctl >/dev/null || die "systemd is required"
MEM_MB=$(awk '/^MemTotal:/ {print int($2 / 1024)}' /proc/meminfo)
info "RAM: ${MEM_MB} MB, CPUs: $(nproc), free disk on /: $(df -h / | awk 'NR==2 {print $4}')"

# -----------------------------------------------------------------------------
say "Swap (safety net for small servers)"
if (( MEM_MB < 2048 )) && [[ -z "$(swapon --noheadings 2>/dev/null)" ]]; then
  if [[ ! -f /swapfile ]]; then
    fallocate -l 1G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=1024 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
  fi
  if swapon /swapfile 2>/dev/null; then
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
    info "1 GB swap file enabled"
  else
    warn "could not enable swap (not allowed in this environment); continuing without it"
  fi
elif (( MEM_MB < 2048 )); then
  info "swap already present: $(swapon --noheadings --show=SIZE 2>/dev/null | paste -sd+ | sed 's/+/ + /g')"
else
  info "not needed (RAM >= 2 GB)"
fi

# -----------------------------------------------------------------------------
say "Installing packages (PostgreSQL, Mosquitto, Python)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends \
  postgresql mosquitto mosquitto-clients python3 python3-venv python3-pip \
  git curl ca-certificates openssl >/dev/null
python3 - <<'PY' || die "Python 3.10 or newer is required"
import sys
sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY
info "$(python3 --version), PostgreSQL $(pg_config --version 2>/dev/null | awk '{print $2}' || psql --version | awk '{print $3}'), $(mosquitto -h 2>/dev/null | head -1 || true)"

# -----------------------------------------------------------------------------
say "Service account and code"
id -u "$APP_USER" >/dev/null 2>&1 || useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"
install -d -m 755 "$APP_DIR"
if [[ -d $SRC_DIR/.git ]]; then
  git -C "$SRC_DIR" fetch -q --depth 1 origin "$BRANCH"
  git -C "$SRC_DIR" reset -q --hard FETCH_HEAD
  info "updated to $(git -C "$SRC_DIR" log -1 --format='%h %s')"
else
  git clone -q --depth 1 --branch "$BRANCH" "$REPO_URL" "$SRC_DIR"
  info "cloned $(git -C "$SRC_DIR" log -1 --format='%h %s')"
fi
# Code stays owned by root: the service can read it but not modify it
chmod +x "$SRC_DIR/deploy/backup.sh"

[[ -x $VENV/bin/python ]] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -r "$SRC_DIR/backend/requirements.txt"
info "Python dependencies installed in $VENV"

# -----------------------------------------------------------------------------
say "Passwords"
install -d -m 750 -o root -g "$APP_USER" "$ETC_DIR"
if [[ -f $SECRETS ]]; then
  . "$SECRETS"
  info "keeping the existing passwords from $SECRETS"
else
  DB_PASSWORD=$(gen_password 24)
  MQTT_SERVER_PASSWORD=$(gen_password 24)
  MQTT_DEVICE_PASSWORD=$(gen_password 16)
  PORTAL_PASSWORD=$(gen_password 16)
  umask 077
  cat > "$SECRETS" <<EOF
# Generated by install.sh on $(date -Is). Keep this file private.
DB_PASSWORD=$DB_PASSWORD
MQTT_SERVER_PASSWORD=$MQTT_SERVER_PASSWORD
MQTT_DEVICE_PASSWORD=$MQTT_DEVICE_PASSWORD
PORTAL_PASSWORD=$PORTAL_PASSWORD
EOF
  umask 022
  info "new passwords generated and saved in $SECRETS"
fi
chmod 600 "$SECRETS"

# -----------------------------------------------------------------------------
say "PostgreSQL"
systemctl enable -q --now postgresql
PG_CONF_DIR=$(ls -d /etc/postgresql/*/main 2>/dev/null | sort -V | tail -1)
[[ -n $PG_CONF_DIR ]] || die "PostgreSQL configuration directory not found"
PG_MB=${PG_MEMORY_MB:-$MEM_MB}
if (( PG_MB < 2048 )); then           # test server (1 GB)
  SB=128MB; ECS=384MB; WM=4MB; MWM=64MB; MAXC=30
else                                  # production (4-8 GB): ~25% / ~50% of RAM
  SB="$(( PG_MB / 4 > 2048 ? 2048 : PG_MB / 4 ))MB"; ECS="$(( PG_MB / 2 ))MB"
  WM=16MB; MWM=256MB; MAXC=50
fi
install -d "$PG_CONF_DIR/conf.d"
NEW_PG_CONF=$(cat <<EOF
# Written by temphum install.sh for ${PG_MB} MB RAM. Re-run install.sh after resizing the server.
shared_buffers = $SB
effective_cache_size = $ECS
work_mem = $WM
maintenance_work_mem = $MWM
max_connections = $MAXC
random_page_cost = 1.1
timezone = 'UTC'
EOF
)
if [[ "$(cat "$PG_CONF_DIR/conf.d/temphum.conf" 2>/dev/null)" != "$NEW_PG_CONF" ]]; then
  echo "$NEW_PG_CONF" > "$PG_CONF_DIR/conf.d/temphum.conf"
  grep -Eq "^\s*include_dir\s*=\s*'conf.d'" "$PG_CONF_DIR/postgresql.conf" \
    || echo "include_dir = 'conf.d'" >> "$PG_CONF_DIR/postgresql.conf"
  systemctl restart postgresql
  info "memory settings: shared_buffers=$SB effective_cache_size=$ECS"
fi
for _ in $(seq 1 30); do runuser -u postgres -- psql -Atqc 'SELECT 1' >/dev/null 2>&1 && break; sleep 1; done
PG_PORT=$(runuser -u postgres -- psql -Atqc 'SHOW port')
runuser -u postgres -- psql -q -v ON_ERROR_STOP=1 -v pw="$DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE temphum LOGIN PASSWORD %L', :'pw')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'temphum') \gexec
SELECT format('ALTER ROLE temphum LOGIN PASSWORD %L', :'pw') \gexec
SELECT 'CREATE DATABASE temphum OWNER temphum'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'temphum') \gexec
SQL
info "database 'temphum' ready on port $PG_PORT (local connections only)"

# -----------------------------------------------------------------------------
say "Mosquitto MQTT broker"
install -m 644 "$SRC_DIR/deploy/mosquitto/temphum.conf" /etc/mosquitto/conf.d/temphum.conf
install -m 600 -o mosquitto -g mosquitto "$SRC_DIR/deploy/mosquitto/acl" /etc/mosquitto/acl
rm -f /etc/mosquitto/passwd.new
touch /etc/mosquitto/passwd.new && chmod 600 /etc/mosquitto/passwd.new
mosquitto_passwd -b /etc/mosquitto/passwd.new temphum-server "$MQTT_SERVER_PASSWORD" 2>/dev/null
mosquitto_passwd -b /etc/mosquitto/passwd.new esp32rtu "$MQTT_DEVICE_PASSWORD" 2>/dev/null
chown mosquitto:mosquitto /etc/mosquitto/passwd.new
mv /etc/mosquitto/passwd.new /etc/mosquitto/passwd
systemctl enable -q mosquitto
systemctl restart mosquitto
sleep 1
systemctl is-active -q mosquitto || { journalctl -u mosquitto -n 20 --no-pager; die "Mosquitto did not start"; }
info "listening on port $MQTT_PORT, users: temphum-server (backend), esp32rtu (devices)"

# -----------------------------------------------------------------------------
say "Portal service"
umask 027
cat > "$ENV_FILE" <<EOF
# Generated by install.sh and rewritten on every run. Put your own settings in
# /etc/temphum/local.env (kept on updates, overrides this file), then: systemctl restart temphum
APP_PORT=$APP_PORT
DATABASE_URL=postgresql://temphum:$DB_PASSWORD@127.0.0.1:$PG_PORT/temphum
MQTT_HOST=127.0.0.1
MQTT_PORT=$MQTT_PORT
MQTT_USERNAME=temphum-server
MQTT_PASSWORD=$MQTT_SERVER_PASSWORD
MQTT_TOPICS=esp32rtu/#
TIMESYNC_TOPIC=server_data/timeSync
LOCAL_TZ=Asia/Manila
STORE_SIMULATED=true
PORTAL_USERNAME=admin
PORTAL_PASSWORD=$PORTAL_PASSWORD
EOF
umask 022
chown root:"$APP_USER" "$ENV_FILE"
chmod 640 "$ENV_FILE"

install -m 644 "$SRC_DIR"/deploy/systemd/temphum.service        /etc/systemd/system/
install -m 644 "$SRC_DIR"/deploy/systemd/temphum-backup.service /etc/systemd/system/
install -m 644 "$SRC_DIR"/deploy/systemd/temphum-backup.timer   /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q temphum temphum-backup.timer
systemctl restart temphum
systemctl start temphum-backup.timer

HEALTH=""
for _ in $(seq 1 45); do
  HEALTH=$(curl -fsS "http://127.0.0.1:$APP_PORT/api/health" 2>/dev/null) && break
  sleep 1
done
[[ -n $HEALTH ]] || { journalctl -u temphum -n 40 --no-pager; die "the portal did not start"; }
info "health: $HEALTH"
echo "$HEALTH" | grep -q '"mqtt_connected":true' || {
  sleep 5; HEALTH=$(curl -fsS "http://127.0.0.1:$APP_PORT/api/health")
  echo "$HEALTH" | grep -q '"mqtt_connected":true' || warn "backend is not connected to MQTT yet: journalctl -u temphum -n 50"
}

# -----------------------------------------------------------------------------
say "Clock"
if [[ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" == "yes" ]]; then
  info "server clock is NTP-synchronised (devices sync their clocks from it)"
else
  timedatectl set-ntp true 2>/dev/null || true
  warn "server clock is not NTP-synchronised yet; check with: timedatectl"
fi

# -----------------------------------------------------------------------------
say "Firewall"
# Command line wins, then the choice saved by an earlier run, then "yes"
INSTALL_CONF=$ETC_DIR/install.conf
SAVED_FIREWALL=$( { sed -n "s/^ENABLE_FIREWALL=//p" "$INSTALL_CONF" 2>/dev/null || true; } | tail -1)
ENABLE_FIREWALL=${ENABLE_FIREWALL_ARG:-${SAVED_FIREWALL:-yes}}
[[ $ENABLE_FIREWALL == yes || $ENABLE_FIREWALL == no ]] || die "ENABLE_FIREWALL must be yes or no"
printf '# Choices remembered by install.sh\nENABLE_FIREWALL=%s\n' "$ENABLE_FIREWALL" > "$INSTALL_CONF"
if [[ $ENABLE_FIREWALL == yes ]]; then
  apt-get install -y -q ufw >/dev/null
  # Never lock out SSH: always allow 22, plus any port sshd is configured on or
  # listening on. (sshd -T fails on Ubuntu 24.04 while ssh is socket-activated.)
  SSH_PORTS=$( { echo 22
                 sshd -T 2>/dev/null | awk '/^port / {print $2}' || true
                 ss -Htlnp 2>/dev/null | awk '/sshd|"systemd"/ {n = split($4, a, ":"); print a[n]}' || true
               } | grep -E '^[0-9]+$' | sort -un | tr '\n' ' ')
  for p in $SSH_PORTS; do ufw allow "$p/tcp" comment 'SSH' >/dev/null; done
  # Other services listening on the network would be blocked: name them
  KEEP="$SSH_PORTS $MQTT_PORT $APP_PORT"
  OTHER=$(ss -Htlnp 2>/dev/null | awk -v keep=" $KEEP " '
      { addr = $4; n = split(addr, a, ":"); port = a[n]
        if (addr ~ /^(127\.|\[::1\])/) next                 # loopback only: not affected
        if (index(keep, " " port " ")) next
        name = "?"; if (match($0, /\("[^"]+"/)) name = substr($0, RSTART + 2, RLENGTH - 3)
        print port "/" name }' | sort -u -t/ -k1,1n | tr '\n' ' ')
  ALLOWED_BEFORE=$(ufw status 2>/dev/null | awk '/ALLOW/ {print $1}' | tr '\n' ' ')
  ufw allow "$MQTT_PORT/tcp" comment 'MQTT devices' >/dev/null
  ufw allow "$APP_PORT/tcp" comment 'Temp/Hum portal' >/dev/null
  if ufw --force enable >/dev/null 2>&1; then
    info "ufw enabled: SSH (${SSH_PORTS% }), MQTT ($MQTT_PORT), portal ($APP_PORT); everything else blocked"
    [[ -n ${ALLOWED_BEFORE// /} ]] && info "rules that already existed were kept: $ALLOWED_BEFORE"
    for entry in $OTHER; do
      port=${entry%%/*}
      ufw status | awk '/ALLOW/ {print $1}' | grep -qE "^$port(/tcp)?$" && continue
      warn "port $port (${entry#*/}) accepts network connections but is now blocked by the firewall."
      info "  If other machines must reach it: sudo ufw allow $port/tcp"
    done
  else
    warn "could not enable ufw; the ports are not firewalled"
  fi
else
  info "skipped: ENABLE_FIREWALL=no (remembered in $INSTALL_CONF; the firewall is left as it is)"
fi

# -----------------------------------------------------------------------------
# Address of the interface that holds the default route (the public IP on a Linode)
IP=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}')
IP=${IP:-$(hostname -I | awk '{print $1}')}
echo "Install finished OK at $(date -Is) (http://$IP:$APP_PORT/)"
# The summary shows passwords: terminal only, not the shareable log
exec 1>&3 2>&4
sleep 0.3
cat <<EOF

=============================================================================
 Installation complete
=============================================================================
 Portal         http://$IP:$APP_PORT/
                user: admin   password: $PORTAL_PASSWORD

 Device settings (each ESP32: Device Configuration page -> MQTT)
                server:   $IP
                port:     $MQTT_PORT
                username: esp32rtu
                password: $MQTT_DEVICE_PASSWORD
                topic:    leave the default (esp32rtu/<MAC>)

 All passwords are saved in $SECRETS (root only):
                sudo cat $SECRETS

 Useful commands
   Status / logs:   systemctl status temphum     journalctl -u temphum -f
   Update:          sudo bash install.sh   (same command again)
   Backup now:      sudo $SRC_DIR/deploy/backup.sh
   Backups in:      /var/backups/temphum  (keep a copy OFF this server)

 The connection is plain HTTP / MQTT: passwords are not encrypted on the
 network. Add HTTPS before wider use.
=============================================================================
EOF
