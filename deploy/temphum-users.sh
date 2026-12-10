#!/bin/bash
# Manage portal users from the server's shell, e.g. when nobody can sign in.
# Installed as /usr/local/bin/temphum-users by install.sh.
#   sudo temphum-users list
#   sudo temphum-users reset-password admin     (also reactivates the account)
#   sudo temphum-users create-admin alice
# Passwords are typed at a prompt, never given on the command line.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run it with sudo: sudo temphum-users ${*:-list}"; exit 1; }
set -a
# shellcheck source=/dev/null
. /etc/temphum/temphum.env
# shellcheck source=/dev/null
[[ -f /etc/temphum/local.env ]] && . /etc/temphum/local.env
set +a
cd /opt/temphum/app/backend
exec runuser -u temphum -- /opt/temphum/venv/bin/python -m app.users_cli "${@:-list}"
