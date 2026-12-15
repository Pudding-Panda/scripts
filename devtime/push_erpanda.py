#!/usr/bin/env python3
"""
Push per-client daily devtime totals to ERPanda (POST /api/internal/devtime-hours).

  python3 push_erpanda.py [--days 3]
  python3 push_erpanda.py --from 2026-12-15 --to 2026-12-20
  python3 push_erpanda.py --dry-run
"""

import argparse
import http.client
import json
import os
import socket
import ssl
import subprocess
from datetime import date, datetime, timedelta, timezone

from weekly_report_email import fetch_report

ERPANDA_HOST = "erpanda-api.apps.puddi.ng"
ERPANDA_PATH = "/api/internal/devtime-hours"
TZ = timezone(timedelta(hours=-3))
# First day with the 2026-12-14 hook fix; earlier days hold untagged agent prompts.
FIRST_CLEAN_DAY = date(2026, 12, 15)


def get_token():
    token = open("/root/.op_service_account_token").read().strip()
    env = {**os.environ, "OP_SERVICE_ACCOUNT_TOKEN": token}
    return subprocess.check_output(
        ["op", "item", "get", "PPD - ERPanda devtime ingest token", "--vault", "ppanda/internal",
         "--fields", "credential", "--reveal"],
        env=env,
    ).decode().strip()


def day_rows(day):
    start = datetime(day.year, day.month, day.day, tzinfo=TZ)
    report = fetch_report(frm=start.timestamp(), to=(start + timedelta(days=1)).timestamp())
    return [
        {"client": client, "day": day.isoformat(), "seconds": min(int(data["total_seconds"]), 86400)}
        for client, data in report["by_client"].items()
    ]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--from", dest="frm")
    p.add_argument("--to")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    today = datetime.now(TZ).date()
    first = date.fromisoformat(a.frm) if a.frm else today - timedelta(days=a.days - 1)
    first = max(first, FIRST_CLEAN_DAY)
    last = date.fromisoformat(a.to) if a.to else today
    rows = []
    d = first
    while d <= last:
        rows += day_rows(d)
        d += timedelta(days=1)

    if a.dry_run:
        print(json.dumps(rows, indent=1))
        return

    # The public IP does not hairpin on jenkins, so connect to the local proxy with the real TLS hostname.
    sock = ssl.create_default_context().wrap_socket(
        socket.create_connection(("127.0.0.1", 443), timeout=30), server_hostname=ERPANDA_HOST
    )
    conn = http.client.HTTPSConnection(ERPANDA_HOST)
    conn.sock = sock
    conn.request(
        "POST", ERPANDA_PATH, body=json.dumps({"days": rows}),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {get_token()}"},
    )
    resp = conn.getresponse()
    body = resp.read().decode()
    if resp.status != 200:
        raise SystemExit(f"ERPanda answered {resp.status}: {body}")
    print(f"{first}..{last}: {body}")


if __name__ == "__main__":
    main()
