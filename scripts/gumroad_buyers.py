"""Add new Gumroad buyers to the MailerLite "Buyers" group.

MailerLite then sends the branded EvolvIQ buyer thank-you email through an
automation that starts when someone joins the group.

Privacy: this repository is public, so the script never prints or stores
buyer emails or names. It only prints counts.
"""
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request

GUMROAD_TOKEN = os.environ.get("GUMROAD_TOKEN", "").strip()
MAILERLITE_TOKEN = os.environ.get("MAILERLITE_TOKEN", "").strip()
BUYERS_GROUP = os.environ.get("ML_BUYERS_GROUP", "208006417665230159").strip()  # MailerLite "Paid buyers"
# Optional: MailerLite group for free ($0) Scorecard downloads. Until it is set,
# free downloads are skipped (Gumroad's own receipt still delivers the file).
FREE_GROUP = os.environ.get("ML_FREE_GROUP", "").strip() or "208232767471748668"  # MailerLite "Free buyers"
# Only orders of this paid product go to the Buyers group.
PAID_PRODUCT = "process automation qualification workbook"
LOOKBACK_DAYS = 2


def is_paid_workbook(sale):
    """True only for a paid order of the EvolvIQ Process Automation Qualification Workbook."""
    name = (sale.get("product_name") or "").lower()
    try:
        price = int(sale.get("price") or 0)
    except (TypeError, ValueError):
        price = 0
    return PAID_PRODUCT in name and price > 0


def get_json(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def gumroad_sales():
    after = (dt.datetime.utcnow() - dt.timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    url = "https://api.gumroad.com/v2/sales?" + urllib.parse.urlencode(
        {"access_token": GUMROAD_TOKEN, "after": after})
    sales = []
    while url:
        data = get_json(url)
        if not data.get("success"):
            raise RuntimeError("Gumroad API did not return success")
        sales += data.get("sales", [])
        nxt = data.get("next_page_url")
        url = ("https://api.gumroad.com" + nxt + "&access_token=" + urllib.parse.quote(GUMROAD_TOKEN)) if nxt else None
    return sales


def ml_request(method, path, body=None):
    req = urllib.request.Request(
        "https://connect.mailerlite.com/api" + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": "Bearer " + MAILERLITE_TOKEN,
                 "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read().decode()
        return json.loads(raw) if raw else {}


def add_to_mailerlite(email, name, group=None):
    """Create or update the subscriber, then assign them to the Buyers group.

    Assigning through the group endpoint is what starts the MailerLite
    automation "when subscriber joins group".
    """
    body = {"email": email}
    if name:
        body["fields"] = {"name": name.split()[0]}
    sub = ml_request("POST", "/subscribers", body)
    sub_id = (sub.get("data") or {}).get("id")
    if not sub_id:
        raise RuntimeError("no subscriber id returned")
    ml_request("POST", f"/subscribers/{sub_id}/groups/{group or BUYERS_GROUP}")
    return True


def main():
    test_email = os.environ.get("TEST_EMAIL", "").strip().lower()
    if test_email:
        # Only EvolvIQ's own mailbox may be used for tests.
        if not test_email.endswith("@evolviqautomation.com"):
            print("Test address must be an @evolviqautomation.com address.")
            return 1
        add_to_mailerlite(test_email, "Buyer Test")
        print("Test buyer added to the Buyers group.")
        return 0
    if not GUMROAD_TOKEN or not MAILERLITE_TOKEN:
        print("GUMROAD_TOKEN or MAILERLITE_TOKEN secret not set yet; nothing to do.")
        return 0
    sales = gumroad_sales()
    ok = free_ok = free_skipped = skipped = failed = 0
    seen = set()
    for s in sales:
        email = (s.get("email") or "").strip().lower()
        paid = is_paid_workbook(s)
        key = (email, paid)
        if not email or key in seen:
            continue
        seen.add(key)
        if s.get("refunded") or s.get("chargedback") or s.get("disputed"):
            skipped += 1
            continue
        if not paid:
            # Free downloads (and any other product) never get the paid buyer email.
            if not FREE_GROUP:
                free_skipped += 1
                continue
            group = FREE_GROUP
        else:
            group = BUYERS_GROUP
        try:
            add_to_mailerlite(email, (s.get("full_name") or "").strip(), group)
            if paid:
                ok += 1
            else:
                free_ok += 1
        except Exception as e:  # never print the email
            failed += 1
            print("One contact could not be added:", type(e).__name__, getattr(e, "code", ""))
    print(f"Sales checked: {len(sales)} · paid buyers synced: {ok} · free downloads synced: {free_ok}"
          f" · free downloads skipped (no free group yet): {free_skipped}"
          f" · skipped (refunded): {skipped} · failed: {failed}")
    return 1 if failed and not (ok or free_ok) else 0


if __name__ == "__main__":
    sys.exit(main())
