#!/bin/sh
# Update an installed Musalla from its git repository.
#
#   musalla-update --check        is there anything newer upstream?
#   sudo musalla-update           pull and reinstall (the display restarts)
#   sudo musalla-update --branch next
#
# The first run clones the repository into $MUSALLA_SRC (default
# /var/lib/musalla/src); later runs just fetch. Installing runs the same
# `install.sh` the card image uses, so a machine updated this way converges on
# the same tree as a freshly flashed one.
set -eu

REPO=${MUSALLA_REPO:-https://gitlab.com/prayer-timetable/musalla.git}
SRC=${MUSALLA_SRC:-/var/lib/musalla/src}
BRANCH=${MUSALLA_BRANCH:-main}
INSTALLED=${MUSALLA_PREFIX:-/usr/local/lib/musalla}
CHECK_ONLY=0

while [ $# -gt 0 ]; do
    case "$1" in
        --check) CHECK_ONLY=1; shift ;;
        --branch) BRANCH=$2; shift 2 ;;
        --repo) REPO=$2; shift 2 ;;
        --src) SRC=$2; shift 2 ;;
        -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
done

command -v git >/dev/null || { echo "git is not installed (apt install git)" >&2; exit 1; }

installed_version() {
    [ -r "$INSTALLED/VERSION" ] && cat "$INSTALLED/VERSION" || echo "unknown"
}

if [ ! -d "$SRC/.git" ]; then
    [ "$CHECK_ONLY" = 1 ] && echo "no checkout yet — first check will clone into $SRC"
    echo "cloning $REPO"
    mkdir -p "$(dirname "$SRC")"
    git clone --quiet --branch "$BRANCH" "$REPO" "$SRC"
else
    echo "fetching in $SRC"
    git -C "$SRC" fetch --quiet origin "$BRANCH"
    git -C "$SRC" checkout --quiet "$BRANCH"
    git -C "$SRC" merge --quiet --ff-only "origin/$BRANCH" ||
        { echo "the checkout has local changes; fix them first" >&2; exit 1; }
fi

upstream_version=$(cat "$SRC/VERSION" 2>/dev/null || echo "unknown")
behind=$(git -C "$SRC" rev-list --count "HEAD..origin/$BRANCH" 2>/dev/null || echo 0)
sha=$(git -C "$SRC" rev-parse --short=7 HEAD)

echo "installed: $(installed_version)"
echo "upstream : $upstream_version ($sha), $behind commit(s) not installed"

if [ "$CHECK_ONLY" = 1 ]; then
    [ "$behind" = 0 ] && echo "up to date" || echo "run: sudo musalla-update"
    exit 0
fi

if [ "$(id -u)" != 0 ]; then
    echo "installing needs root: sudo musalla-update" >&2
    exit 1
fi

if [ "$behind" = 0 ] && [ "$(installed_version)" = "$upstream_version" ]; then
    echo "nothing to do"
    exit 0
fi

echo "installing"
"$SRC/install.sh"

echo "updated: $(installed_version) -> $(installed_version)"
echo "  (the display restarts itself; journalctl -u musalla -f)"
