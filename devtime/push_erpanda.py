#!/usr/bin/env python3
"""
Push per-client daily devtime totals to ERPanda (POST /api/internal/devtime-hours).

  python3 push_erpanda.py [--days 3]
  python3 push_erpanda.py --from 2026-12-15 --to 2026-12-20
  python3 push_erpanda.py --dry-run
"""

import argparse
import json
import os
import subprocess
import urllib.request
from datetime import date, datetime, timedelta, timezone

from weekly_report_email import fetch_report

ERPANDA_URL = "https://erpanda-api.apps.puddi.ng/api/internal/devtime-hours"
TZ = timezone(timedelta(hours=-3))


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
    last = date.fromisoformat(a.to) if a.to else today
    rows = []
    d = first
    while d <= last:
        rows += day_rows(d)
        d += timedelta(days=1)

    if a.dry_run:
        print(json.dumps(rows, indent=1))
        return

    req = urllib.request.Request(
        ERPANDA_URL,
        data=json.dumps({"days": rows}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {get_token()}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        print(f"{first}..{last}: {resp.read().decode()}")


if __name__ == "__main__":
    main()
