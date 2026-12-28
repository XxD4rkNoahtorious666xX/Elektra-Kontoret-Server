"""GUI smoke test: starts both window types, opens each page, saves settings.
Run on a desktop or with QT_QPA_PLATFORM=offscreen."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import tempfile
from pathlib import Path
from PySide6.QtWidgets import QApplication, QPushButton
from eks_config import ConfigStore
from Server import ServerWindow
from Client import ClientWindow

def main():
    app=QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        for cls,role in [(ServerWindow,"Server"),(ClientWindow,"Client")]:
            store=ConfigStore(role,Path(tmp),Path(tmp)/"missing.py")
            win=cls(store);win.resize(900,620);win.show();app.processEvents()
            assert set(win.buttons)==set(win.pages)
            assert all(chip.value for chip in win.chips.values())
            if role=="Server":
                assert not any(b.text()=="Konfigurer E-Link" for b in win.pages["E-Link"][0].findChildren(QPushButton))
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
                    assert "127.0.0.1" in win.chips["ip"].detail
                    assert str(cfg["serverPort"]) in win.chips["ip"].detail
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
