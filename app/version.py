"""The version, and the commit it came from.

`VERSION` at the top of the checkout (and at the top of the installed tree —
`install.sh` copies it) is the number. When the code is running from a clone the
short git SHA is added, so a bug report can be matched to a commit even between
releases.

    describe()  -> "0.1.0 (a1b2c3d)"  or just "0.1.0" outside a clone
"""
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))

# installed tree: <prefix>/VERSION ; checkout: <repo>/VERSION
_CANDIDATES = (
    os.path.join(HERE, os.pardir, "VERSION"),
    os.path.join(HERE, os.pardir, os.pardir, "VERSION"),
    os.path.join(HERE, "VERSION"),
)


def _read_version():
    for path in _CANDIDATES:
        try:
            with open(path, encoding="utf-8") as fh:
                value = fh.read().strip()
        except OSError:
            continue
        if value:
            return value
    return "0.0.0"


VERSION = _read_version()


def git_sha(length=7):
    """Short SHA of the checkout the code is running from, or ""."""
    for root in (os.path.join(HERE, os.pardir), os.path.join(HERE, os.pardir, os.pardir)):
        try:
            done = subprocess.run(
                ["git", "-C", root, "rev-parse", "--short=%d" % length, "HEAD"],
                capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.SubprocessError):
            continue
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.strip()
    return ""


def describe():
    sha = git_sha()
    return "%s (%s)" % (VERSION, sha) if sha else VERSION
