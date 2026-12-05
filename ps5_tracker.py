#!/usr/bin/env python3
"""
PlayStation Direct (Belgium) PS5 restock tracker.
Emails you when ANY PS5 console or bundle, new or certified refurbished,
becomes available on direct.playstation.com/nl-be.

Needs only Python 3.9+ (no pip installs).

SETUP
  1. Put this file and ps5_tracker.env in the same folder.
  2. Fill in ps5_tracker.env.
  3. python ps5_tracker.py --test-push    (phone notification, see .env)
     python ps5_tracker.py --test-email   (optional email)
  4. python ps5_tracker.py --test         (checks every console page once)
  5. python ps5_tracker.py --loop         (leave open; PC must stay on)

Run it from your home internet; cloud servers are usually blocked.
"""
import argparse
import gzip
import html
import json
import os
import random
import re
import smtplib
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE_FILE = Path(os.environ.get("PS5_STATE_FILE") or HERE / "ps5_tracker_state.json")
ENV_FILE = HERE / "ps5_tracker.env"

# Every PS5 console / bundle / refurbished product ID on PlayStation Direct BE
# (taken from their "PS5 - all products" page). Each ID opens that product's page.
PRODUCT_IDS = """
PSD001-PSDE01916_79-PS5DIGITALSLOSSE
PSD001-PSDE01916_79-PS5DIGITALKKBAEE
PSD001-PSDE01834_87-PS5DIGITAL2B3XVE
PSD001-PSDE01834_87-PS5DIGITALBHM35E
PSD001-PSDE01847_03-PS5PROBASEB2ZIVE
PSD001-PSDE01835_51-PS5GOYGOLDYZWIJE
PSD001-PSDE01835_51-PS5ASTROBO5LQOTE
PSD001-PSDE01835_51-PS5CONSOLEXQCDWE
PSD001-PSDE01835_51-PS5COD6BASNQZJTE
PSD001-PSDE01835_51-PS5FORTNIT3TFSFE
PSD001-PSDE01835_51-PS5CONSOLEDECL5E
PSD001-PSDE01835_51-PS5PSPLUSSC2SDGE
PSD001-PSDE01929_59-PS5CONSOLEHB2OYE
PSD001-PSDE01929_59-PS5CONSOLETAPQ3E
PSD001-PSDE01929_59-PS5CONSOLEKOMN4E
PSD001-PSDE01929_59-PS5CONSOLETBMPGE
PSD001-PSDE01840_63-PS5GRADEDCEC7XZE
PSD001-PSDE00233_59-PS5GRADEDCLIZSLE
PSD001-PSDE00234_23-PS5GRADEDDMBTOTE
PSD001-PSDE00356_47-RECERTIFIE3YQNSE
""".split()

PDP_URL = "https://www.playstation.com/api/pdp-redirect/?locale=nl-be&id={}"

# Direct page for each product (tried first; the redirect link above is the backup).
PRODUCT_URLS = {
    "PSD001-PSDE01835_51-PS5ASTROBO5LQOTE":
        "https://www.playstation.com/nl-be/ps5/ghost-of-yotei-limited-edition-bundle-black/product/astro-bot-bundle/",
    "PSD001-PSDE01835_51-PS5CONSOLEDECL5E":
        "https://www.playstation.com/nl-be/ps5/ghost-of-yotei-limited-edition-bundle-black/product/playstation-5-console-model-group-slim/",
    "PSD001-PSDE01835_51-PS5GOYGOLDYZWIJE":
        "https://www.playstation.com/nl-be/ps5/ghost-of-yotei-limited-edition-bundle-black/product/ghost-of-yotei-limited-edition-bundle-gold/",
    "PSD001-PSDE01929_59-PS5CONSOLETAPQ3E":
        "https://www.playstation.com/nl-be/ps5/1-tb-disc/product/two-dualsense-wireless-controllers-bundle/",
    "PSD001-PSDE01916_79-PS5DIGITALSLOSSE":
        "https://www.playstation.com/nl-be/ps5/digital-edition-825-gb/product/marvels-wolverine-battle-yellow-limited-edition-bundle/",
    "PSD001-PSDE01835_51-PS5COD6BASNQZJTE":
        "https://www.playstation.com/nl-be/ps5/ghost-of-yotei-limited-edition-bundle-black/product/call-of-duty-black-ops-6-bundle/",
    "PSD001-PSDE00233_59-PS5GRADEDCLIZSLE":
        "https://www.playstation.com/nl-be/ps5/certified-refurbished-ps5-slim/product/PSD001-PSDE00233_59-PS5GRADEDCLIZSLE/",
    "PSD001-PSDE01929_59-PS5CONSOLEKOMN4E":
        "https://www.playstation.com/nl-be/ps5/1-tb-disc/product/ea-sports-fc-26-bundle/",
    "PSD001-PSDE01835_51-PS5FORTNIT3TFSFE":
        "https://www.playstation.com/nl-be/ps5/ghost-of-yotei-limited-edition-bundle-black/product/fortnite-cobalt-star-bundle/",
    "PSD001-PSDE01929_59-PS5CONSOLEHB2OYE":
        "https://www.playstation.com/nl-be/ps5/1-tb-disc/product/PSD001-PSDE01929_59-PS5CONSOLEHB2OYE/",
    "PSD001-PSDE01929_59-PS5CONSOLETBMPGE":
        "https://www.playstation.com/nl-be/ps5/1-tb-disc/product/fortnite-flowering-chaos-bundle/",
    "PSD001-PSDE01840_63-PS5GRADEDCEC7XZE":
        "https://www.playstation.com/nl-be/ps5/certified-refurbished/product/PSD001-PSDE01840_63-PS5GRADEDCEC7XZE/",
    "PSD001-PSDE01834_87-PS5DIGITAL2B3XVE":
        "https://www.playstation.com/nl-be/ps5/playstation-digital-edition-console-model-group-slim/product/30th-anniversary-limited-edition-bundle/",
    "PSD001-PSDE01916_79-PS5DIGITALKKBAEE":
        "https://www.playstation.com/nl-be/ps5/digital-edition-825-gb/product/PSD001-PSDE01916_79-PS5DIGITALKKBAEE/",
    "PSD001-PSDE00234_23-PS5GRADEDDMBTOTE":
        "https://www.playstation.com/nl-be/ps5/certified-refurbished-ps5-slim-digital-edition/product/PSD001-PSDE00234_23-PS5GRADEDDMBTOTE/",
    "PSD001-PSDE00356_47-RECERTIFIE3YQNSE":
        "https://www.playstation.com/nl-be/ps5/certified-refurbished-playstation-5-pro-console/product/PSD001-PSDE00356_47-RECERTIFIE3YQNSE/",
    "PSD001-PSDE01835_51-PS5CONSOLEXQCDWE":
        "https://www.playstation.com/nl-be/ps5/ghost-of-yotei-limited-edition-bundle-black/product/playstation-5-console-two-dualsense-wireless-controllers-bundle/",
    "PSD001-PSDE01834_87-PS5DIGITALBHM35E":
        "https://www.playstation.com/nl-be/ps5/playstation-digital-edition-console-model-group-slim/product/playstation-5-digital-edition-two-dualsense-wireless-controllers-bundle/",
    "PSD001-PSDE01847_03-PS5PROBASEB2ZIVE":
        "https://www.playstation.com/nl-be/ps5/playstation-5-pro-console/product/PSD001-PSDE01847_03-PS5PROBASEB2ZIVE/",
    "PSD001-PSDE01835_51-PS5PSPLUSSC2SDGE":
        "https://www.playstation.com/nl-be/ps5/ghost-of-yotei-limited-edition-bundle-black/product/PSD001-PSDE01835_51-PS5PSPLUSSC2SDGE/",
}


SOLD_OUT_PHRASES = ["op dit moment uitverkocht"]
SOLD_OUT_SCHEMA = ("OutOfStock", "SoldOut", "Discontinued")
IN_STOCK_SCHEMA = ("InStock", "LimitedAvailability", "OnlineOnly")

# Safety net against pricing mistakes (EUR). 0 = no cap.
MAX_PRICE_CONSOLE = 1000
MAX_PRICE_PRO = 1800
RE_ALERT_HOURS = 6   # remind again if it is still in stock after this long

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


# ----------------------------- helpers ------------------------------------
def load_env():
    cfg = dict(os.environ)
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip().strip('"').strip("'")
    return cfg


def log(msg):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "nl-BE,nl;q=0.9,en;q=0.5",
        "Accept-Encoding": "gzip",
        "Cache-Control": "no-cache",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
    })
    with urllib.request.urlopen(req, timeout=timeout,
                                context=ssl.create_default_context()) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw.decode(r.headers.get_content_charset() or "utf-8", errors="replace")


def jsonld_blocks(page):
    out = []
    for b in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>',
                        page, re.S | re.I):
        try:
            out.append(json.loads(b))
        except ValueError:
            continue
    return out


def find_products(node):
    """Yield every schema.org Product dict inside a JSON-LD structure."""
    if isinstance(node, list):
        for n in node:
            yield from find_products(n)
    elif isinstance(node, dict):
        t = node.get("@type")
        if t == "Product" or (isinstance(t, list) and "Product" in t):
            yield node
        for v in node.values():
            if isinstance(v, (dict, list)):
                yield from find_products(v)


def read_product_page(page, product_id):
    """Return one item dict for a PlayStation Direct product page.

    The page's structured data alone is NOT reliable: on several pages it says
    InStock while the page says sold out. So a console only counts as available
    when none of these "sold out" signals is present:
      1. the text "Op dit moment uitverkocht" anywhere on the page
      2. the buy button area saying "Niet beschikbaar voor aankoop"
      3. the structured offer saying OutOfStock
    and the structured offer says InStock.
    """
    products = [p for b in jsonld_blocks(page) for p in find_products(b)
                if p.get("name") and p.get("offers")]
    if not products:
        raise RuntimeError("no product data on page (blocked or page changed)")
    p = products[0]
    name = html.unescape(str(p["name"])).replace("\t", " ").strip()
    offers = p["offers"] if isinstance(p["offers"], list) else [p["offers"]]
    avail = [str(o.get("availability", "")).split("/")[-1] for o in offers]
    low = page.lower()
    m = re.search(r'data-mfe-name="ctawithprice"[^>]*>(.{0,700})', low, re.S)
    cta_text = re.sub(r"<[^>]+>", " ", m.group(1)) if m else ""
    sold = (any(ph in low for ph in SOLD_OUT_PHRASES)
            or "niet beschikbaar voor aankoop" in cta_text
            or any(a in SOLD_OUT_SCHEMA for a in avail))
    in_stock = (not sold) and any(a in IN_STOCK_SCHEMA for a in avail)
    price = None
    try:
        price = float(str(offers[0].get("price")).replace(",", "."))
    except (TypeError, ValueError):
        pass
    refurb = bool(re.search(r"refurb|GRADED|RECERT", name + product_id, re.I))
    return {"key": product_id, "name": name, "price": price, "in_stock": in_stock,
            "kind": "refurbished" if refurb else "new",
            "url": PDP_URL.format(product_id)}


def price_ok(item):
    p = item["price"]
    if p is None:
        return True
    cap = MAX_PRICE_PRO if re.search(r"\bpro\b", item["name"], re.I) else MAX_PRICE_CONSOLE
    return not cap or p <= cap


def fetch_product(fetcher, pid):
    """Direct product page first; if that fails, the redirect link."""
    direct = PRODUCT_URLS.get(pid)
    if direct:
        try:
            return fetcher(direct), direct
        except (urllib.error.URLError, OSError):
            pass
    url = PDP_URL.format(pid)
    return fetcher(url), url


def check_all(fetcher=fetch, pause=True):
    items, errors = [], []
    for pid in PRODUCT_IDS:
        try:
            page, url = fetch_product(fetcher, pid)
            it = read_product_page(page, pid)
            it["url"] = url
            it["buyable"] = it["in_stock"] and price_ok(it)
            items.append(it)
        except (urllib.error.URLError, OSError, RuntimeError, ValueError) as e:
            errors.append((pid, str(e)))
        if pause:
            time.sleep(random.uniform(1.0, 2.5))
    return items, errors


# ----------------------------- state + email -------------------------------
def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=1), encoding="utf-8")


def new_alerts(items, state, now=None):
    now = now or time.time()
    alerts = []
    for it in items:
        prev = state.get(it["key"], {})
        if it["buyable"]:
            fresh = not prev.get("in_stock")
            stale = now - prev.get("alerted", 0) > RE_ALERT_HOURS * 3600
            if fresh or stale:
                alerts.append(it)
                state[it["key"]] = {"in_stock": True, "alerted": now}
            else:
                state[it["key"]] = {"in_stock": True, "alerted": prev.get("alerted", now)}
        else:
            state[it["key"]] = {"in_stock": False, "alerted": prev.get("alerted", 0)}
    return alerts


def send_email(cfg, subject, body):
    need = [k for k in ("SMTP_USER", "SMTP_PASS", "EMAIL_TO") if not cfg.get(k)]
    if need:
        raise SystemExit(f"Missing in ps5_tracker.env: {', '.join(need)}")
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, cfg["SMTP_USER"], cfg["EMAIL_TO"]
    msg.set_content(body)
    with smtplib.SMTP_SSL(cfg.get("SMTP_HOST", "smtp.gmail.com"),
                          int(cfg.get("SMTP_PORT", "465")),
                          context=ssl.create_default_context(), timeout=30) as s:
        s.login(cfg["SMTP_USER"], cfg["SMTP_PASS"].replace(" ", ""))
        s.send_message(msg)


def send_push(cfg, title, message, click=None):
    """Phone push via ntfy.sh (free app, no account). Topic = your secret name."""
    topic = cfg.get("NTFY_TOPIC", "").strip()
    if not topic:
        raise SystemExit("Missing NTFY_TOPIC in ps5_tracker.env")
    payload = {"topic": topic, "title": title, "message": message,
               "priority": 5, "tags": ["video_game", "rotating_light"]}
    if click:
        payload["click"] = click
    req = urllib.request.Request(
        cfg.get("NTFY_SERVER", "https://ntfy.sh"),
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20, context=ssl.create_default_context()) as r:
        r.read()


def notify(cfg, subject, body, click=None):
    """Send on every channel that is configured. Returns True if any worked."""
    ok = False
    if cfg.get("NTFY_TOPIC"):
        try:
            send_push(cfg, subject, body, click)
            log("phone push sent")
            ok = True
        except Exception as e:
            log(f"PUSH FAILED: {e}")
    if cfg.get("SMTP_USER") and cfg.get("SMTP_PASS") and cfg.get("EMAIL_TO"):
        try:
            send_email(cfg, subject, body)
            log("email sent")
            ok = True
        except Exception as e:
            log(f"EMAIL FAILED: {e}")
    if not (cfg.get("NTFY_TOPIC") or cfg.get("SMTP_USER")):
        log("No alert channel set in ps5_tracker.env!")
    return ok


def alert_email(alerts):
    a0 = alerts[0]
    price = f" - EUR {a0['price']:.2f}" if a0["price"] else ""
    subject = f"PS5 IN STOCK ({a0['kind']}): {a0['name'][:60]}{price}"
    if len(alerts) > 1:
        subject += f" +{len(alerts) - 1} more"
    lines = ["PlayStation Direct has PS5 stock. Buy now, it sells out fast:", ""]
    for a in alerts:
        p = f"EUR {a['price']:.2f}" if a["price"] else "price: see page"
        lines += [f"- {a['name']} [{a['kind']}] {p}", f"  {a['url']}", ""]
    lines.append("Tip: be logged in to your PlayStation account already.")
    return subject, "\n".join(lines)


# ----------------------------- run modes -----------------------------------
def run_once(cfg):
    state = load_state()
    items, errors = check_all()
    n_in = sum(1 for i in items if i["buyable"])
    log(f"checked {len(items)} products, {n_in} available, {len(errors)} unreadable")
    for pid, e in errors[:3]:
        log(f"  could not read {pid}: {e}")

    # Health: if NOTHING could be read several runs in a row, say so once.
    health = state.get("_health", {"fails": 0, "warned": False})
    if items:
        if health.get("warned"):
            notify(cfg, "PS5 tracker works again", "PlayStation Direct is readable again.")
        health = {"fails": 0, "warned": False}
    else:
        health["fails"] = health.get("fails", 0) + 1
        if health["fails"] >= 3 and not health.get("warned"):
            if notify(cfg, "PS5 tracker cannot reach PlayStation",
                      "3 checks in a row failed (blocked or site changed). "
                      "You will NOT get restock alerts until this is fixed. "
                      f"Last error: {errors[0][1][:150] if errors else 'unknown'}"):
                health["warned"] = True
    state["_health"] = health

    alerts = new_alerts(items, state)
    save_state(state)
    if alerts:
        subject, body = alert_email(alerts)
        log("ALERT: " + subject)
        if not notify(cfg, subject, body, alerts[0]["url"]):
            for a in alerts:  # nothing got through: retry next round
                state[a["key"]]["in_stock"] = False
            save_state(state)
    return len(errors)


def self_test():
    print("Checking every PlayStation Direct console page once (no email)...\n")
    items, errors = check_all()
    for i in items:
        p = f"EUR {i['price']:.2f}" if i["price"] else "-"
        flag = "AVAILABLE" if i["buyable"] else ("available but over price cap" if i["in_stock"] else "sold out")
        print(f"  {i['name'][:62]:62} {i['kind']:11} {p:>9}  {flag}")
    for pid, e in errors:
        print(f"  X {pid}: {e}")
    print(f"\n{len(items)} readable, {len(errors)} failed.")
    if not items:
        print("Nothing readable: PlayStation may be blocking this connection. Tell me what error you see.")


def main():
    ap = argparse.ArgumentParser(description="PlayStation Direct BE PS5 restock tracker")
    ap.add_argument("--loop", action="store_true", help="keep checking forever")
    ap.add_argument("--test", action="store_true", help="check all pages once, no email")
    ap.add_argument("--test-email", action="store_true", help="send a test email")
    ap.add_argument("--test-push", action="store_true", help="send a test phone push")
    a = ap.parse_args()
    cfg = load_env()
    if a.test_email:
        send_email(cfg, "PS5 tracker: test email",
                   "Email works. You'll get a mail like this when a PS5 is available.")
        print("Test email sent to", cfg.get("EMAIL_TO"))
    elif a.test_push:
        send_push(cfg, "PS5 tracker test", "Push works. You'll get one like this when a PS5 is available.")
        print("Test push sent to topic:", cfg.get("NTFY_TOPIC"))
    elif a.test:
        self_test()
    elif not a.loop:
        run_once(cfg)
    else:
        interval = max(60, int(cfg.get("CHECK_EVERY_SECONDS", "180")))
        log(f"Tracking {len(PRODUCT_IDS)} PlayStation Direct products every ~{interval}s. Ctrl+C to stop.")
        while True:
            try:
                run_once(cfg)
            except Exception as e:
                log(f"unexpected error: {e}")
            time.sleep(interval + random.uniform(-0.2, 0.2) * interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
