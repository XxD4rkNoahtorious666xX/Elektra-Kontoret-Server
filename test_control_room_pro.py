"""Control Room Pro UI and local stream telemetry regression."""
import unittest,time,tempfile
from pathlib import Path
from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout
from PySide6.QtTest import QTest
from eks_ui import card,group
from eks_fx import PageEntrance,panel_active
from eks_network_map import NetworkMap
from eks_config import ConfigStore
from Server import ServerWindow
from ELink_Manager import ELinkManager

class ProTests(unittest.TestCase):
    def app(self):return QApplication.instance() or QApplication([])
    def test_traffic_session_isolation(self):
        class Dummy:
            def __init__(self,*a,**kw):pass
        mgr=ELinkManager(device_id="ECS",tcp_port=15000,udp_port=25001,broadcast_ip="127.0.0.1",dispatch=None,log=lambda _:None,link_factory=Dummy)
        mgr.traffic["ESP"]={"session":2,"rx":0,"tx":0,"rx_at":0.,"tx_at":0.}
        mgr._traffic("ESP",1,"tx",100)
        mgr._traffic("ESP",2,"tx",15);mgr._traffic("ESP",2,"rx",7)
        snapshot=mgr.traffic_snapshot(["ESP"])
        self.assertEqual(snapshot["ESP"]["tx"],15)
        self.assertEqual(snapshot["ESP"]["rx"],7)
        snapshot["ESP"]["tx"]=99
        self.assertEqual(mgr.traffic_snapshot(["ESP"])["ESP"]["tx"],15)
        mgr._drop("ESP",1);self.assertIn("ESP",mgr.traffic_snapshot(["ESP"]))
        mgr._drop("ESP",2);self.assertEqual(mgr.traffic_snapshot(["ESP"]),{})
    def test_map_visibility_and_paging(self):
        app=self.app();map=NetworkMap();map.resize(850,200);map.show()
        peers=[f"ESP{i}" for i in range(11)]
        map.set_network("ECS",True,peers,{"ESP0":dict(tx=13,rx=4,tx_at=time.monotonic(),rx_at=time.monotonic())})
        QTest.qWait(30);self.assertEqual(map.page_count(),2);self.assertTrue(map.timer.isActive())
        map.set_page(1);self.assertEqual(len(map.visible_peers()),3);self.assertFalse(map.timer.isActive())
        map.set_page(0);self.assertTrue(map.timer.isActive())
        map.hide();self.assertFalse(map.timer.isActive())
        map.set_network("ECS",False,peers,{})
        self.assertEqual(map.peers,());self.assertEqual(map.page,0);map.close()
    def test_stagger_and_panel_effects(self):
        app=self.app();w=QWidget();layout=QVBoxLayout(w)
        panel,_=card("A");other,_=group("B");layout.addWidget(panel);layout.addWidget(other)
        w.show();app.processEvents();effect=panel.control_room_fx
        panel_active(panel,True);self.assertTrue(effect.active);self.assertTrue(effect.timer.isActive())
        entrance=PageEntrance(w);entrance.start(layout)
        self.assertEqual(len(entrance.effects),2)
        self.assertLess(panel.graphicsEffect().opacity(),1)
        entrance.stop();self.assertIsNone(panel.graphicsEffect())
        entrance.start(layout);QTest.qWait(350)
        self.assertIsNone(other.graphicsEffect());self.assertIsNone(entrance.sequence)
        w.hide();self.assertFalse(effect.timer.isActive());w.close()
    def test_takeover_and_navigation(self):
        app=self.app()
        from eks_core import ServerCore
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            win=ServerWindow(ConfigStore("Server",root,root/"missing.py"))
            win.timer.stop();win.catalog_timer.stop();win.show();app.processEvents()
            core=ServerCore(win.cfg,song_dir=root/"songs",audio_enabled=False)
            win.core=core;core.update(running=True);core.broadcasts.add("Takeover");win.refresh()
            self.assertFalse(hasattr(win,"takeover_banner"));self.assertFalse(win.playback_panel.control_room_fx.active)
            self.assertFalse(win.broadcast_panel.control_room_fx.active)
            self.assertEqual(win.chips["mix"].value,"Takeover aktiv")
            win.show_page("E-Link");win.show_page("Database");win.show_page("Oversikt");QTest.qWait(600)
            self.assertIsNone(win.entrance.sequence)
            core.broadcasts.clear();win.refresh();self.assertEqual(win.chips["mix"].value,"Takeover av")
            self.assertFalse(win.playback_panel.control_room_fx.active)
            win.core=None;win.close()

if __name__=="__main__":unittest.main()
