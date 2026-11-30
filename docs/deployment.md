# Deployment instructions

OmniOS runs as three containers (`db` PostgreSQL 16, `backend` Django REST + Gunicorn, `web` Nginx serving the React build with HTTPS). Three ways to run it are described below. Variable names are in `.env.example`; never commit the real `.env`.

| Option | Use it for |
|---|---|
| A. Docker Compose on an Ubuntu VPS | A permanent deployment |
| B. Manual install (no Docker) | Servers where Docker is not allowed |
| C. Docker Compose in WSL2 + Cloudflare quick tunnel | The temporary public demo used for this submission |

---

## A. Docker Compose on an Ubuntu VPS

Requirements: Ubuntu 22.04 or 24.04, at least 2 GB RAM, 10 GB disk, ports 80 and 443 open.

```bash
# 1. Install Docker
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git
sudo systemctl enable --now docker
sudo usermod -aG docker $USER      # log out and in again afterwards

# 2. Get the code
git clone https://github.com/munamuqtar/OmniOS-Enterprise-Platform.git omnios
cd omnios

# 3. Configure
cp .env.example .env
```

Edit `.env` and set at least:

| Variable | Value |
|---|---|
| `SECRET_KEY` | a long random string (`python3 -c "import secrets; print(secrets.token_urlsafe(50))"`) |
| `DB_PASSWORD` | a strong password |
| `ALLOWED_HOSTS` | your domain or server IP, comma separated (keep `localhost,127.0.0.1`) |
| `CSRF_TRUSTED_ORIGINS` | `https://your-domain` (comma separated) |

```bash
# 4. Build and start (migrations, static files and roles are applied by the backend entrypoint)
docker compose up --build -d
docker compose ps                  # db, backend and web must be "healthy" / "Up"

# 5. Demo data and demo logins (demo servers only; it refuses to run when DEBUG is False without --force)
docker compose exec backend python manage.py seed_demo --force
```

Open `https://<server-ip-or-domain>/`. The default certificate in `deploy/certs` is self-signed, so the browser shows "Your connection is not private": choose **Advanced, Proceed**.

Demo logins (password for all: `OmniOS#Demo2026`): `admin`, `hr`, `sales_manager`, `pm`, `finance`, `employee` (see `docs/sample-data.md` for the full list). **Change or remove these accounts on any real deployment.**

### Real HTTPS certificate (needs a domain pointing at the server)

```bash
sudo apt install -y certbot
docker compose stop web
sudo certbot certonly --standalone -d your-domain
# copy the issued fullchain and private key over the files in deploy/certs (same file names), then:
docker compose up -d web
```
Renew with `sudo certbot renew` (stop `web` first, or use a certbot hook).

### Updating

```bash
git pull
docker compose up --build -d       # migrations run automatically
```

### Backup and restore of the database

```bash
# the database user and name are in .env.example / .env
docker compose exec -T db pg_dump -U <db user> <db name> > backup.sql
docker compose exec -T db psql -U <db user> <db name> < backup.sql
```

### Start fresh (deletes all data)

```bash
docker compose down -v
docker compose up --build -d
docker compose exec backend python manage.py seed_demo --force
```

### Health check

`GET /api/v1/health/` returns 200. Because HTTP is redirected to HTTPS, an internal check must send `X-Forwarded-Proto: https`:

```bash
docker compose exec backend python -c "import urllib.request as u; r=u.Request('http://localhost:8000/api/v1/health/',headers={'X-Forwarded-Proto':'https'}); print(u.urlopen(r).status)"
```

---

## B. Manual install (no Docker)

Requirements: Python 3.12, Node 22, PostgreSQL 16, Nginx.

```bash
# Database
sudo -u postgres psql -c "CREATE USER omnios WITH PASSWORD 'change-me';"
sudo -u postgres psql -c "CREATE DATABASE omnios OWNER omnios;"

# Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt gunicorn
cp ../.env.example ../.env          # edit it: database host/user/password, SECRET_KEY, ALLOWED_HOSTS
python manage.py migrate
python manage.py createcachetable
python manage.py collectstatic --noinput
python manage.py seed_roles
python manage.py seed_demo --force  # optional, demo data
# Start Gunicorn with the same command that backend/docker-entrypoint.sh uses, behind Nginx

# Frontend
cd ../frontend
npm ci
npm run build                       # output in frontend/dist, served by Nginx
```

Use `deploy/` (the Nginx configuration used by the `web` container) as the starting point for your Nginx site: serve `frontend/dist`, proxy `/api/` and `/admin/` to Gunicorn, serve static files, and expose only `/media/logos/` publicly.

---

## C. Docker Compose in WSL2 plus a Cloudflare quick tunnel (the demo used for this submission)

This runs on the developer's own computer and is shared through a free Cloudflare quick tunnel. It is **temporary**: the link works only while the computer is on, awake and the tunnel is running, and it changes every time the tunnel is restarted.

```bash
cd ~/projects/omnios
docker compose ps                   # db, backend, web healthy; otherwise: docker compose up -d
pkill cloudflared
nohup cloudflared tunnel --no-tls-verify --url https://localhost:443 > ~/tunnel.log 2>&1 &
sleep 10
grep -a -o "https://[a-z-]*\.trycloudflare\.com" ~/tunnel.log | head -1
```

Notes:
- `.env` must contain `ALLOWED_HOSTS=localhost,127.0.0.1,.trycloudflare.com` and `CSRF_TRUSTED_ORIGINS=https://localhost,https://*.trycloudflare.com`.
- Nginx reads the visitor address from `CF-Connecting-IP` (trusted only from local connections), so the login limit (5 attempts per minute) applies per visitor.
- Keep Windows from sleeping (Settings, Power: Sleep = Never) and keep WSL alive (`vmIdleTimeout=-1` in `.wslconfig`).
- For the demonstration video use `https://localhost` to avoid sharing the visitor limit.

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `permission denied ... docker.sock` | The user is not in the `docker` group in this shell: run `newgrp docker`, or log out and in. |
| Backend `unhealthy`, `gunicorn: not found` | Gunicorn missing from the image: the Dockerfile installs it with `pip install gunicorn`; rebuild with `docker compose up --build -d`. |
| Backend `unhealthy`, health check returns 301 | `SECURE_SSL_REDIRECT` is on; the health check must send `X-Forwarded-Proto: https` (already set in `docker-compose.yml`). |
| `Unknown command seed_demo` / `dbdocs` | `apps.core` missing from `INSTALLED_APPS`; update to the latest code. |
| `Refusing to create demo accounts while DEBUG is False` | Use `seed_demo --force` on a demo server only. |
| "No active account found" at login | Wrong password or the user does not exist; run `seed_demo --force` on a fresh database. |
| "Too many attempts" (429) | Login limit of 5 per minute; wait a minute. |
| Browser "Your connection is not private" | Expected with the self-signed certificate: Advanced, Proceed. Use a real certificate with a domain. |
| `Error 1033` or `DNS_PROBE_FINISHED_NXDOMAIN` on a trycloudflare link | The quick tunnel stopped or the computer slept; restart the tunnel and use the new link. |
| `grep: binary file matches` on `tunnel.log` | Use `grep -a`. |
| `docker: command not found` | `sudo apt install docker.io docker-compose-v2`, then `sudo service docker start`. |
