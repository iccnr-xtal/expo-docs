#!/usr/bin/env python3
"""Count the downloads of the EXPO packages from the public cnrbox links.

ownCloud records every download from a public link in the activity stream of the
account that owns the share ("Public shared file ... was downloaded"). The
activity stream expires after some months, so this script:

  1. reads the new activities from cnrbox (newest first, stopping at the first
     one already saved);
  2. appends the downloads of files under software/expo_packages/ to a CSV file
     (id, date in UTC, file name);
  3. prints the number of downloads per file, version and platform, and the total.

Downloads started by EXPO's update check use the same links and are counted too.
A download is counted when it starts: repeated or interrupted downloads count once
each, and nothing identifies who downloaded.

Run it regularly (e.g. once a day with cron) so that no activity expires before
being saved:

    0 7 * * * python3 /home/corrado/expo-docs/scripts/download_stats.py --quiet

Credentials are read from ~/.netrc, as for make_download_page.py.

Usage:
    python3 scripts/download_stats.py [--csv FILE] [--offline] [--quiet]
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

from make_download_page import LOCAL_DIR, SERVER, SYNC_ROOT, Client, describe, version_key

CSV_FILE = SYNC_ROOT / "software" / "expo_stats" / "expo_downloads.csv"
REMOTE_DIR = "/" + LOCAL_DIR.relative_to(SYNC_ROOT).as_posix() + "/"
FIRST_DATE = "2026-11-13"  # the download page went online: older activities are ignored
PAGE_SIZE = 200
# The subject is in the language of the account (English at the moment)
DOWNLOAD_RE = re.compile(r"^Public shared file .* was downloaded$")
FIELDS = ["id", "date", "file"]


def load(path):
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def fetch(client, last_id):
    """Return the new downloads (id > last_id), oldest first."""
    new, start = [], 0
    while True:
        code, body = client.request(
            "GET", f"/ocs/v1.php/cloud/activity?format=json&start={start}&count={PAGE_SIZE}")
        if code != 200:
            sys.exit(f"Cannot read the activity stream (HTTP {code})")
        page = json.loads(body)["ocs"]["data"]
        if not page:
            break
        done = False
        for a in page:
            if a["id"] <= last_id or a["date"] < FIRST_DATE:
                done = True
                break
            if a.get("file", "").startswith(REMOTE_DIR) and DOWNLOAD_RE.match(a["subject"]):
                new.append({"id": a["id"], "date": a["date"],
                            "file": a["file"][len(REMOTE_DIR):]})
        if done:
            break
        start += PAGE_SIZE
    return sorted(new, key=lambda r: r["id"])


def save(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = not path.exists()
    with path.open("a", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        if header:
            writer.writeheader()
        writer.writerows(rows)


def report(rows):
    if not rows:
        print("No downloads recorded yet.")
        return
    # files moved to expo_packages/old/ are counted under their own name
    names = Counter(Path(r["file"]).name for r in rows)
    info = {n: describe(n) for n in names}
    by_version, by_platform = Counter(), Counter()
    for name, n in names.items():
        version, platform, _ = info[name]
        by_version[version or "?"] += n
        by_platform[platform] += n

    dates = sorted(r["date"] for r in rows)
    print(f"Downloads from {dates[0][:10]} to {dates[-1][:10]} (UTC)\n")
    width = max(len(n) for n in names)

    print("Per file:")
    for name in sorted(names, key=lambda n: (version_key(info[n][0]), n), reverse=True):
        print(f"  {name:<{width}}  {names[name]:>6}")
    print("\nPer version:")
    for v in sorted(by_version, key=lambda v: version_key(v if v != "?" else ""), reverse=True):
        print(f"  {v:<12}  {by_version[v]:>6}")
    print("\nPer platform:")
    for p, n in by_platform.most_common():
        print(f"  {p:<12}  {n:>6}")
    print(f"\nTotal: {len(rows)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--csv", type=Path, default=CSV_FILE,
                        help=f"file with the recorded downloads (default {CSV_FILE})")
    parser.add_argument("--offline", action="store_true",
                        help="do not contact cnrbox, only print the report")
    parser.add_argument("--quiet", action="store_true",
                        help="only update the CSV file, do not print the report (for cron)")
    args = parser.parse_args()

    path = args.csv.expanduser()
    rows = load(path)
    if not args.offline:
        last_id = max((int(r["id"]) for r in rows), default=0)
        new = fetch(Client(SERVER), last_id)
        if new:
            save(path, new)
            rows += new
        if not args.quiet:
            print(f"{len(new)} new downloads saved to {path}\n")
    if not args.quiet:
        report(rows)


if __name__ == "__main__":
    main()
