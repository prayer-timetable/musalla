#!/usr/bin/env python3
"""Check the Wi-Fi settings: parsing, ordering, and the screen itself.

    python3 tools/verify_wifi.py

No radio is touched. `nmcli`/`wpa_cli` are replaced by recorded output, so the
parsing (escaped colons, duplicate BSSIDs, hidden SSIDs) and the flows — pick a
network, type a password, see the result — are tested anywhere.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))

import wifi  # noqa: E402
from config import Config  # noqa: E402
from settings_model import SettingsModel  # noqa: E402
from settings_panel import SettingsPanel  # noqa: E402
from themes import THEMES  # noqa: E402

FAILURES = []

NMCLI_LIST = """\
*:Mosque-Guest:100:WPA3
 :Mosque-5G:100:WPA3
 :Cafe\\:Guest:90:WPA2
 :Cafe\\:Guest:74:WPA2
 :Cafe Guest:62:
 :DIRECT-printer:85:WPA2
 ::42:WPA2
"""

NMCLI_STATUS = """\
wlan0:connected:Mosque-Guest
eth0:disconnected:
"""

NMCLI_IP = "IP4.ADDRESS[1]:192.168.8.163/24\nIP4.GATEWAY:192.168.8.1\n"

WPA_RESULTS = """\
Selected interface 'wlan0'
bssid / frequency / signal level / flags / ssid
00:11:22:33:44:55	2412	-42	[WPA2-PSK-CCMP][ESS]	Mosque
66:77:88:99:aa:bb	2437	-71	[ESS]	OpenNet
"""


class FakeRun:
    """Stand-in for wifi._run, keyed by the argv it is given."""

    def __init__(self, mapping):
        self.mapping = mapping
        self.calls = []

    def __call__(self, argv, timeout=30):
        self.calls.append(argv)
        joined = " ".join(argv)
        for needle, (code, out, err) in self.mapping.items():
            if needle in joined:
                return type("Done", (), {"returncode": code, "stdout": out,
                                         "stderr": err})()
        return type("Done", (), {"returncode": 0, "stdout": "", "stderr": ""})()


def check(label, ok, detail=""):
    print("%-56s %s%s" % (label, "OK" if ok else "FAIL",
                          ("   " + detail) if detail else ""))
    if not ok:
        FAILURES.append(label)


def fresh_cache():
    wifi._bump([], "")


def main():
    original_run = wifi._run
    original_nmcli = wifi._nmcli
    try:
        # ------------------------------------------------------------- parsing
        wifi._nmcli = lambda: "/usr/bin/nmcli"
        # Longest/most specific first: the fake matches on the argv text.
        wifi._run = FakeRun({"DEVICE,STATE,CONNECTION device status": (0, NMCLI_STATUS, ""),
                             "DEVICE,TYPE device status": (0, "wlan0:wifi\neth0:ethernet\n", ""),
                             "device wifi list": (0, NMCLI_LIST, ""),
                             "device show": (0, NMCLI_IP, ""),
                             "general": (0, "running\n", "")})
        fresh_cache()
        found = wifi.scan()
        by_ssid = {net.ssid: net for net in found}
        check("scan reads the list", len(found) == 5, str([n.ssid for n in found]))
        check("hidden networks are skipped", all(n.ssid.strip() for n in found))
        check("escaped colons survive", "Cafe:Guest" in by_ssid,
              str(list(by_ssid)))
        check("duplicate SSIDs collapse to the strongest",
              by_ssid["Cafe:Guest"].signal == 90,
              str(by_ssid.get("Cafe:Guest")))
        check("the connected network comes first", found[0].ssid == "Mosque-Guest",
              found[0].ssid)
        check("an open network is not secured",
              not by_ssid["Cafe Guest"].secured)
        check("WPA2 is secured", by_ssid["DIRECT-printer"].secured)
        check("the row text says signal and security",
              by_ssid["DIRECT-printer"].value_text() == "85%  WPA2",
              by_ssid["DIRECT-printer"].value_text())
        check("the connected row says so",
              by_ssid["Mosque-Guest"].value_text() == "100%  connected",
              by_ssid["Mosque-Guest"].value_text())

        # -------------------------------------------------------------- status
        check("this laptop reports its radio", wifi.has_radio())
        check("status names the network and address",
              wifi.status() == "connected to Mosque-Guest · 192.168.8.163",
              wifi.status())

        # ----------------------------------------------------------- connecting
        calls = []
        wifi._run = FakeRun({"device wifi connect": (0, "", "")})
        message = wifi.connect("Mosque", "hunter2")
        check("connect reports success", message.startswith("connected to Mosque"),
              message)
        check("connect sends the password to nmcli",
              any("hunter2" in " ".join(call) for call in wifi._run.calls))
        check("connect uses nmcli's connect verb",
              any("device wifi connect" in " ".join(c) for c in wifi._run.calls))

        wifi._run = FakeRun({"device wifi connect": (4, "",
                                                     "Error: Secrets were required, "
                                                     "but not provided.")})
        message = wifi.connect("Mosque", None)
        check("a wrong/absent password is reported",
              message.startswith("failed:") and "Secrets" in message, message)

        # ------------------------------------------------------- wpa_cli fallback
        wifi._nmcli = lambda: None
        wifi._run = FakeRun({"scan_results": (0, WPA_RESULTS, ""),
                             "wlan0 scan": (0, "OK\n", "")})
        if hasattr(wifi.time, "sleep"):
            original_sleep = wifi.time.sleep
            wifi.time.sleep = lambda _s: None
        fresh_cache()
        found = wifi.scan()
        check("wpa_cli scan is parsed", len(found) == 2, str(found))
        check("wpa_cli signal becomes a percentage",
              all(0 <= n.signal <= 100 for n in found), str(found))
        wifi.time.sleep = original_sleep
        wifi._nmcli = lambda: "/usr/bin/nmcli"

        # ------------------------------------------------- the settings section
        cfg = Config("/tmp/opencode/verify-wifi-config.json")
        cfg.prefs["city"] = "dublin"
        wifi._bump([wifi.Network("Mosque-Guest", 100, "WPA3", True),
                    wifi.Network("Cafe Guest", 62, ""),
                    wifi.Network("Mosque", 48, "WPA2")])
        model = SettingsModel(cfg)
        titles = [title for title, _fields in model.sections]
        check("there is a Wi-Fi section", titles[-1] == "Wi-Fi", str(titles))
        fields = model.sections[-1][1]
        labels = [field.label for field in fields]
        check("it lists the networks", "Mosque" in labels, str(labels))
        check("the strongest is listed first",
              labels.index("Mosque-Guest") < labels.index("Mosque"), str(labels))
        check("there is a scan row", "Scan for networks" in labels)
        check("the connection status is shown", "Connection" in labels)

        # ------------------------------------------------------ the panel screen
        theme = THEMES.for_locale(0, "english")
        panel = SettingsPanel(cfg, (1080, 1920), theme, "english")
        panel.model = model
        panel.rebuild()
        for _ in range(len(titles) - 1):
            panel.key("tab")
        check("Tab reaches the Wi-Fi section",
              panel.sel[0] == len(titles) - 1, str(panel.sel))
        image = panel.render()
        check("the Wi-Fi section renders", image.size == (1080, 1920))

        # Selecting a secured network asks for a password, and the row masks it.
        while not (panel.current().kind == "wifi" and panel.current().label == "Mosque"):
            panel.key("down")
        panel.key("enter")
        check("a secured network opens the password prompt",
              panel.editing is not None and panel.editing[0].label == "Mosque")
        for char in "abc":
            panel.key(char)
        check("the password is masked on the row",
              panel.value_of(panel.editing[0]) == "•••",
              panel.value_of(panel.editing[0]))
        panel.key("esc")
        check("Esc cancels without connecting", panel.editing is None)

        # Connecting runs off the render thread and the row reports the result.
        joined = {}

        def fake_connect(net, password=None):
            joined["ssid"], joined["password"] = net.ssid, password
            return "connected to %s" % net.ssid

        model.join_wifi = fake_connect
        panel.key("enter")
        panel.editing = (panel.current(), "hunter2")
        panel.key("enter")
        check("Enter starts a background connect", panel.connect_job is not None)
        for _ in range(100):
            if panel.connect_job is None:
                break
            panel.render()
            wifi.time.sleep(0.02)
        check("the background connect runs", joined.get("ssid") == "Mosque",
              str(joined))
        check("the password reaches the backend", joined.get("password") == "hunter2",
              str(joined.get("password")))
        check("the result is shown on the screen", "connected" in panel.notice,
              panel.notice)

        # ------------------------------------------------- no backend at all
        wifi._nmcli = lambda: None
        original_which = wifi.shutil.which
        original_radio = wifi.has_radio
        wifi.shutil.which = lambda name: None
        try:
            check("no tooling is detected", not wifi.available())
            # With a radio but no tooling: say what to install.
            wifi.has_radio = lambda: True
            model = SettingsModel(cfg)
            fields = model.sections[-1][1]
            check("a radio without tooling says what to install",
                  fields[0].get().startswith("no NetworkManager")
                  and "install" in fields[0].get(), fields[0].get())
            # With neither (a VM): say there is no radio, not "no tooling".
            wifi.has_radio = lambda: False
            model = SettingsModel(cfg)
            fields = model.sections[-1][1]
            check("a machine with no radio says so",
                  fields[0].get() == "no Wi-Fi device on this machine",
                  fields[0].get())
        finally:
            wifi.shutil.which = original_which
            wifi.has_radio = original_radio
    finally:
        wifi._run = original_run
        wifi._nmcli = original_nmcli

    print()
    if FAILURES:
        print("FAIL: %d case(s)" % len(FAILURES))
        return 1
    print("OK: Wi-Fi scanning, joining and the settings screen behave")
    return 0


if __name__ == "__main__":
    sys.exit(main())
