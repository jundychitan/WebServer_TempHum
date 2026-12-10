# Deployment

One script, `deploy/install.sh`, installs everything on a single server:

- **Mosquitto**: MQTT broker on port 1883, with a password and access rules.
- **PostgreSQL**: database, local connections only, memory sized to the server.
- **The portal**: a systemd service on port 8000, with a login.
- **Nightly database backup**: 02:30, keeps 7 dumps.
- **Firewall (ufw)**: only SSH, 1883 and 8000 are open.

Supported systems: **Debian 13** (the test Linode) and **Ubuntu 24.04 / 22.04** (all tested). Debian 12 should work but is untested.

## Servers

| | Test | Production |
|---|---|---|
| Linode | 1 GB RAM, `http://172.104.42.220:8000/` | 4–8 GB RAM |
| PostgreSQL memory | 128 MB cache, plus a 1 GB swap file as a safety net | 25% of RAM (max 2 GB) cache |
| Expected memory use | about 200 MB in total (measured: PostgreSQL 107 MB, portal 54 MB, Mosquitto 9 MB) | same, plus cache |

The script detects the RAM and picks the settings. After resizing a Linode, run it again.

## Install (first time)

1. Log in to the server as root, or as a user with sudo:
   ```bash
   ssh root@172.104.42.220
   ```
2. Download and run the installer. It takes about 2–5 minutes.
   ```bash
   curl -fsSL https://raw.githubusercontent.com/jundychitan/WebServer_TempHum/claude/nice-feynman-xugjv9/deploy/install.sh -o install.sh
   ```
   ```bash
   sudo bash install.sh
   ```
3. The final box shows:
   - the **portal password** of the first System Admin (user `admin`)
   - the **device MQTT password** (user `esp32rtu`)

   Both are also saved on the server, readable only by root:
   ```bash
   sudo cat /etc/temphum/secrets
   ```
4. To share the result, paste the log file rather than the screen. **The log contains no passwords**:
   ```bash
   sudo cat /var/log/temphum-install.log
   ```

If a step fails, the script stops and prints the line number. Fix the cause and run the same command
again: it is safe to re-run.

**Linode Cloud Firewall:** if you use one in the Linode dashboard, it must also allow TCP 22, 1883
and 8000.

## Configure the transmitters

On each ESP32, open the device's **Device Configuration** page and set the MQTT section:

| Field | Value |
|---|---|
| Server | `172.104.42.220` |
| Port | `1883` |
| Username | `esp32rtu` |
| Password | the device password from the install summary |
| Base topic | leave the default `esp32rtu/<MAC>` |

Within a few seconds:
- The sensor appears on `http://172.104.42.220:8000/`.
- The device's Monitor page shows the clock as synced. The server broadcasts the time every 30 s.

## Update

Run the same command again. It:
- pulls the latest code,
- updates dependencies,
- applies database migrations,
- restarts the portal,
- keeps all passwords and data.

```bash
sudo bash install.sh
```

## Users and roles

Sign in as `admin` with the portal password from the install summary, then open **User
management** to add people. Each person gets their own user name and a role:

- **System Admin**: everything, including users.
- **Facilities Manager**: data, reports and sensor settings.
- **Engineer**: data and reports only (read-only).

Everyone can change their own password under **My account** (click your name, bottom left;
on a phone, the round initial at the top right). Admins can reset anyone's password and
deactivate or delete users; that signs them out at once.

Locked out (forgotten admin password), from the server's shell:

```bash
sudo temphum-users reset-password admin
```

Other commands: `sudo temphum-users list`, `sudo temphum-users create-admin <name>`. Passwords are
typed at a prompt and never appear in the shell history.

Updating from a version before user management keeps working: the first start creates the System
Admin `admin` with the existing portal password. The browser's old login pop-up is replaced by the
portal's sign-in page.

## Day-to-day commands

| Task | Command |
|---|---|
| Service status | `systemctl status temphum` |
| Live log | `journalctl -u temphum -f` |
| Health (no login needed) | `curl http://127.0.0.1:8000/api/health` |
| Portal users (recovery) | `sudo temphum-users list` / `reset-password <name>` |
| Restart | `sudo systemctl restart temphum` |
| Change a setting | add it to `/etc/temphum/local.env` (e.g. `EXPORT_MAX_ROWS=500000`), then restart. `temphum.env` is rewritten by every install/update; `local.env` is kept and wins |
| Backup now | `sudo /opt/temphum/app/deploy/backup.sh` |
| List backups | `sudo ls -lh /var/backups/temphum` |
| Restore a backup | `sudo -u postgres pg_restore --clean --if-exists -d temphum /var/backups/temphum/<file>.dump` |

## Backups (data is kept forever)

- The timer writes a dump to `/var/backups/temphum` every night and keeps the newest 7.
- **A backup that lives only on the server is lost together with the server.** Copy the dumps
  elsewhere regularly. Two options:
  - Linode Backups, a paid add-on that snapshots the whole disk.
  - From your PC:
    ```bash
    scp root@172.104.42.220:/var/backups/temphum/*.dump .
    ```

## HTTPS (free certificate)

The portal can be served at `https://<host name>/` with a free Let's Encrypt certificate that
renews itself. Let's Encrypt only issues certificates for host names, not bare IP addresses:

| Host name | Cost | Example |
|---|---|---|
| sslip.io (built from the IP, nothing to register) | free | `172-104-42-220.sslip.io` |
| DuckDNS (free sign-up at duckdns.org, point it at the server IP) | free | `dec-monitor.duckdns.org` |
| your own domain (an A record pointing at the server IP) | ~$10/year | `monitor.example.com` |

**Before you start:**
- Ports **80 and 443** must be free or used by Apache: `sudo ss -ltnp '( sport = :80 or sport = :443 )'`.
- They must be open to the internet. Check ufw, and the Linode Cloud Firewall if you use one.

**Turn it on:**

```bash
sudo DOMAIN=172-104-42-220.sslip.io bash install.sh
```

Add `LE_EMAIL=you@example.com` to get Let's Encrypt's expiry warnings by e-mail (optional).

**What the installer does:**
- Installs Apache (or uses the one already running) and certbot.
- Adds its own site, `/etc/apache2/sites-available/temphum.conf`, which only answers for this host
  name. Other Apache sites on the server are not changed.
- Checks the Apache configuration before every graceful reload. If the check fails, it disables the
  portal site again.
- Gets the certificate. It is then renewed automatically by `certbot.timer`.
- Redirects `http://<host>/` to HTTPS.
- Makes the app listen on `127.0.0.1:8000` only. Port 8000 is closed to the network, so the
  password always travels encrypted.
- If the firewall is managed, opens 80/443 instead of 8000.

**Later runs:** `DOMAIN` is remembered, so plain `sudo bash install.sh` updates keep HTTPS.

**Changes:**
- Change the host name: run again with the new `DOMAIN=...`.
- Turn HTTPS off: `sudo DOMAIN=none bash install.sh`.

**The devices are not affected.** They keep using MQTT on port 1883, which is still unencrypted.

**Check the certificate:**

```bash
sudo certbot certificates
```

## Security notes

- **Logins:** portal users each have their own password and role (stored as scrypt hashes, with
  repeated wrong passwords slowed down); MQTT and SSH are password or key protected, and PostgreSQL
  is not reachable from outside.
- **Sensor web pages:** the portal links to `http://<sensor IP>/`. Those pages are on the sensors'
  own network and protected by the device's own password; they work from a computer that can reach
  that network.
- **Device permissions:** devices may only publish their own readings and read the time broadcast.
  They cannot send a fake time to the other devices.
- **Encryption:** without HTTPS, portal and MQTT passwords cross the network unencrypted. Turn on
  HTTPS (section above; free). MQTT from the devices stays unencrypted either way.

## Files on the server

| Path | Content |
|---|---|
| `/opt/temphum/app` | code (git checkout, owned by root, read-only for the service) |
| `/opt/temphum/venv` | Python environment |
| `/etc/temphum/temphum.env` | portal settings, rewritten by `install.sh` (`root:temphum 640`) |
| `/etc/temphum/local.env` | optional, your own overrides; never touched by `install.sh` |
| `/etc/temphum/secrets` | generated passwords (`root 600`); the portal password is the first admin's initial one |
| `/usr/local/bin/temphum-users` | user recovery commands |
| `/etc/temphum/install.conf` | remembered installer choices (`ENABLE_FIREWALL`, `DOMAIN`, `LE_EMAIL`) |
| `/etc/apache2/sites-available/temphum.conf` | HTTPS site (with `DOMAIN` only) |
| `/etc/letsencrypt/live/<host>/` | certificate (with `DOMAIN` only) |
| `/etc/mosquitto/conf.d/temphum.conf`, `acl`, `passwd` | broker configuration |
| `/etc/postgresql/*/main/conf.d/temphum.conf` | PostgreSQL memory settings |
| `/var/backups/temphum` | nightly dumps |
| `/var/log/temphum-install.log` | last install log (no passwords) |

## If the server also runs other software

The firewall step blocks every incoming port except SSH, 1883 and 8000 (80 and 443 instead of 8000 with HTTPS). The installer lists any
other service that listens on the network, and the command to keep it reachable, for example:

```
WARNING: port 3306 (mariadbd) accepts network connections but is now blocked by the firewall.
  If other machines must reach it: sudo ufw allow 3306/tcp
```

Firewall rules that existed before the install are kept.

**To keep the firewall off** (for example on a server shared with other applications):

```bash
sudo ufw disable
```

```bash
sudo ENABLE_FIREWALL=no bash install.sh
```

The second command records the choice in `/etc/temphum/install.conf`, so later updates with a plain
`sudo bash install.sh` leave the firewall alone. To turn it back on later, run
`sudo ENABLE_FIREWALL=yes bash install.sh`.
