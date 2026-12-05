# Deployment manual

**Read first.** Self-hosting is for experts and is unsupported ([ADR 0005](../adr/0005-hosted-first-debian-only.md)). The easy path is the hosted site. There is no installer, no container image and no support for other systems.

**Status.** The application has sign-in (email and password, Google, Apple, HAKA), email verification, organizations, spaces, calls, submissions (text, PDF, web pages, code and video), rubrics, rounds, reviews, invitations, AI reviews and credit sold through Paddle; [What peerview.it does today](../features.md) has the full list. Outgoing mail, the database, the cache and the folder for videos are configurable. Paying above the free limits and LTI are not built yet.

**Tested (2026-11-15):** the test suite on Python 3.13 with SQLite and PostgreSQL 16; the configuration file, the migration command and the start command against PostgreSQL 16. **Not tested:** the systemd unit, the nginx configuration and a real Debian 13 host (treat them as an outline to adapt), live Google, Apple, HAKA or SMTP, Valkey itself.

## 1. Requirements

| Item | Requirement |
|---|---|
| Operating system | Debian stable (13). Nothing else. |
| Python | Debian's `python3` (project needs 3.12 or newer) |
| Tools | `git`, `curl`, `uv` |
| Database | PostgreSQL. SQLite is for development only. |
| Cache | Valkey (recommended, optional): keeps the signed-in user close at hand. Required if you run more than one worker. |
| Front | nginx with TLS, or a tunnel that ends TLS and forwards to `127.0.0.1:8000` |
| Email | An SMTP relay. The application does not start on an https address without one. |
| Outbound web | DNS and outgoing HTTP and HTTPS (ports 80 and 443) to the internet: peerview.it checks web pages before they go to reviewers (ADR 0022). It ignores proxy settings in the environment and refuses private addresses itself. |
| Hardware | Provisional: 4 CPU cores, 8 GB RAM, SSD storage. No load tests exist yet; figures will be set in M7. |
| Skills | Linux administration, systemd, nginx and TLS, PostgreSQL backup and restore, DNS, security patching |

## 2. Runtime view

```mermaid
flowchart LR
    U(["Browser"])
    M(["Moodle, LTI 1.3 (M9)"])
    subgraph srv ["Debian stable server"]
        N["nginx or tunnel: TLS"]
        A["peerview: uvicorn under systemd, 127.0.0.1:8000"]
        P[("PostgreSQL: data and uploaded files")]
        V[("Valkey: cached users, 60 s")]
    end
    SMTP(["SMTP relay"])
    IDP(["Google, Apple, HAKA"])
    U -- HTTPS --> N
    M -. LTI launch .-> N
    N -- HTTP --> A
    A --> P
    A -. optional .-> V
    A --> SMTP
    A --> IDP
```

Valkey is a copy, never the source of truth. If it is down the site is slower, not broken.

## 3. Install

```bash
sudo apt-get update
sudo apt-get install -y python3 git curl ca-certificates postgresql valkey
sudo adduser --system --group --home /opt/peerview peerview
sudo -u peerview -H sh -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
sudo -u peerview -H git clone https://github.com/jaateixeira/peerview.it /opt/peerview/app
cd /opt/peerview/app
sudo -u peerview -H env UV_PYTHON_PREFERENCE=only-system \
  /opt/peerview/.local/bin/uv sync --frozen --no-dev --extra postgres --extra valkey
```

`--frozen` installs exactly what `uv.lock` pins; `--no-dev` leaves out test tools. Add `--extra saml` for HAKA (needs `xmlsec1` from apt). If `apt` has no `valkey` package on your release, use another Redis-compatible server, or leave the cache out and run one worker. Bind it to `127.0.0.1` and set a password if anything else can reach it.

## 4. Database

```bash
sudo -u postgres createuser --pwprompt peerview
sudo -u postgres createdb --owner peerview peerview
```

## 5. Configure

Settings come from a TOML file and from `PEERVIEW_*` environment variables; a variable overrides the file. The file is read from `PEERVIEW_CONFIG`, else `./peerview.toml`, else `/etc/peerview/peerview.toml`.

```bash
sudo install -d -o peerview -g peerview -m 700 /etc/peerview
sudo install -o peerview -g peerview -m 600 peerview.example.toml /etc/peerview/peerview.toml
openssl rand -hex 32 | sudo install -o peerview -g peerview -m 600 /dev/stdin /etc/peerview/secret.key
sudoedit /etc/peerview/peerview.toml
```

Set at least these:

```toml
[server]
base_url = "https://review.example.org"   # exactly the address people type; no trailing slash
secret_key_file = "secret.key"
# aliases = ["https://www.review.example.org"]   # other names of this site (ADR 0021)

[database]
url = "postgresql+psycopg://peerview:PASSWORD@localhost/peerview"

[storage]
files_dir = "/var/lib/peerview/files"   # videos are kept here, not in the database (ADR 0037)
# remove_reviewed_after_days = 30       # a video goes 30 days after its review is over (ADR 0038)
# remove_unreviewed_after_days = 60     # one never sent to review goes 60 days after it was handed in
# notice_days = 3                       # its authors are emailed this many days before
# keep_cents_per_10mb = 10              # an organizer keeps a video 30 more days for this, from credit (ADR 0039)

[mail]
smtp_host = "smtp.example.org"
smtp_port = 587
smtp_user = "…"
smtp_password = "…"
smtp_security = "starttls"                 # or "ssl" for port 465
from = "peerview.it <no-reply@review.example.org>"

[cache]
url = "valkey://127.0.0.1:6379/0"
```

| Other section | What it sets |
|---|---|
| `[logging]` | `level`: `TRACE`, `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `[policy]` | `require_verified_email_for`: which actions need a verified email. Default: none, so invited reviewers can review without an account and join afterwards (ADR 0020). Listing `review` or `join` turns that off |
| `[login.google]`, `[login.apple]`, `[login.haka]` | providers, each on when configured ([`docs/auth/login-setup.md`](../auth/login-setup.md)) |
| `[ai]` | AI reviews (ADR 0025): `enabled` (default `true`), `ollama_url` of your own model server for the free models, `local_place` and `local_country` (shown with a flag), `local_context` (tokens, default 8192), `local_models` (offer only these). For reviews paid with credit (ADR 0026): `keys_file`, `margin_percent` (30), `usd_to_eur` ("1.00"), `fees_and_tax_percent` (40). See sections 8a and 8b |
| `[seller]` | Who runs and sells the site, shown on `/terms`, `/privacy`, `/contact` (ADR 0026): `legal_name`, `trading_name`, `business_id`, `address`, `email`, `phone`, `privacy_email`, `processors` |
| `[paddle]` | Selling credit (ADR 0026): `environment` (`sandbox` or `production`), `client_token`, `webhook_secret` or `webhook_secret_file`, `packs` (Paddle price id = whole euros). See section 8b |

The file holds secrets: keep it readable by the `peerview` account only (the server warns if group or others can read it). Typos in keys, sections or action names stop the server at start and name the setting. Forms are checked against `base_url`, so the site lives at that one address. List every other name that reaches the server under `aliases`: visitors who arrive there are sent to the same page at `base_url`. Each name needs DNS, a certificate and a place in the proxy (`server_name`) or tunnel.

## 6. Run

`/etc/systemd/system/peerview.service`:

```ini
[Unit]
Description=peerview.it
After=network.target postgresql.service valkey.service

[Service]
User=peerview
Group=peerview
WorkingDirectory=/opt/peerview/app
ExecStartPre=/opt/peerview/app/.venv/bin/python -c "import os; from peerview.adapters.settings import load_settings; from peerview.adapters.persistence.migrate import upgrade; upgrade(load_settings(os.environ).database_url)"
ExecStart=/opt/peerview/app/.venv/bin/uvicorn peerview.bootstrap:create_app --factory --host 127.0.0.1 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full

[Install]
WantedBy=multi-user.target
```

`ExecStartPre` brings the database to the latest schema before each start; PostgreSQL is never migrated by the application itself. Two workers need the `[cache]` url; without Valkey, remove `--workers 2`, or each worker keeps its own cache and the server warns at start.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now peerview
curl -s http://127.0.0.1:8000/healthz    # prints: ok
journalctl -u peerview -n 50            # if it does not
```

**Logs and console.** On start the service prints a summary (address, database kind, cache, mail, login methods, artifact types, policy; never a secret). Logs go to stderr, so `journalctl -u peerview -f` shows them. For debugging set `[logging] level = "DEBUG"`, or `TRACE` to see every cache hit and miss, and restart.

**A form is refused** ("Form refused" page, HTTP 403). The page says why, and the log has a line `Form refused on <path>: <reason>` (`journalctl -u peerview | grep "Form refused"`). The usual causes:

| The page says | Cause | Fix |
|---|---|---|
| opened at another address | The browser used a name or scheme other than `base_url`: `www.`, `http://`, a LAN or Tailscale address, or an alias missing from `[server] aliases` | Open the site at `base_url`; list every other public name in `aliases` so it redirects there |
| did not send the form cookie | Cookies blocked, or an https `base_url` reached over plain http | Allow cookies; reach the site over https |
| out of date | The page was opened before the browser's form cookie was renewed | Reload the page |

A development copy started with a production `base_url` (say, `make run` with `peerview.toml` from the server) refuses every form at `http://localhost:8000`: set `PEERVIEW_BASE_URL=http://localhost:8000` for development.

## 7. Front: TLS and reverse proxy

**nginx.** `/etc/nginx/sites-available/peerview` (link it into `sites-enabled`):

```nginx
server {
    listen 80;
    server_name review.example.org;
    client_max_body_size 100m;    # a video of up to 95 MB plus form fields (ADR 0037)

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo apt-get install -y nginx certbot python3-certbot-nginx
sudo certbot --nginx -d review.example.org
```

The application also refuses bodies announcing more than 100 MB from someone signed in and more than 12 MB from a visitor, but only the proxy can stop a request that does not announce its size, so keep `client_max_body_size`. Behind Cloudflare, the free and Pro plans refuse a request over 100 MB themselves, which is why one video is at most 95 MB.

**Videos (ADR 0037).** Videos are kept as files in `[storage] files_dir`, never in the database. Without the setting the folder is `peerview-files` in the service's working directory, which suits development only: name a folder outside the application's code.

```bash
sudo install -d -o peerview -g peerview -m 750 /var/lib/peerview/files
```

The service must be able to write there: with `ProtectSystem=full` in the unit, `/var/lib` stays writable. On start the summary shows a line `Files` with the folder; if it says `none: videos are refused`, the log says why, the site runs, and anyone handing in a video is told the site cannot keep it. Each person may keep 500 MB of video, so plan the disk for that. A video being uploaded waits in the service's temporary folder (`/tmp`, private to the unit) until it is checked: keep 100 MB free there for each upload at the same time. Nothing is converted and `ffmpeg` is not needed.

**Removing videos (ADR 0038).** A site removes no video until `[storage]` sets `remove_reviewed_after_days` or `remove_unreviewed_after_days` (0 or absent: never). Then a command, run once a day, emails each author at least `notice_days` days (3 unless set) before the video file of their work is removed, and removes it on the promised day. The work, its reviews and its comments stay; the page says when the video was removed.

- A review is over when every round that reviews the work has passed its due time and, where reviews were handed in, the authors can read them. A round with no due time, or one whose organizer holds its reviews back, keeps its videos.
- Nothing is removed without an email first: if mail fails, or no author has a confirmed address, the video stays and the command says so.
- The command removes only what a work names. It needs the same Python environment as the site (after an update, `uv sync` first): with the video plugin missing it finds nothing and removes nothing.

Try it, then schedule it as the service's user, with the site's configuration:

```bash
sudo -u peerview -H /opt/peerview/app/.venv/bin/python -m peerview.remove_files --dry-run
```

```cron
# /etc/cron.d/peerview-remove-files: every day at 03:17
17 3 * * * peerview cd /opt/peerview/app && .venv/bin/python -m peerview.remove_files 2>&1 | logger -t peerview-remove-files
```

If the service's unit sets `PEERVIEW_CONFIG`, put the same `PEERVIEW_CONFIG=/path/to/peerview.toml` on a line of its own above the schedule line. Read what it did with `journalctl -t peerview-remove-files`. It prints how many works had their authors told, how many videos were removed and how much room that freed, and exits with 1 when something needs a person (mail down).

To keep one work's video longer, when an organizer asks:

```bash
sudo -u peerview -H /opt/peerview/app/.venv/bin/python -m peerview.remove_files \
  --keep https://review.example.org/submissions/WORK --until 2027-03-01
```

The **Privacy** page states the rule in the site's own numbers; restart the service after changing them, so the page and the command agree. Backups hold a removed video until they are replaced.

**Selling more time (ADR 0039).** Set `keep_cents_per_10mb` in `[storage]` (whole euro cents for every started 10 MB, for 30 days; 0 or absent: not sold) and the work's page offers an organizer **Keep 30 more days**, paid from their credit. It needs the removal rule above and credit (section 8b); without a price the page tells organizers to write to you, and you use `--keep`. The price shows on the **Pricing** page and the **Terms** mention it, so restart the service after changing it. The author and the organizers see the day a video leaves on its work's page as soon as the rule gives it one, whether or not you sell more time. What was paid is in `credit_entries` with the kind `keep`; its reference is the work and the day paid for.

**The MCP service** (`/mcp`, ADR 0023) needs no account, so strangers can call it. The application allows 20 prepared requests per client address every 10 minutes in each worker; for a limit across workers, add one in nginx:

```nginx
limit_req_zone $binary_remote_addr zone=mcp:10m rate=30r/m;   # in the http block
location = /mcp {
    limit_req zone=mcp burst=20 nodelay;
    client_max_body_size 300k;
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

**Tunnel.** A tunnel that ends TLS at its provider (for example `cloudflared`) can replace nginx: point its public hostname at `http://127.0.0.1:8000`. It must run on the same host, or `--forwarded-allow-ips` must name the address it connects from.

## 8. Outgoing email

peerview.it sends verification mails, invitations and the notice that reviews are ready (ADR 0028) over SMTP only. Every five minutes each worker also releases the reviews of rounds whose due time has passed and mails their authors; a release is recorded in the database, so two workers never send the same notice twice. Use a relay that signs for your domain, and publish its SPF, DKIM and DMARC records before the first invitation. Send yourself an invitation and check that the headers say `spf=pass` and `dkim=pass`.

## 8a. AI reviews and the free models

People can ask AI models to review their work (ADR 0025). The paid models run at their own services with the person's key; peerview.it only passes the key on, for one request, and never stores it. The free models run on **your own** [Ollama](https://ollama.com) server. Without one, people see only the paid models.

peerview.it's hosted site uses an AMD BC-250 board with 16 GB of shared memory. Small models (7 to 12 billion parameters) fit; one review of a short essay takes a few minutes. peerview.it sends the free server one review at a time.

On the model server (Debian, on the same private network as peerview.it):

```bash
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl edit ollama        # add: [Service] Environment="OLLAMA_HOST=0.0.0.0:11434"
sudo systemctl restart ollama
ollama pull qwen3:8b              # and any others; embedding models are never offered
```

Let only the peerview.it server reach port 11434 (a firewall rule or a private network): Ollama has no login. Then in `peerview.toml`:

```toml
[ai]
ollama_url = "http://10.0.0.7:11434"
local_place = "Finland"
local_country = "FI"
local_context = 8192                  # raise it if the board has memory to spare
# local_models = ["qwen3:8b"]         # offer only these
```

peerview.it looks up the installed models every five minutes; if the server is off, the free models are simply not offered and the log says so once. Reviews are written in the background and survive nothing: after a restart, free reviews are queued again and keyed ones ask the person to try again. Free reviews are limited to ten a person a day.

The prices of the paid models are in `src/peerview/adapters/ai/models.toml`, with the date each was checked. They change often: check them every month. Set `enabled = false` to switch AI reviews off.

## 8b. Selling credit through Paddle

Paddle sells credit as merchant of record (ADR 0026); the step-by-step setup, sandbox first, is in [`docs/business/paddle-application.md`](../business/paddle-application.md). On the server:

- Paddle posts signed notifications to `https://<your site>/paddle/webhook`. The proxy must pass `POST` there with the body untouched; peerview.it checks the signature against the raw bytes.
- The webhook secret and peerview.it's own model keys are secrets: put them in files readable by the `peerview` account only (`webhook_secret_file`, `[ai] keys_file`, `chmod 600`). The keys file is TOML, one line per service: `anthropic = "sk-ant-…"`. A service without a key there can still be used with the person's own key.
- Without `[paddle]` the site sells nothing: the Pricing page says credit opens soon.

## 8c. A server installed before the rename

A server set up under the product's old name keeps working, but the systemd unit must name the new Python package when you deploy this version. The commands are in [ADR 0027](../adr/0027-brand-peerview-it.md#moving-a-running-server).

## 9. Backup

Submitted text, PDFs and code are stored **in PostgreSQL** (table `revisions`). Videos are files in `[storage] files_dir`, each named by the SHA-256 of its bytes, and the database only names them (tables `revisions` and `kept_files`): back the folder up together with the database, for example with `rsync -a /var/lib/peerview/files/ BACKUP/files/` after the dump. A file is never changed once written, so copying while the site runs is safe; a dump without the folder restores every review and comment but no video (ADR 0037). AI reviews are in `ai_reviews`; no key is stored anywhere. Credit is in `credit_entries`; Paddle keeps the payments themselves. The table `prepared_requests` also holds files that visitors chose before signing in, for one hour (at most 200 at a time, 2 GB at the very most); the running site deletes them when they expire (ADR 0024). Dump regularly and test a restore. Valkey needs no backup; it only holds copies. Keep the configuration and the secret key with the dumps: with a new key, everyone is signed out.

```bash
sudo -u postgres pg_dump --format=custom peerview > peerview-$(date +%F).dump
sudo -u postgres pg_restore --clean --dbname peerview peerview-2026-11-15.dump
```

## 10. Update

```bash
cd /opt/peerview/app
sudo -u peerview -H git pull --ff-only
sudo -u peerview -H env UV_PYTHON_PREFERENCE=only-system \
  /opt/peerview/.local/bin/uv sync --frozen --no-dev --extra postgres --extra valkey
sudo systemctl restart peerview         # migrates, then starts
```

Take a dump first. Read the release notes; the plugin API is unstable until version 0.2.

## 11. Planned sections

| Topic | Milestone |
|---|---|
| Monitoring, logs, performance budgets | M7 |
| Quotas and payment (hosted mode only), separate file storage | M8 |
| LTI 1.3 registration in Moodle | M9 |

## 12. Licence duties

peerview.it is AGPL-3.0-or-later. If you run a modified version for others over a network, you must offer them your source. The page footer links to `SOURCE_URL` in `src/peerview/adapters/web/app.py`; point it at your own repository if you change the code.
