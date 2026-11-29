"""Joining a Wi-Fi network from the panel or the SSH TUI.

A hall screen is usually installed before there is any cable, so the box has to
be able to pick a network from the screen itself. Raspberry Pi OS (Bookworm and
later) and Omarchy both run NetworkManager, so `nmcli` is the path when it is
there; `wpa_cli` is the fallback for images still on wpa_supplicant + dhcpcd.

Scanning and connecting take seconds, so both are offered two ways:

    scan()                      blocking — TUI, scripts, tests
    Job(wifi.scan, timeout=20)  a thread the panel polls while it keeps ticking

Nothing here assumes a wired LAN: the list is whatever the radio can hear, and
the status line reports the address the box actually got.
"""
import os
import shutil
import subprocess
import threading
import time

TIMEOUT = 25          # seconds for a scan
CONNECT_TIMEOUT = 60  # seconds for an association + dhcp


class WifiError(Exception):
    pass


class Network:
    __slots__ = ("ssid", "signal", "security", "in_use")

    def __init__(self, ssid, signal=0, security="", in_use=False):
        self.ssid = ssid
        self.signal = int(signal or 0)
        self.security = security or ""
        self.in_use = bool(in_use)

    @property
    def secured(self):
        return bool(self.security) and self.security.upper() not in ("", "--", "NONE")

    def value_text(self):
        """What the settings row shows on the right, e.g. "87%  WPA2"."""
        if self.in_use:
            return "%d%%  connected" % self.signal
        return "%d%%  %s" % (self.signal, self.security or "open")

    def __repr__(self):
        return "<%s %d%% %s%s>" % (self.ssid, self.signal, self.security,
                                   " in use" if self.in_use else "")


# --------------------------------------------------------------- module state

_lock = threading.Lock()
_cache = []
_version = 0
_last_error = ""


def _bump(networks=None, error=None):
    global _cache, _version, _last_error
    with _lock:
        if networks is not None:
            _cache = list(networks)
        if error is not None:
            _last_error = error
        _version += 1


def networks():
    """The last scan, strongest first (empty until something scans)."""
    with _lock:
        return list(_cache)


def version():
    """Bumped whenever the cache changes, so a UI can rebuild its rows."""
    with _lock:
        return _version


def last_error():
    with _lock:
        return _last_error


# ------------------------------------------------------------------- backends

def _run(argv, timeout=30):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise WifiError("%s is not installed" % argv[0])
    except subprocess.TimeoutExpired:
        raise WifiError("%s timed out" % argv[0])
    return done


def _split_terse(line):
    """nmcli -t escapes ':' and '\\' — split only on the real separators."""
    out, current, escaped = [], "", False
    for char in line:
        if escaped:
            current += char
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            out.append(current)
            current = ""
        else:
            current += char
    out.append(current)
    return out


def _nmcli():
    return shutil.which("nmcli")


def backend():
    if _nmcli():
        return "nmcli"
    if shutil.which("wpa_cli"):
        return "wpa_cli"
    return None


def available():
    return backend() is not None


def has_radio():
    """Is there a wireless interface at all? A VM usually has none."""
    try:
        names = [name for name in os.listdir("/sys/class/net") if name != "lo"]
    except OSError:
        return False
    for name in names:
        if name.startswith(("wlan", "wlp", "wlx", "wlo")):
            return True
        if os.path.exists("/sys/class/net/%s/wireless" % name) or \
                os.path.exists("/sys/class/net/%s/phy80211" % name):
            return True
    return False


def unavailable_reason():
    """Why there is nothing to pick from, in the order that matters."""
    if not has_radio():
        return "no Wi-Fi device on this machine"
    if not available():
        return "no NetworkManager or wpa_supplicant (install network-manager)"
    return ""


def _nm_running():
    done = _run(["nmcli", "-t", "-f", "RUNNING", "general"], timeout=10)
    return (done.stdout or "").strip().lower() == "running"


# --------------------------------------------------------------------- status

def _wifi_interface():
    iface = ""
    if _nmcli():
        done = _run(["nmcli", "-t", "-f", "DEVICE,TYPE", "device", "status"], 10)
        for line in (done.stdout or "").splitlines():
            parts = _split_terse(line)
            if len(parts) >= 2 and parts[1] == "wifi":
                iface = parts[0]
                if parts[0].startswith("wlan"):
                    break
    if not iface:
        for candidate in ("wlan0", "wlp0s20f3", "wlp1s0", "wlp2s0"):
            if os.path.exists("/sys/class/net/" + candidate):
                iface = candidate
                break
    return iface


def status():
    """One line for the settings row, e.g. "connected to Foo · 192.168.1.20"."""
    if not has_radio():
        return "no Wi-Fi device on this machine"
    if not available():
        return "no NetworkManager or wpa_supplicant (install network-manager)"
    try:
        if backend() == "nmcli":
            if not _nm_running():
                return "NetworkManager is not running"
            iface = _wifi_interface()
            done = _run(["nmcli", "-t", "-f", "DEVICE,STATE,CONNECTION",
                         "device", "status"], 10)
            for line in (done.stdout or "").splitlines():
                parts = _split_terse(line)
                if len(parts) >= 3 and parts[0] == iface:
                    if parts[1] != "connected":
                        return "not connected"
                    address = _ip4(iface)
                    return "connected to %s%s" % (
                        parts[2], (" · " + address) if address else "")
            return "no Wi-Fi device"
        done = _run(["wpa_cli", "status"], 10)
        fields = dict(
            line.split("=", 1) for line in (done.stdout or "").splitlines()
            if "=" in line)
        if fields.get("wpa_state") != "COMPLETED":
            return "not connected"
        return "connected to %s%s" % (
            fields.get("ssid", "?"),
            (" · " + fields["ip_address"]) if fields.get("ip_address") else "")
    except (WifiError, OSError, ValueError) as exc:
        return "unknown (%s)" % exc


def _ip4(iface):
    try:
        done = _run(["nmcli", "-t", "-f", "IP4.ADDRESS", "device", "show", iface], 10)
    except WifiError:
        return ""
    for line in (done.stdout or "").splitlines():
        if ":" in line:
            value = line.split(":", 1)[1]
            return value.split("/")[0]
    return ""


# --------------------------------------------------------------------- scanning

def scan(timeout=TIMEOUT):
    """Rescan and remember the result. Blocking — wrap in a Job for a UI."""
    if not available():
        _bump([], "no Wi-Fi tooling found")
        return []
    try:
        found = _scan_nmcli() if backend() == "nmcli" else _scan_wpa_cli()
    except WifiError as exc:
        _bump([], str(exc))
        return []
    best = {}
    for network in found:
        current = best.get(network.ssid)
        if current is None or network.signal > current.signal or \
                (network.in_use and not current.in_use):
            best[network.ssid] = network
    ordered = sorted(best.values(), key=lambda n: (not n.in_use, -n.signal))
    _bump(ordered, "")
    return ordered


def _scan_nmcli():
    done = _run(["nmcli", "--terse", "--fields", "IN-USE,SSID,SIGNAL,SECURITY",
                 "device", "wifi", "list", "--rescan", "yes"],
                timeout=TIMEOUT)
    if done.returncode != 0 and not (done.stdout or "").strip():
        raise WifiError((done.stderr or "nmcli failed").strip().splitlines()[-1])
    found = []
    for line in (done.stdout or "").splitlines():
        parts = _split_terse(line)
        if len(parts) < 4:
            continue
        in_use, ssid, signal, security = parts[0], parts[1], parts[2], parts[3]
        if not ssid.strip():
            continue
        found.append(Network(ssid, signal, security.strip(), in_use.strip() == "*"))
    return found


def _scan_wpa_cli():
    iface = _wifi_interface() or "wlan0"
    _run(["wpa_cli", "-i", iface, "scan"], timeout=TIMEOUT)
    time.sleep(4)                    # a scan takes a few seconds to fill
    done = _run(["wpa_cli", "-i", iface, "scan_results"], timeout=TIMEOUT)
    found = []
    for line in (done.stdout or "").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) < 5:
            continue
        _bssid, _freq, signal, flags, ssid = parts[:5]
        if not ssid.strip():
            continue
        security = "WPA2" if "WPA2" in flags else ("WPA" if "WPA" in flags else
                                                   ("" if "WEP" not in flags else "WEP"))
        found.append(Network(ssid, max(0, min(100, int(signal) + 100)), security))
    return found


# ------------------------------------------------------------------ connecting

def connect(ssid, password=None, timeout=CONNECT_TIMEOUT):
    """Join `ssid`; returns a message for the settings row."""
    if not available():
        return "no Wi-Fi tooling found"
    try:
        if backend() == "nmcli":
            return _connect_nmcli(ssid, password, timeout)
        return _connect_wpa_cli(ssid, password)
    except WifiError as exc:
        return "failed: %s" % exc


def _connect_nmcli(ssid, password, timeout):
    argv = ["nmcli", "--wait", str(int(timeout)), "device", "wifi", "connect",
            "--", ssid]
    if password:
        argv += ["password", password]
    done = _run(argv, timeout=timeout + 15)
    if done.returncode != 0:
        message = (done.stderr or done.stdout or "nmcli failed").strip()
        # nmcli prints a banner line first; the useful line is the last one.
        message = message.splitlines()[-1]
        if "authorized" in message.lower():
            message = ("not authorized — run musalla-admin with sudo, or add this "
                       "user to the netdev group")
        return "failed: %s" % message
    address = _ip4(_wifi_interface())
    return "connected to %s%s" % (ssid, (" (%s)" % address) if address else "")


def _connect_wpa_cli(ssid, password):
    iface = _wifi_interface() or "wlan0"

    def call(*args):
        done = _run(["wpa_cli", "-i", iface] + list(args), timeout=20)
        return (done.stdout or "").strip()

    network_id = call("add_network")
    if not network_id.isdigit():
        return "failed: could not add a network"
    call("set_network", network_id, "ssid", '"%s"' % ssid)
    if password:
        call("set_network", network_id, "psk", '"%s"' % password)
    else:
        call("set_network", network_id, "key_mgmt", "NONE")
    call("enable_network", network_id)
    call("select_network", network_id)
    call("save_config")
    call("reconfigure")
    for _ in range(20):
        time.sleep(1)
        if "ssid=%s" % ssid in call("status"):
            return "connected to %s" % ssid
    return "failed: %s did not associate" % ssid


def forget(ssid):
    if backend() != "nmcli":
        return "forgetting is only supported with NetworkManager"
    done = _run(["nmcli", "connection", "delete", ssid], timeout=25)
    if done.returncode != 0:
        return "failed: %s" % (done.stderr or "").strip().splitlines()[-1]
    return "forgot %s" % ssid


# ------------------------------------------------------------------- async job

class Job:
    """Run a blocking call off the render thread; poll `done` when convenient."""

    def __init__(self, fn, *args, **kwargs):
        self._done = False
        self._result = None
        self._error = None
        self.started = time.time()

        def work():
            try:
                self._result = fn(*args, **kwargs)
            except Exception as exc:            # keep the screen alive
                self._error = exc
            finally:
                self._done = True

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()

    @property
    def done(self):
        return self._done

    @property
    def error(self):
        return self._error

    @property
    def result(self):
        return self._result
