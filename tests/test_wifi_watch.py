import io
import json
from unittest.mock import Mock
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from device_dashboard import serve
from utils.wifi_watch import Signals, Watch, bssid, cached_aps, iw_kind


HOME = "00:11:22:33:44:55"
MESH = "00:11:22:33:44:66"


def ap(key=HOME, security="WPA2", active=True, ssid="Office"):
    return {"active":active,"ssid":ssid,"bssid":key,"security":security,
            "channel":"11","signal":"78"}


class WifiTests(unittest.TestCase):
    def test_nmcli_escapes(self):
        result = cached_aps(r"*:Shop\: A\\B:00\:11\:22\:33\:44\:55:WPA2 WPA3:6:88" + "\n" +
                            r":Shop\: A\\B:00\:11\:22\:33\:44\:66::1:42")
        self.assertEqual([a["ssid"] for a in result], [r"Shop: A\B"]*2)
        self.assertEqual(result[0]["bssid"], HOME)
        self.assertEqual(result[1]["security"], "Open")
        self.assertFalse(result[1]["active"])
        self.assertEqual(cached_aps("*:bad:???::0:0"), [])

    def test_watcher_limits_ssid(self):
        s = Signals()
        s.observe([ap(),ap(MESH, active=False, ssid="Other")],100)
        self.assertEqual(s.snapshot(100)["flags"],0)
        self.assertNotIn("Other", json.dumps(s.snapshot(100)))
        s.observe([ap(),ap(MESH,"Open",False)],110)
        s.observe([ap(),ap(MESH,"Open",False)],118)
        x = s.snapshot(118)
        self.assertEqual(len(x["alerts"]),1)
        self.assertEqual(x["alerts"][0]["severity"],"high")
        self.assertEqual(x["flags"],1)

    def test_matching_ssid_unfamiliar(self):
        s=Signals()
        s.observe([ap()],1)
        s.observe([ap(MESH)],2)
        self.assertEqual(s.snapshot(2)["alerts"][0]["code"],"NEW_ACCESS_POINT")
        self.assertEqual(s.snapshot(2)["baseline"]["bssid"],HOME)

    def test_mesh_and_downgrade(self):
        s=Signals([HOME,MESH])
        s.observe([ap(),ap(MESH,active=False)],1)
        s.observe([ap(MESH)],2)
        self.assertEqual(s.snapshot(2)["alerts"],[])
        s.observe([ap(MESH,"Open")],3)
        self.assertEqual(s.snapshot(3)["alerts"][0]["code"],"SECURITY_CHANGE")

    def test_untrusted_first_connection(self):
        s=Signals([HOME])
        s.observe([ap(MESH,"Open")],1)
        self.assertEqual(s.snapshot(1)["flags"],1)
        self.assertIsNone(s.snapshot(1)["baseline"]["security"])
        s.observe([ap(MESH,"Open"),ap(active=False)],2)
        self.assertEqual(s.snapshot(2)["baseline"]["security"],"WPA2")
        self.assertEqual(s.snapshot(2)["alerts"][0]["severity"],"high")

    def test_inactive_then_connected(self):
        s=Signals()
        s.observe([ap(active=False)],1)
        self.assertIsNone(s.snapshot(1)["baseline"])
        s.observe([ap()],2)
        s.observe([ap(MESH,ssid="Cafe")],3)
        self.assertEqual(s.snapshot(3)["flags"],0)
        self.assertIn("changed",s.snapshot(3)["status"]["cache"])
        s.unavailable("Unavailable")
        self.assertEqual(s.snapshot(4)["access_points"],[])

    def test_event_formats(self):
        for msg, kind in [
            ("wlan0 (phy #0): deauth 00:11:22:33:44:55 -> 00:11:22:33:44:66 reason 3: text", "deauth"),
            ("wlan0: unprotected disassoc", "disassoc"),
            ("wlan0: disconnected (by AP) reason: 4", "disconnect"),
            ("wlan0: disconnected (local request)", None),
            ("wlan1: deauth",None),("wlan00: deauth",None),("wlan0: connected",None),
        ]:
            self.assertEqual(iw_kind(msg,"wlan0"),kind)

    def test_burst_timing_and_expiry(self):
        s=Signals()
        for t in [1,31,61]:
            s.event("client","deauth",t)
        self.assertEqual(s.snapshot(61)["alerts"],[])
        for t in [62,63,64,65]:
            s.event("client","deauth",t)
        result=s.snapshot(65)
        self.assertEqual(len(result["alerts"]),1)
        self.assertEqual(result["alerts"][0]["code"],"CLIENT_DEAUTH")
        self.assertEqual(result["history"][-1],[65,1,0])
        self.assertEqual(sum(row[1] for row in s.snapshot(126)["history"]),0)

    def test_disconnects_are_separate(self):
        s=Signals()
        for t in range(3):
            s.event("client","disconnect",t)
        self.assertEqual(s.snapshot(4)["alerts"][0]["code"],"CLIENT_DISCONNECT")
        self.assertNotIn("client_deauth",s.snapshot(4)["totals"])

    def test_radio_independent(self):
        s=Signals(monitor="testmon",target=HOME)
        for _ in range(11):
            s.event("radio","deauth",100)
        s.event("client","deauth",100)
        self.assertFalse(s.snapshot(100)["alerts"])
        s.event("radio","deauth",100)
        self.assertEqual(s.snapshot(100)["history"][-1],[100,1,12])
        self.assertEqual(s.snapshot(100)["alerts"][0]["code"],"RADIO_DEAUTH")

    def test_address_validation(self):
        for key in ("00:00:00:00:00:00","ff:ff:ff:ff:ff:ff", HOME+" or wlan", "invalid"):
            with self.assertRaises(ValueError):
                bssid(key)

    @patch("utils.wifi_watch.shutil.which",return_value=None)
    def test_unavailable_sources(self, _):
        watch=Watch("wlan0")
        watch.start()
        watch.start()
        for worker in watch.workers:
            worker.join(1)
        r=watch.snapshot()
        self.assertIn("unavailable",r["status"]["cache"])
        self.assertIn("unavailable",r["status"]["client"])
        self.assertFalse(r["alerts"])
        watch.close()
        self.assertEqual(watch.snapshot(),{"enabled":False})

    @patch("utils.wifi_watch.shutil.which",return_value=None)
    def test_local_controls(self, _):
        watch=Watch("wlan0")
        with tempfile.TemporaryDirectory() as td, serve(Path(td),0,wifi=watch) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            url=f"http://127.0.0.1:{server.server_port}"
            headers={"X-Ghost-View":"1","Origin":url}
            def call(path, headers, data=None):
                with urlopen(Request(url+path,headers=headers,data=data),timeout=4) as r:
                    return r.read()
            try:
                for bad in ({"Origin":url},{"X-Ghost-View":"1"},dict(headers,Origin="https://other.invalid")):
                    with self.assertRaises(HTTPError) as e:
                        call("/api/wifi/start",bad,b"")
                    self.assertEqual(e.exception.code,403)
                for verb, expected in (("start",True),("stop",False)):
                    call("/api/wifi/"+verb,headers,b"")
                    self.assertEqual(json.loads(call("/api/usage",headers))["wifi"]["enabled"],expected)
            finally:
                server.shutdown()
                t.join()
                watch.close()


    @patch("utils.wifi_watch.subprocess.Popen")
    @patch("utils.wifi_watch.subprocess.run")
    @patch("utils.wifi_watch.shutil.which",side_effect=lambda x:"/usr/bin/"+x)
    def test_scoped_listener(self, which, run, popen):
        run.return_value = Mock(returncode=0,stdout=b"Interface testmon\n type monitor\n")
        child = popen.return_value
        child.stdout = io.BytesIO(b"0x000c\n"*12 + b"0x000a\n0x0008\n")
        watch = Watch("wlan0", monitor="testmon", target=HOME)
        state = Signals(monitor="testmon",target=HOME)
        watch.listen(state,threading.Event(),"radio")
        command=popen.call_args[0][0]
        self.assertIn("wlan addr3 "+HOME,command[command.index("-f")+1])
        self.assertEqual(state.totals["radio_deauth"],12)
        self.assertEqual(state.totals["radio_disassoc"],1)
        self.assertEqual(len(state.alerts),1)
        self.assertIn("stopped",state.status["radio"])
        self.assertFalse(watch.children)

    @patch("utils.wifi_watch.subprocess.Popen")
    @patch("utils.wifi_watch.subprocess.run")
    @patch("utils.wifi_watch.shutil.which",side_effect=lambda x:"/usr/bin/"+x)
    def test_no_monitor_reconfiguration(self, which, run, popen):
        run.return_value = Mock(returncode=0,stdout=b"Interface testmon\n type managed\n")
        state = Signals(monitor="testmon",target=HOME)
        Watch("wlan0").listen(state, threading.Event(), "radio")
        popen.assert_not_called()
        self.assertIn("not in monitor mode",state.status["radio"])
