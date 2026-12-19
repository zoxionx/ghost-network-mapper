import json
import os
import socket
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen, Request

from device_dashboard import serve
from utils.inventory import Inventory, summarize, extract_ports
from utils.usage import Usage, counters, default_interface


def ip_header(src, dst, length=80):
    return struct.pack("!BBHHHBBH4s4s",0x45,0,length,0,0,64,6,0,socket.inet_aton(src),socket.inet_aton(dst))


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.counts = (1000,2000,10,20,0,0,0,0)
        self.usage = Usage("test0", lambda: {"test0": self.counts})
        self.hosts = [{"ip":"192.0.2.3","mac":"02:11:22:33:44:55","hostname":"Galaxy-A54",
                       "ports":[{"port":80,"state":"open","service":"http"},
                                {"port":53,"protocol":"udp","state":"open|filtered","service":"dns"},
                                {"port":81,"state":"closed"},{"port":443,"state":"filtered"}]}]
        self.scope = "192.0.2.0/24"

    def save(self, n, hosts, network=None):
        p = self.root / ("scan_report_%d.json" % n)
        p.write_text(json.dumps({"scan_info":{"network":network or self.scope,"timestamp":str(n)},"hosts":hosts}))
        os.utime(p, (n,n))
        return p

    def test_port_states(self):
        s = summarize({"hosts": self.hosts}, {})
        self.assertEqual(s["open"],1)
        self.assertEqual(s["devices"][0]["ports"],[{"port":80,"protocol":"tcp","service":"http"}])
        self.assertEqual(s["devices"][0]["states"]["closed"],1)
        self.assertEqual(extract_ports({"port_check":"failed","ports":[]},{})[0],"Failed")
        self.assertEqual(extract_ports({"ports":[]},{})[0],"No results")
        self.assertEqual(extract_ports({}, {})[0],"Not checked")
        self.assertIsNone(summarize({"hosts":[{}]}, {})["open"])
        self.assertEqual(summarize({"hosts":[{"ports":[],"port_check":"completed"}]}, {})["open"],0)

    def test_dupes_and_unexpected_ports(self):
        ports = [{"state":"open","port":"80"},{"state":"open","port":80},{"port":"?"},
                 {"state":"open","port":"65536"},None,{"port":80,"state":"open","protocol":"udp"}]
        self.assertEqual(len(extract_ports({"ports":ports}, {})[1]),2)
        self.assertEqual(extract_ports({"ports":ports},{"port_scan_enabled":False})[0],"Not checked")

    def test_history_refresh(self):
        view = Inventory(self.root)
        self.assertIsNone(view.get()["scan"])
        self.save(1,self.hosts)
        self.save(2,[], "198.51.100.0/24")
        self.save(3,[])
        self.assertEqual([h["count"] for h in view.get()["history"]],[1,0])
        self.assertIs(view.get(),view.get())
        self.save(4,self.hosts)
        self.assertEqual(view.get()["scan"]["open"],1)

    def test_live_session(self):
        u = self.usage
        u.sample(0,0)
        self.assertEqual(u.snapshot()["history"],[])
        self.counts=(1300,2200,12,21,3,4,1,0)
        u.sample(2,2)
        r=u.snapshot()
        self.assertEqual(r["history"],[[2,1200,800]])
        self.assertEqual(r["totals"]["rx"],300)
        self.assertEqual(r["totals"]["tx_errors"],4)
        self.counts=(0,)*8
        u.sample(3,3)
        self.assertEqual(u.snapshot()["resets"],1)
        self.assertEqual(u.snapshot()["history"],[])
        u.reader=lambda:{}
        u.sample(4,4)
        self.assertTrue(u.snapshot()["error"])

    def test_interface_selection_and_parse(self):
        f=self.root/"dev"
        f.write_text("headers\nheaders\n wlan0: 1 2 3 4 0 0 0 0 5 6 7 8 0 0 0 0\n")
        self.assertEqual(counters(f)["wlan0"],(1,5,2,6,3,7,4,8))
        f.write_text("header\nwlan0 00000000 abc 0003 0 0 600 00000000\n")
        self.assertEqual(default_interface(["lo","eth0","wlan0"],f),"wlan0")

    def test_device_counter_scope(self):
        u=self.usage
        u.device_status="observing"
        u.set_hosts(self.hosts,self.scope)
        self.assertEqual(u.snapshot()["devices"],{})
        u.sample(0,0)
        u.record(ip_header("192.0.2.3","203.0.113.2"),80,1)
        u.record(ip_header("203.0.113.2","192.0.2.3",120),120,1)
        u.record(ip_header("192.0.2.5","192.0.2.6"),80,1)
        u.record(ip_header("192.0.2.3","203.0.113.2"),20,1)
        u.sample(1,1)
        u.set_hosts(self.hosts,self.scope)
        r=u.snapshot()
        self.assertEqual(r["devices"]["192.0.2.3"]["history"],[[1,960,640]])
        self.assertNotIn("203.0.113.2",json.dumps(r))
        self.assertNotIn("192.0.2.5",json.dumps(r))
        u.set_hosts([dict(self.hosts[0],mac="02:aa:bb:cc:dd:ee")],self.scope)
        self.assertEqual(u.snapshot()["devices"],{})

    def test_api(self):
        self.save(1,self.hosts)
        with serve(self.root,0,self.usage) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            url="http://127.0.0.1:%d" % server.server_port
            try:
                for path in ["/","/app.js","/style.css"]:
                    with urlopen(url+path,timeout=3) as res:
                        self.assertTrue(res.read())
                for path in ["/api/usage","/api/inventory"]:
                    with self.assertRaises(HTTPError) as ctx:
                        urlopen(url+path,timeout=3)
                    self.assertEqual(ctx.exception.code,403)
                    with urlopen(Request(url+path,headers={"X-Ghost-View":"1"}),timeout=3) as res:
                        data=json.load(res)
                        self.assertEqual(res.getheader("Cache-Control"),"no-store")
                        if path.endswith("inventory"):
                            self.assertEqual(data["scan"]["open"],1)
                        else:
                            self.assertEqual(data["device_status"],"off")
                for key,val in [("Host","other.invalid"),("Origin","https://other.invalid")]:
                    with self.assertRaises(HTTPError) as ctx:
                        urlopen(Request(url+"/api/usage", headers={key:val,"X-Ghost-View":"1"}),timeout=3)
                    self.assertEqual(ctx.exception.code,403)
            finally:
                server.shutdown()
                worker.join()
