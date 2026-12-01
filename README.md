# Sugana Jewels - online store

Anti-Tarnish & Demi-Fine jewellery store (Neck Chains, Earrings, Rings, Bracelets) built with Django.
Live at **https://suganajewels.com** - admin at `/admin/`.

## What is inside

| Area | Highlights |
|---|---|
| Shop | product pages, filters, live search with suggestions, wishlist, cart that merges after login, sizes, sale prices |
| Checkout | guest or logged-in, gift option with message card, coupons, Razorpay online payment (+ webhook), invoices |
| Customers | login / sign-up / forgot password all in a popup, dashboard, orders, addresses, wishlist, verified-buyer reviews |
| After sales | order tracking, cancel before dispatch (automatic refund), damage claims with refund or replacement |
| Admin | Jazzmin theme, separate online / offline-store stock, sales and coupons, CSV import/export, owner dashboard |
| Content | blog, info pages, contact form, SEO (titles, schema, sitemap, robots), branded HTML emails |

## Project layout

```
config/        settings, root urls, wsgi
catalog/       products, categories, collections, sales engine, search (search.py), photo processing (imaging.py), covers.py
orders/        cart, checkout, payments (razorpay_client.py), coupons, damage claims, order emails/signals
accounts/      login/register/reset popups, customer dashboard, addresses, wishlist
content/       site settings, blog, FAQ, policies (policies.py), info pages (pages.py), mailer.py, sitemaps, context processors
templates/     base.html + one folder per app; emails/brand.html is the single email layout
static/        css/store.css (all our CSS), js/store.js (all our JS), images/ (logo, hero, covers, lifestyle photos)
scripts/checks/  regression checks (see below)
deploy/        server files: systemd unit, nginx, cron, update.sh, backup.sh
docs/          DEPLOY.md (go-live and server notes)
```

Rules we follow so the code stays easy to extend:
* Prices, stock and sales logic live in `catalog/models.py`, `catalog/sales.py`, `catalog/stock.py` - never in templates.
* Every email goes through `content/mailer.send_brand_mail()` (HTML + text, store logo, footer).
* Store details (name, phone, emails, GST, analytics ids) come from **Admin -> Site settings**, not from code.
* Theme CSS is overridden only in `static/css/store.css`; do not edit `custom.css` (original theme).
* Customer-facing text lives in templates, long policy text in `content/policies.py`.

## Run it on your computer

```bash
python -m venv venv && venv\Scripts\activate        # (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env                               # set DJANGO_DEBUG=1 for local work
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Useful commands
* `python manage.py import_catalog --source catalog_import [--refresh-images]` - import product folders (`PRICE x QTY ( CODE )`) from Drive downloads
* `python manage.py apply_product_content` - names and descriptions from `catalog/data/product_content.txt`
* `python manage.py build_product_covers` - header cover of every product page
* `python manage.py seed_blog` - the starter blog articles
* `python manage.py expire_unpaid_orders --minutes 45` - cancel abandoned online payments (runs from cron on the server)

## Checks (run before every release)

```bash
python scripts/checks/run_all.py                      # ~10 scripts, uses your local database only
python scripts/checks/audit_images.py                 # every page and image URL resolves
python scripts/checks/check_live_site.py https://suganajewels.com   # after deploying
```
Add a new `check_*.py` next to the others for each new feature and list it in `run_all.py`.

## Deploying

Push to GitHub, then on the server run `bash /srv/sugana/deploy/update.sh` (pulls, installs, migrates, collects static, restarts).
Server layout, first-time setup, Razorpay and email settings: see `docs/DEPLOY.md`.
Secrets live only in `/srv/sugana/.env` on the server (see `.env.example`).
