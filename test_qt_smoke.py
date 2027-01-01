"""GUI smoke test: starts the server window, opens each page, saves settings.
Run on a desktop or with QT_QPA_PLATFORM=offscreen."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import tempfile
from pathlib import Path
from PySide6.QtWidgets import QApplication, QPushButton
from eks_config import ConfigStore
from Server import ServerWindow
def main():
    app=QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        for cls,role in [(ServerWindow,"Server")]:
            store=ConfigStore(role,Path(tmp),Path(tmp)/"missing.py")
            win=cls(store);win.resize(900,620);win.show();app.processEvents()
            assert set(win.buttons)==set(win.pages)
            assert all(chip.value for chip in win.chips.values())
            if role=="Server":
                assert not any(b.text()=="Konfigurer E-Link" for b in win.pages["E-Link"][0].findChildren(QPushButton))
                win.show_page("E-Link")
                app.processEvents()
                assert win.link_id.text()==store.data["elink_id"]
                assert win.link_search_port.text()==str(store.data["elink_udp_port"])
                assert win.link_info.text()=="E-Link deaktivert"
                assert win.peer_empty.isVisible() and not win.peers.isVisible()
                assert win.peer_group.title()=="Tilkoblede enheter (0)"
                copy_button=next(b for b in win.pages["E-Link"][0].findChildren(QPushButton) if b.text()=="Kopier ID")
                copy_button.click()
                assert app.clipboard().text()==win.link_id.text()
                win.message_timer.stop();win.restore_status()
                # Simulate live peer list without physical ESP or a second socket.
                cfg=dict(store.data,elink_id="ECS-Test",elink_udp_port=25123,
                         elink_enabled=True,elink_token="test-only-token-123")
                win.refresh_elink_page(dict(elink=True,elink_error="",running=True,peers=["ESP32-Test"]),cfg)
                app.processEvents()
                assert win.link_id.text()=="ECS-Test"
                assert win.link_search_port.text()=="25123"
                assert win.link_info.text()=="E-Link aktiv"
                assert win.link_token_hint.isVisible()
                assert win.peer_group.title()=="Tilkoblede enheter (1)"
                assert win.peers.isVisible() and not win.peer_empty.isVisible()
                assert win.peers.item(0).text()=="ESP32-Test"
                win.refresh_elink_page(dict(elink=False,elink_error="Testfeil",running=True,peers=[]),cfg)
                assert win.link_error.text()=="Testfeil" and win.link_error.isVisible()
                assert win.peers.count()==0 and win.peer_empty.isVisible()
                win.refresh()
                win.open_settings("E-Link")
                assert win.settings.tabs.tabText(win.settings.tabs.currentIndex())=="E-Link"
                from test_eks import MockLight,port
                from eks_core import ServerCore
                import database
                original=database.DATA_DIR
                database.DATA_DIR=Path(tmp)/"db"
                try:
                    cfg=dict(store.data,bind_host="127.0.0.1",serverPort=port())
                    win.core=ServerCore(cfg,song_dir=Path(tmp)/"songs",light_factory=MockLight,audio_enabled=False)
                    win.core.start()
                    win.refresh()
                    assert set(win.chips)=={"server","tcp","link","light","audio","mix"}
                    assert "Server aktiv" in win.chips["server"].value
                    assert "127.0.0.1" in win.chips["server"].value
                    assert "127.0.0.1" in win.chips["server"].detail
                    assert not hasattr(win,"tcp_status")
                    assert not hasattr(win,"audio_status")
                    win.show_page("Oversikt")
                    app.processEvents()
                    assert win.song_status.isVisible()
                    assert win.broadcasts.isVisible()
                    assert win.recent.isVisible()
                    win.core.update(song="Test",playing=True,audio=True,elapsed=5,duration=20,spotify_paused=True)
                    win.core.broadcasts.add("Takeover")
                    win.refresh()
                    assert win.song_status.text()=="Test"
                    assert not hasattr(win,"progress")
                    assert .25 <= win.waveform.fraction() <= .27
                    assert win.waveform.duration==20
                    assert win.spotify.text()=="Pauset"
                    assert "Takeover" in win.broadcasts.text()
                    assert win.chips["audio"].value=="Lyd · Spiller"
                    win.core.update(song=None,playing=False,audio=False,elapsed=0,duration=0,spotify_paused=False)
                    win.core.broadcasts.clear()
                    win.refresh()
                    assert str(cfg["serverPort"]) in win.chips["server"].detail
                    win.open_settings("Generelt")
                    app.processEvents()
                    assert win.settings.upload_open.isVisible()
                    assert win.settings.fields["godta_kort"].isVisible()
                    win.settings.fields["godta_knapp"].setChecked(False)
                    win.settings.save()
                    assert not win.core.dispatch("get_status",[])["godta_knapp"]
                    assert not hasattr(win,"link_log")
                    win.settings.upload_open.click()
                    app.processEvents()
                    assert "MP3 · " in win.settings.upload_state.text()
                    assert win.core.upload_seconds() in (299,300)
                    win.settings.upload_close.click()
                    assert win.core.upload_seconds()==0
                    win.settings.upload_open.click()
                    win.core.upload_until-=301
                    win.refresh()
                    assert win.settings.upload_state.text()=="Stengt"
                    assert not win.settings.upload_close.isEnabled()
                finally:
                    if win.core:win.core.stop()
                    win.core=None
                    database.DATA_DIR=original
            for name in win.pages:
                win.buttons[name].click();app.processEvents()
                assert win.stack.currentWidget()==win.pages[name][0]
                assert win.buttons[name].height()==37
                assert sum(b.isChecked() for b in win.buttons.values())==1
            win.settings.save();app.processEvents()
            assert store.path.exists(),role
            win.close();app.processEvents()
            print(role,"OK")
if __name__=="__main__":main()
