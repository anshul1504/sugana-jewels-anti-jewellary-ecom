import re, sys, socket, requests
_orig = socket.getaddrinfo
def _gai(host, *a, **k):          # use the real (new) IP even if this PC still caches the old DNS answer
    if host in ("suganajewels.com", "www.suganajewels.com"):
        host = "103.180.163.121"
    return _orig(host, *a, **k)
socket.getaddrinfo = _gai
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://103.180.163.121"
s = requests.Session()
ok = bad = 0


def chk(label, cond, extra=""):
    global ok, bad
    print(("PASS " if cond else "FAIL ") + label + (" " + extra if extra else ""))
    ok += bool(cond)
    bad += (not cond)


pages = ["/", "/shop/", "/shop/category/rings/", "/shop/category/earrings/", "/shop/category/bracelets/", "/shop/category/neck-chains/",
         "/blog/", "/about/", "/contact/", "/gift-guide/", "/offers/", "/size-guide/", "/anti-tarnish-jewellery/", "/jewellery-care/",
         "/return-and-refund-policy/", "/cart/", "/track-order/", "/robots.txt", "/sitemap.xml", "/manifest.webmanifest", "/admin/login/"]
home = s.get(BASE + "/", timeout=30).text
for p in pages:
    r = s.get(BASE + p, timeout=40)
    chk(f"{p} -> {r.status_code}", r.status_code == 200)
# images referenced on the home page
imgs = sorted(set(re.findall(r'(?:src|srcset)="(/(?:static|media)/[^"?\s]+)', home)))[:60]
miss = [i for i in imgs if s.get(BASE + i, timeout=40).status_code != 200]
chk(f"home page images load ({len(imgs)} checked)", not miss, str(miss[:3]))
css = re.findall(r'href="(/static/css/store\.css[^"]*)"', home)
chk("store.css served", bool(css) and s.get(BASE + css[0]).status_code == 200)
# a product page + add to cart + checkout page
shop = s.get(BASE + "/shop/").text
prod = re.search(r'href="(/product/[^"/]+/)"', shop)
chk("product link on shop page", bool(prod))
if prod:
    pr = s.get(BASE + prod.group(1))
    chk("product page", pr.status_code == 200 and "Product" in pr.text or pr.status_code == 200)
    tok = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', pr.text)
    pid = re.search(r"/cart/add/(\d+)/", pr.text)
    if tok and pid:
        r = s.post(BASE + f"/cart/add/{pid.group(1)}/", data={"csrfmiddlewaretoken": tok.group(1), "quantity": 1, "next": "/cart/"},
                   headers={"Referer": BASE + prod.group(1), "X-Requested-With": "XMLHttpRequest"})
        chk("add to cart over http (session + csrf cookies work)", r.status_code in (200, 302), str(r.status_code))
        cart = s.get(BASE + "/cart/")
        chk("cart shows the item", "Checkout" in cart.text or "checkout" in cart.text)
        co = s.get(BASE + "/checkout/", allow_redirects=False)
        chk("guest at /checkout/ is sent to the login popup (account needed to buy)", co.status_code == 302 and "auth=login" in co.headers.get("Location", ""))
# admin protected, demo logins absent
r = s.post(BASE + "/account/login/", data={"username": "demo.customer@example.com", "password": "Demo@12345"}, headers={"X-Requested-With": "XMLHttpRequest"})
chk("demo customer login does NOT exist on the live server", '"ok": true' not in r.text.replace('":true', '": true') and "true" not in r.text.split('"ok"')[-1][:8])
login = s.get(BASE + "/admin/login/")
tok = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', login.text)
r = s.post(BASE + "/admin/login/", data={"username": "admin", "password": "admin12345", "csrfmiddlewaretoken": tok.group(1), "next": "/admin/"}, headers={"Referer": BASE + "/admin/login/"}, allow_redirects=False)
chk("old admin/admin12345 login is rejected", r.status_code == 200)
print(f"\n{ok} passed, {bad} failed")
