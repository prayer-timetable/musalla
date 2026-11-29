#!/usr/bin/env python3
"""Check versioning and the update path.

    python3 tools/verify_version.py

The version has to be one string the screen, the web page and the update tool
all agree on, and `musalla-update --check` has to answer without touching the
installed tree. The update check is exercised against a throwaway local git
repository, so this runs offline.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, APP)

import version  # noqa: E402
import web_admin  # noqa: E402
from config import Config  # noqa: E402
from settings_model import SettingsModel  # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print("%-56s %s%s" % (label, "OK" if ok else "FAIL",
                          ("   " + detail) if detail else ""))
    if not ok:
        FAILURES.append(label)


def main():
    raw = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
    check("VERSION is a plain x.y.z", bool(re.fullmatch(r"\d+\.\d+\.\d+", raw)), raw)
    check("version.py reads the same number", version.VERSION == raw, version.VERSION)
    check("describe() carries the number",
          version.describe().startswith(raw), version.describe())
    check("describe() adds the commit in a checkout",
          raw in version.describe() and len(version.describe()) > len(raw),
          version.describe())

    # The installer has to ship both the number and the updater, or the version
    # would be invisible on a real box and there would be nothing to run.
    installer = open(os.path.join(ROOT, "install.sh"), encoding="utf-8").read()
    check("install.sh installs VERSION", '"$SRC/VERSION"' in installer)
    check("install.sh installs the updater", "tools/musalla-update.sh" in installer)

    # The settings row is what a user actually sees.
    cfg = Config(os.path.join(tempfile.mkdtemp(prefix="musalla-ver-"), "config.json"))
    model = SettingsModel(cfg)
    field = [f for _title, fields in model.sections for f in fields
             if f.label == "Version"]
    check("settings has a Version row", bool(field))
    if field:
        check("the Version row carries the version",
              version.describe() in str(field[0].get()), str(field[0].get()))
        check("the Version row is visible on the panel", field[0].panel)

    # The web page and /status must not disagree with it.
    page = web_admin._page(cfg, "")
    check("the LAN page shows the version", raw in page)
    server = web_admin.start(cfg, 8097, "127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    time.sleep(0.6)
    try:
        payload = json.load(urllib.request.urlopen("http://127.0.0.1:8097/status"))
        check("/status carries the version",
              payload.get("version", "").startswith(raw), str(payload.get("version")))
    finally:
        server.shutdown()

    # ---------------------------------------------------------- the updater
    work = tempfile.mkdtemp(prefix="musalla-upd-")
    upstream = os.path.join(work, "upstream")
    os.makedirs(upstream)
    git = ["git", "-C", upstream, "-c", "user.email=t@example.org",
           "-c", "user.name=t"]

    def sh(*args, **kwargs):
        return subprocess.run(list(args), capture_output=True, text=True,
                              timeout=120, **kwargs)

    sh("git", "init", "-q", "-b", "main", upstream)
    with open(os.path.join(upstream, "VERSION"), "w") as fh:
        fh.write("9.9.9\n")
    sh(*git, "add", "VERSION")
    sh(*git, "commit", "-qm", "v9.9.9")

    env = dict(os.environ, MUSALLA_REPO="file://" + upstream,
               MUSALLA_SRC=os.path.join(work, "src"),
               MUSALLA_PREFIX=os.path.join(work, "not-installed"))
    script = os.path.join(HERE, "musalla-update.sh")

    first = sh("sh", script, "--check", env=env)
    check("--check clones and reports the upstream version",
          "9.9.9" in first.stdout, first.stdout.strip().replace("\n", " | "))
    check("--check works without root", first.returncode == 0,
          "rc=%d %s" % (first.returncode, first.stderr.strip()[:80]))
    check("--check does not install anything",
          not os.path.exists(os.path.join(work, "not-installed", "app")))

    second = sh("sh", script, "--check", env=env)
    check("a second --check is quiet and current",
          "up to date" in second.stdout, second.stdout.strip().replace("\n", " | "))

    # An install run without root must refuse rather than half-update.
    guard = sh("sh", script, env=env)
    check("updating without root is refused",
          guard.returncode != 0 and "sudo" in (guard.stdout + guard.stderr),
          (guard.stdout + guard.stderr).strip().replace("\n", " | ")[:100])

    subprocess.run(["rm", "-rf", work], check=False)

    print()
    if FAILURES:
        print("FAIL: %d case(s)" % len(FAILURES))
        return 1
    print("OK: version is one number, shown everywhere, and the updater checks out")
    return 0


if __name__ == "__main__":
    sys.exit(main())
