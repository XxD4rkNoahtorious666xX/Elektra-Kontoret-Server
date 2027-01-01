"""ECS UDP broadcast and E-Link set_output integration tests."""
import json
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import database
from eks_core import ServerCore
from eks_config import SERVER_DEFAULTS
from ELink_Manager import load_elink
from test_eks import MockLight, port

class BroadcastTests(unittest.TestCase):
    def test_udp_failure_does_not_block_elink(self):
        with tempfile.TemporaryDirectory() as tmp:
            core=ServerCore(SERVER_DEFAULTS,song_dir=tmp,audio_enabled=False)
            core.elink=Mock()
            with patch("eks_core.socket.socket",side_effect=OSError("test")):
                core.broadcast("Takeover",1)
                core.broadcast("Takeover",0)
                core.broadcast("",1)
            self.assertEqual(core.elink.broadcast_output.call_count,2)
            core.elink.broadcast_output.assert_called_with("Takeover",0)
            self.assertEqual(core.broadcasts,set())

    def test_multiple_peers_udp_and_late_connection(self):
        from elink import JSONLinesDecoder
        ELink=load_elink()
        peers=[]
        old_db=database.DATA_DIR
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp:
            database.DATA_DIR=Path(tmp)/"db"
            udp.bind(("127.0.0.1",0));udp.settimeout(2)
            search=port(socket.SOCK_DGRAM)
            core=ServerCore(dict(SERVER_DEFAULTS,legacy_tcp_enabled=False,
                elink_enabled=True,elink_tcp_port=port(),elink_udp_port=search,
                elink_broadcast_ip="127.255.255.255",elink_token="private-server-token",
                elink_output_token="separate-output-token",broadcast_ip="127.0.0.1",
                broadcast_port=udp.getsockname()[1]),song_dir=Path(tmp)/"songs",
                light_factory=MockLight,audio_enabled=False)
            def peer(name):
                node=ELink(name,network_broadcast_ip="127.255.255.255",connect_port=port(),search_port=search)
                peers.append(node)
                node.add_connection("EKS-Server")
                self.assertTrue(node.start())
                return node
            def wait_for_peers(count):
                end=time.monotonic()+12
                while time.monotonic()<end:
                    if len(core.elink.connections())==count and len(core.elink.sessions)==count:return
                    time.sleep(.05)
                self.fail("E-Link peers did not connect")
            def output(node,value):
                decoder=JSONLinesDecoder()
                end=time.monotonic()+5
                while time.monotonic()<end:
                    event=node.receive_event(timeout=.2)
                    if event and event.kind=="data":
                        for payload in decoder.feed(event.data):
                            if payload.get("args")==["Takeover",value]:
                                self.assertIs(payload["args"][1],value)
                                self.assertEqual(payload["command"],"set_output")
                                self.assertEqual(payload["token"],"separate-output-token")
                                self.assertTrue(node.send("EKS-Server",json.dumps(dict(request_id=payload["request_id"],success=True,result=True)).encode()+b"\n",session=event.session))
                                return
                self.fail("Missing set_output")
            try:
                core.start()
                self.assertTrue(core.elink.running)
                a=peer("ESP-A");b=peer("ESP-B")
                wait_for_peers(2)
                core.broadcast("Takeover",1)
                self.assertEqual(json.loads(udp.recv(4096)),["Takeover",1])
                for node in (a,b):output(node,True)
                end=time.monotonic()+3
                while time.monotonic()<end:
                    stats=core.snapshot()["peer_traffic"]
                    if all(stats.get(p,{}).get("rx",0)>0 and stats.get(p,{}).get("tx",0)>0 for p in ("ESP-A","ESP-B")):break
                    time.sleep(.05)
                for p in ("ESP-A","ESP-B"):
                    self.assertGreater(stats[p]["tx"],0)
                    self.assertGreater(stats[p]["rx"],0)
                    self.assertGreater(stats[p]["rx_at"],0)
                self.assertNotIn("peer_traffic",core.dispatch("get_status",[]))
                c=peer("ESP-C")
                wait_for_peers(3);output(c,True)
                # No answer to the ESP's acknowledgement.
                event=a.receive_event(timeout=.5)
                self.assertFalse(event and event.kind=="data")
                core.broadcast("Takeover",0)
                self.assertEqual(json.loads(udp.recv(4096)),["Takeover",0])
                for node in (a,b,c):output(node,False)
            finally:
                for node in peers:node.stop()
                core.stop()
                database.DATA_DIR=old_db

if __name__=="__main__":unittest.main()
