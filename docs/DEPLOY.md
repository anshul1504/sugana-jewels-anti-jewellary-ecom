# Deploying and running Sugana Jewels

## How the live site is set up
* Server: AlmaLinux 8, 1 CPU / 2 GB (HeroXHost VPS). App folder `/srv/sugana`, runs as user `sugana`.
* Python 3.11 virtualenv in `/srv/sugana/venv`, **gunicorn** (systemd service `sugana`) behind **Nginx**.
* Database: **PostgreSQL** (`sugana`). Photos uploaded by the shop: `/srv/sugana/media/` (served directly by Nginx).
* HTTPS: Let's Encrypt via certbot (auto-renews with `certbot-renew.timer`).
* Domain DNS lives in the cPanel zone on `ns1/ns2.thewebfix.in`: `@` and `www` point to the VPS, `mail` and the MX record stay on the mail server.
* Email: store mailbox `noreply@suganajewels.com` through `mail.suganajewels.com` (SMTP 465). Alerts go to `info@`, customers reply to `help@`.
* Cron (`/etc/cron.d/sugana`, copy of `deploy/cron-sugana`): cancels abandoned payments every 10 minutes, backs up DB + photos nightly to `/var/backups/sugana` (14 days).
* Firewall: only ssh, http, https. fail2ban protects ssh.

## Releasing a change
1. Work locally, run `python scripts/checks/run_all.py`.
2. `git push` to GitHub.
3. On the server (as root): `bash /srv/sugana/deploy/update.sh`
4. `python scripts/checks/check_live_site.py https://suganajewels.com`

If a deploy goes wrong: `cd /srv/sugana && git log --oneline` then `runuser -u sugana -- git reset --hard <previous commit>` and `systemctl restart sugana`.
Restore data: `gunzip -c /var/backups/sugana/db-YYYY-MM-DD.sql.gz | sudo -u postgres psql sugana`.

## Razorpay (online payments)
1. Complete KYC on https://dashboard.razorpay.com (needed for Live mode).
2. Account & Settings -> API Keys -> generate **Live** keys. Put them in `/srv/sugana/.env`:
   `RAZORPAY_KEY_ID=rzp_live_...`, `RAZORPAY_KEY_SECRET=...`
3. Webhook: Account & Settings -> Webhooks -> add `https://suganajewels.com/razorpay/webhook/`
   events `payment.captured`, `order.paid`, `payment.failed`; choose a long secret and put the same text in `.env` as `RAZORPAY_WEBHOOK_SECRET`.
4. `systemctl restart sugana`, then place one real small order and refund it from Admin -> Orders (action *Refund via Razorpay*).
Until keys are set, checkout falls back to manual UPI payment.

## First-time server setup (what was done)
1. `dnf install python3.11 nginx postgresql-server certbot python3-certbot-nginx firewalld fail2ban git`
2. Create user `sugana`, folder `/srv/sugana`, PostgreSQL role and database `sugana`.
3. Get the code into `/srv/sugana` (git clone), create the venv, `pip install -r requirements.txt`, write `.env` from `.env.example`.
4. `python manage.py migrate`, `createsuperuser`, `collectstatic`.
5. Install `deploy/sugana.service` (systemd), `deploy/nginx-sugana.conf` (conf.d), `deploy/cron-sugana` (cron.d).
6. SELinux: `setsebool -P httpd_can_network_connect 1`, label `staticfiles` and `media` as `httpd_sys_content_t`.
7. Point DNS to the server, then `certbot --nginx -d suganajewels.com -d www.suganajewels.com --redirect`, and set `DJANGO_SSL_REDIRECT=1`, `SITE_URL=https://...` in `.env`.

## First-day checklist in /admin/
* Site settings: store email (`info@`), support email (`help@`), GSTIN + GST rate (for invoices), Google Analytics / Meta Pixel ids, Search Console code.
* Coupons, sales, offline-store stock, real product names and prices.
* Change the admin password after the first login.
