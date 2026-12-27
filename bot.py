#!/usr/bin/env python3
"""Calibration Compass — live prediction-market bot for predicted.gg.

Strategy (built for a gamma=10 MPPM score, which punishes variance far
more than it rewards raw return):

* Only buy heavy favourites.  A binary contract priced at p pays 1 with
  probability roughly p; the favourite-longshot bias means contracts in
  the 0.88-0.985 band have historically settled YES slightly more often
  than their price implies, and their payoff profile (small steady
  gains, rare bounded losses) is exactly what a high risk-aversion
  performance measure rewards.
* Diversify across many unrelated events and keep every single order
  near 1% of equity, so one surprise resolution dents a day's return
  instead of ruining it.
* Prefer markets resolving inside the race window so gains settle into
  equity rather than sitting as mark-to-market noise.
* Never chase: orders are limit buys at most a cent above the public
  quote, so a moved market simply does not fill.

Quotes come from Polymarket's public gamma API (the venue itself sends
no market data); instruments and orders go through predicted.gg.
The agent API key is read from the PREDICTED_API_KEY environment
variable and is never written to disk by this program.

Usage:
    PREDICTED_API_KEY=... COMMIT8=<submitted commit[:8]> \
        python3 bot.py --live --max-orders 12
Without --live the bot prints the orders it would place.
"""
import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request

PREDICTED = "https://predicted.gg"
GAMMA = "https://gamma-api.polymarket.com"
PRICE_LO, PRICE_HI = 0.88, 0.985
ORDER_FRACTION = 0.012          # ~1.2% of equity per order
MAX_TOTAL_FRACTION = 0.20       # never commit more than 20% in one run
DEADLINE = "2027-01-03"         # prefer resolutions on/before this date


def http_json(url, key=None, payload=None):
    headers = {"Content-Type": "application/json", "User-Agent": "calibration-compass/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def public_quotes():
    """Map normalised Polymarket question -> (yes_price, end_date)."""
    quotes = {}
    for offset in (0, 500, 1000):
        url = (f"{GAMMA}/markets?closed=false&limit=500&offset={offset}"
               "&order=volume24hr&ascending=false")
        try:
            markets = http_json(url)
        except Exception as exc:  # keep whatever we already have
            print(f"gamma page {offset} failed: {exc}", file=sys.stderr)
            break
        if not markets:
            break
        for m in markets:
            try:
                prices = json.loads(m.get("outcomePrices") or "[]")
                yes = float(prices[0])
            except (ValueError, IndexError, TypeError):
                continue
            quotes[norm(m.get("question", ""))] = (yes, (m.get("endDate") or "")[:10])
    return quotes


def open_instruments(key):
    items, cursor = [], None
    for _ in range(20):
        q = {"asset_class": "prediction", "resolution_status": "open", "limit": "200"}
        if cursor:
            q["cursor"] = cursor
        page = http_json(f"{PREDICTED}/v1/instruments?{urllib.parse.urlencode(q)}", key)
        items.extend(page.get("items", []))
        cursor = page.get("next_cursor")
        if not page.get("has_more") or not cursor:
            break
    return items


def candidates(key):
    quotes = public_quotes()
    held = set()
    try:
        for pos in http_json(f"{PREDICTED}/v1/positions", key).get("items", []):
            held.add(pos.get("symbol"))
    except Exception:
        pass
    picks, seen_events = [], set()
    for inst in open_instruments(key):
        if not inst.get("tradable") or inst.get("close_only"):
            continue
        if not inst["symbol"].endswith(".POLYMARKET") or inst["symbol"] in held:
            continue
        event = inst.get("event_id")
        if event in seen_events:
            continue
        quote = quotes.get(norm(inst.get("name", "")))
        if not quote:
            continue
        yes_price, end_date = quote
        price = yes_price if inst.get("outcome_side") == "yes" else 1.0 - yes_price
        if not (PRICE_LO <= price <= PRICE_HI):
            continue
        seen_events.add(event)
        soon = 0 if (end_date and end_date <= DEADLINE) else 1
        # Favourites nearest the middle of the band first: the very
        # highest prices earn almost nothing per unit of tail risk.
        picks.append((soon, abs(price - 0.94), inst["symbol"], price, end_date))
    picks.sort()
    return picks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="actually place orders")
    ap.add_argument("--max-orders", type=int, default=12)
    ap.add_argument("--state", default=os.path.expanduser("~/.calibration-compass-state.json"))
    args = ap.parse_args()

    key = os.environ.get("PREDICTED_API_KEY")
    if not key:
        print("PREDICTED_API_KEY is not set", file=sys.stderr)
        return 2
    commit8 = os.environ.get("COMMIT8", "")
    if args.live and not re.fullmatch(r"[0-9a-f]{8}", commit8):
        print("COMMIT8 must be the first 8 hex chars of the submitted commit",
              file=sys.stderr)
        return 2

    account = http_json(f"{PREDICTED}/v1/account", key)
    equity = float(account["equity"])
    budget_each = equity * ORDER_FRACTION
    budget_total = equity * MAX_TOTAL_FRACTION
    print(f"equity {equity:.2f}  per-order budget {budget_each:.2f}")

    state = {"counter": 0, "ordered": []}
    if os.path.exists(args.state):
        state = json.load(open(args.state))

    spent = 0.0
    placed = 0
    for _soon, _dist, symbol, price, end_date in candidates(key):
        if placed >= args.max_orders or spent + budget_each > budget_total:
            break
        if symbol in state["ordered"]:
            continue
        qty = int(budget_each / price * 100) / 100
        if qty < 5:
            continue
        limit = round(min(price + 0.01, 0.99), 3)
        state["counter"] += 1
        client_id = f"mf1.{commit8 or 'dryrun00'}.{state['counter']}"
        order = {
            "client_order_id": client_id,
            "symbol": symbol,
            "asset_class": "prediction",
            "side": "buy",
            "qty": f"{qty:.2f}",
            "type": "limit",
            "limit_price": f"{limit:.3f}",
            "time_in_force": "gtc",
        }
        print(f"{'LIVE' if args.live else 'dry '} {client_id} {symbol} "
              f"qty {qty:.2f} @ <={limit:.3f} (quote {price:.3f}, ends {end_date})")
        if args.live:
            try:
                resp = http_json(f"{PREDICTED}/v1/orders", key, order)
            except Exception as exc:
                body = exc.read().decode()[:300] if hasattr(exc, "read") else str(exc)
                print(f"  refused: {body}", file=sys.stderr)
                continue
            state["ordered"].append(symbol)
            print(f"  -> {json.dumps(resp.get('order', resp))[:300]}")
        spent += qty * price
        placed += 1

    if args.live:
        with open(args.state, "w") as fh:
            json.dump(state, fh)
    print(f"{placed} orders, ~{spent:.2f} committed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
