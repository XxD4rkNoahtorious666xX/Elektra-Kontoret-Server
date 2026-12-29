"""Regresjonstester uten fysisk lysutstyr, kortleser eller lydavspilling."""
import json, os, socket, sqlite3, tempfile, threading, unittest
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import Future
import database
from eks_config import ConfigStore, SERVER_DEFAULTS, CLIENT_DEFAULTS, validate
from eks_core import ServerCore
from eks_protocol import TcpClient, LinkClient, encode, recv_reply
from ELink_Manager import load_elink

def port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET,kind) as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]

class MockLight:
    def __init__(self,*_):
        self.ws=None; self.phase="Av"; self.latency_ms=None; self.last_error=""
        self.closed=threading.Event(); self.thread=threading.Thread(target=self.closed.wait,daemon=True)
    def start(self): self.thread.start()
    def submit(self,kind,*args):
        f=Future()
        if kind=="close": self.closed.set()
        f.set_result(True)
        return f

class TestEKS(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.old_db=database.DATA_DIR; database.DATA_DIR=self.root/"Server"
        self.core=None
    def tearDown(self):
        if self.core: self.core.stop()
        database.DATA_DIR=self.old_db
        self.tmp.cleanup()
    def start(self,**extra):
        cfg=dict(SERVER_DEFAULTS,serverPort=port(),bind_host="127.0.0.1",**extra)
        self.core=ServerCore(cfg,song_dir=self.root/"songs",light_factory=MockLight,audio_enabled=False)
        self.core.start()
        return TcpClient("127.0.0.1",cfg["serverPort"])
    def test_config(self):
        old=self.root/"config.py"
        old.write_text("serverPort=12345\nQLC_port=7700\nLIGHT_SYSTEM='ELC'\nraise RuntimeError('must not execute')\n")
        store=ConfigStore("Server",self.root,old)
        cfg=store.load()
        self.assertEqual(cfg["serverPort"],12345)
        self.assertEqual(cfg["QLC_OSC_input_port"],7700)
        self.assertEqual(cfg["LIGHT_SYSTEM"],"ELC+")
        self.assertTrue(old.exists())
        cfg["serverPort"]=12346; store.save(cfg)
        self.assertEqual(ConfigStore("Server",self.root,old).load()["serverPort"],12346)
        self.assertTrue((store.folder/"config.backup.json").exists())
        with self.assertRaises(ValueError): validate(dict(cfg,serverPort=0),"Server")
    def test_database_migration(self):
        database.DATA_DIR.mkdir()
        with sqlite3.connect(database.DATA_DIR/"min_database.db") as c:
            c.execute("CREATE TABLE kort(id INTEGER PRIMARY KEY,KortID TEXT,KortNavn TEXT,Sang TEXT,Start BOOL,volum REAL,Stopp_spotify BOOL,Scene TEXT)")
            c.execute("INSERT INTO kort VALUES(1,'a','navn','test',1,1,0,'')")
        database.Make_a_table("min_database.db")
        self.assertEqual(database.Hent_tabell("min_database.db")[0][-1],"")
        database.save_card("min_database.db","a","navn","test",1,.5,0,"","")
        self.assertEqual(database.Hent_tabell("min_database.db")[0][5],.5)
    def test_tcp(self):
        client=self.start()
        self.assertEqual(client.request("get_lydklipp",[]),[])
        self.assertTrue(client.request("get_status",[])["running"])
        with socket.create_connection((client.host,client.port)) as s:
            for chunk in (b'["get_',b'lydklipp",',b'[]]'): s.sendall(chunk)
            s.shutdown(socket.SHUT_WR)
            self.assertEqual(recv_reply(s),[])
        client.request("save_card",["min_database.db","abc","kort","test",True,"0.8",False,"",""])
        rows=client.request("get_database",["min_database.db"])
        self.assertEqual(rows[0],"OK"); self.assertEqual(rows[1][0][1],"abc")
        client.request("delete_card",["min_database.db","abc",""])
        self.assertEqual(client.request("get_database",[]),["OK",[]])
        with self.assertRaises(RuntimeError): client.request("spill_sang",["../bad",True,1,False,"",""])
    def test_upload(self):
        client=self.start(godta_MP3=True)
        self.assertEqual(self.core.upload_seconds(),0)
        with self.assertRaises(PermissionError):self.core.receive_mp3(None,["x.mp3",1],b"x")
        self.core.set_upload_enabled(True)
        self.assertTrue(299<=self.core.upload_seconds()<=300)
        path=self.root/"test.mp3"; path.write_bytes(b"test fixture not audio")
        client.upload(path)
        self.assertEqual((self.core.song_dir/"M_test.mp3").read_bytes(),path.read_bytes())
        with socket.create_connection((client.host,client.port)) as s:
            s.sendall(encode(["save_mp3",["short.mp3",100]]).ljust(1024,b" ")+b"bad")
            s.shutdown(socket.SHUT_WR)
            with self.assertRaises(RuntimeError):recv_reply(s)
        self.assertFalse((self.core.song_dir/"M_short.mp3").exists())
        self.assertFalse(list(self.core.song_dir.glob(".upload-*")))
        self.core.set_upload_enabled(False)
        self.assertEqual(self.core.upload_seconds(),0)
        self.core.set_upload_enabled(True)
        self.core.upload_until-=301
        self.assertEqual(client.request("get_status",[])["mp3_seconds"],0)
        with self.assertRaises(PermissionError):self.core.receive_mp3(None,["x.mp3",1],b"x")
        self.assertFalse((self.core.song_dir/"M_x.mp3").exists())
        self.core.set_upload_enabled(True)
        self.core.stop()
        self.assertEqual(self.core.upload_seconds(),0)
        self.core=None

    def test_migration(self):
        store=ConfigStore("Server",self.root)
        store.folder.mkdir()
        store.path.write_text(json.dumps(dict(elink_enabled=True,elink_id="Existing",
            elink_devices={},ELC_NAME_MAP={"x":"y"},godta_MP3=True)))
        cfg=store.load()
        self.assertFalse(cfg["elink_enabled"])
        self.assertEqual(cfg["elink_id"],"Existing")
        for obsolete in ["elink_devices","ELC_NAME_MAP","godta_MP3"]:
            self.assertNotIn(obsolete,cfg)
        store.save(dict(cfg,elink_enabled=True))
        self.assertTrue(store.load()["elink_enabled"])

    def test_elink_binary_upload_without_legacy_tcp(self):
        import time
        from elink import JSONLinesDecoder
        udp=port(socket.SOCK_DGRAM)
        self.start(legacy_tcp_enabled=False,elink_enabled=True,elink_tcp_port=port(),
                   elink_udp_port=udp,elink_broadcast_ip="127.255.255.255",elink_token="test-secret-123456")
        self.assertTrue(self.core.state["elink"],self.core.state["elink_error"])
        client=LinkClient(dict(CLIENT_DEFAULTS,elink_id="EKS-Binary-Test",elink_tcp_port=port(),
                              elink_udp_port=udp,elink_broadcast_ip="127.255.255.255",elink_token="test-secret-123456"))
        try:
            self.assertFalse(client.request("get_status",[])["tcp"])
            path=self.root/"binary.mp3"; path.write_bytes(bytes(range(256))*12000)
            with self.assertRaisesRegex(RuntimeError,"stengt"):client.upload(path)
            self.core.set_upload_enabled(True)
            client.token="bad"
            with self.assertRaisesRegex(RuntimeError,"Ingen tilgang"):client.upload(path)
            client.token="test-secret-123456"
            progress=[]
            client.upload(path,progress.append)
            self.assertEqual(progress[-1],100)
            self.assertEqual((self.core.song_dir/"M_binary.mp3").read_bytes(),path.read_bytes())
            self.assertEqual(client.request("get_lydklipp",[]),["M_binary"])
            session=client._session()
            # Split one JSON line and coalesce another into the same TCP stream.
            first=encode(dict(request_id="one",command="get_status",args=[],token="test-secret-123456"))+b"\n"
            second=encode(dict(request_id="two",command="get_lydklipp",args=[],token="test-secret-123456"))+b"\n"
            client._send(session,first[:12],time.monotonic()+2)
            client._send(session,first[12:]+second,time.monotonic()+2)
            decoder=JSONLinesDecoder(); replies={}
            end=time.monotonic()+5
            while len(replies)<2 and time.monotonic()<end:
                event=client.link.receive_event(timeout=.2)
                if event and event.kind=="data" and event.session==session:
                    for reply in decoder.feed(event.data):replies[reply["request_id"]]=reply
            self.assertEqual(set(replies),{"one","two"})
            # Partially uploaded file must disappear on disconnect.
            client._header(session,"save_mp3",["partial.mp3",5000],"partial",time.monotonic()+2)
            self.assertEqual(client._reply(session,"partial",JSONLinesDecoder(),time.monotonic()+5)["phase"],"ready")
            client._send(session,b"\x00\n\xff",time.monotonic()+2)
            client.close()
            end=time.monotonic()+5
            while list(self.core.song_dir.glob(".upload-*")) and time.monotonic()<end:time.sleep(.05)
            self.assertFalse(list(self.core.song_dir.glob(".upload-*")))
            self.assertFalse((self.core.song_dir/"M_partial.mp3").exists())
        finally:client.close()

    def test_elink_open(self):
        self.link_test("")

    def test_elink_token(self):
        self.link_test("test-token-123456789")

    def link_test(self,token):
        try:load_elink()
        except RuntimeError:self.skipTest("E-Link native ikke installert")
        udp=port(socket.SOCK_DGRAM)
        tcp=self.start(elink_enabled=True,elink_tcp_port=port(),elink_udp_port=udp,
                   elink_broadcast_ip="127.255.255.255",elink_token=token,godta_knapp=False,godta_kort=False)
        self.assertTrue(self.core.state["elink"],self.core.state["elink_error"])
        cfg=dict(CLIENT_DEFAULTS,elink_id="EKS-Test",elink_tcp_port=port(),elink_udp_port=udp,elink_broadcast_ip="127.255.255.255",elink_token=token)
        client=LinkClient(cfg)
        try:
            self.assertTrue(client.request("get_status",[])["running"])
            self.assertEqual(client.request("get_lydklipp",[]),[])
            self.assertEqual(client.request("get_database",[]),[])
            database.save_card("min_database.db","abc","knapp","test",1,.5,0,"","")
            self.core.queue_song=lambda args:1
            for transport in (client,tcp):
                status=transport.request("get_status",[])
                self.assertFalse(status["godta_knapp"])
                self.assertFalse(status["godta_kort"])
                self.assertEqual(transport.request("spill_sang",["test",True,1,False,"",""]),2)
                self.assertEqual(transport.request("spill_sang_fra_kort",["abc"]),[False,None])
            self.core.set_remote_controls(True,True)
            for transport in (client,tcp):
                self.assertEqual(transport.request("spill_sang",["test",True,1,False,"",""]),1)
                self.assertEqual(transport.request("spill_sang_fra_kort",["abc"]),[True,1])
            with self.assertRaises(RuntimeError):client.request("invalid",[])
            if token:
                client.token="wrong-token-123456789"
                with self.assertRaises(RuntimeError):client.request("get_status",[])
        finally:client.close()

if __name__=="__main__":unittest.main(verbosity=2)
