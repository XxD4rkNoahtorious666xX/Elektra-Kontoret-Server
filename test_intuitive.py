"""Regresjonstester for operatørgrensesnitt. Ingen fysisk hardware."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import tempfile
import time
import unittest
from pathlib import Path
from concurrent.futures import Future
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLineEdit
from PySide6.QtCore import Qt
from Server import ServerWindow
from eks_config import ConfigStore, SERVER_DEFAULTS, validate
from eks_core import ServerCore
import database
from test_eks import MockLight, port

class IntuitiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.previous_db=database.DATA_DIR
        database.DATA_DIR=self.root/"db"
        self.core=None
    def tearDown(self):
        if self.core:self.core.stop()
        database.DATA_DIR=self.previous_db
        self.tmp.cleanup()
    def start(self,**extra):
        cfg=dict(SERVER_DEFAULTS,legacy_tcp_enabled=False)
        cfg.update(extra)
        self.core=ServerCore(cfg,song_dir=self.root/"songs",light_factory=MockLight,audio_enabled=False)
        self.core.start()
        return self.core
    def test_no_lights_and_missing_key(self):
        core=self.start(LIGHT_SYSTEM="Ingen")
        self.assertTrue(core.state["running"]);self.assertIsNone(core.light)
        core.stop();self.core=None
        core=self.start(LIGHT_SYSTEM="ELC+",ELC_API_KEY="")
        self.assertTrue(core.state["running"]);self.assertIsNone(core.light)
        self.assertIn("API-nøkkel",core.snapshot()["light"]["error"])
        with self.assertRaises(RuntimeError):core.test_light()
    def test_local_errors_and_card_safety(self):
        core=self.start(LIGHT_SYSTEM="Ingen")
        args=["missing",True,1,False,"",""]
        self.assertEqual(core.dispatch("spill_sang",args),2)
        with self.assertRaisesRegex(RuntimeError,"Lydmotor"):core.dispatch("spill_sang",args,local=True)
        core.update(audio=True)
        with self.assertRaisesRegex(RuntimeError,"finnes ikke"):core.dispatch("spill_sang",args,local=True)
        with self.assertRaisesRegex(ValueError,"ikke registrert"):core.dispatch("spill_sang_fra_kort",["unknown"],local=True)
        values=["id","Test",None,False,1,False,"",""]
        core.dispatch("create_card_local",values,local=True)
        with self.assertRaisesRegex(ValueError,"allerede registrert"):core.dispatch("create_card_local",values,local=True)
        with self.assertRaisesRegex(ValueError,"Ukjent"):core.dispatch("create_card_local",values)
        values[1]="Endret"
        core.dispatch("edit_card_local",values,local=True)
        self.assertEqual(core.dispatch("get_database",[])[0][2],"Endret")
        self.assertEqual(core.dispatch("spill_sang_fra_kort",["id"]),[True,4])
    def test_light_result(self):
        core=self.start(LIGHT_SYSTEM="ELC+",ELC_API_KEY="test")
        good=lambda *args: self.future(True)
        core.light.submit=good
        self.assertIn("bekreftet",core.test_light())
        self.assertIn("bekreftet",core.light_input("Test",255,confirm=True))
        core.light.submit=lambda *args:self.future(False)
        self.assertIn("Ingen aktiv test",core.light_input("Test",0,confirm=True))
        core.light.submit=lambda *args:self.future(exc=RuntimeError("API avvist"))
        with self.assertRaisesRegex(RuntimeError,"API avvist"):core.light_input("Test",255,confirm=True)
        # Restore dummy manager so server shutdown does not hang.
        core.light.submit=lambda *args:(core.light.closed.set() or self.future(True))
    @staticmethod
    def future(value=None,exc=None):
        f=Future()
        if exc:f.set_exception(exc)
        else:f.set_result(value)
        return f
    def test_gui(self):
        app=QApplication.instance() or QApplication([])
        store=ConfigStore("Server",self.root,self.root/"missing.py")
        win=ServerWindow(store);win.timer.stop();win.catalog_timer.stop();win.resize(900,620);win.show();app.processEvents()
        def until(fn):
            end=time.monotonic()+4
            while not fn() and time.monotonic()<end:app.processEvents();time.sleep(.02)
            self.assertTrue(fn())
        try:
            self.assertFalse(win.controls.play_btn.isEnabled())
            self.assertFalse(win.light_test.isEnabled())
            self.assertFalse(win.controls.new_btn.isEnabled())
            audio=win.controls.audio
            win.controls.scenes(["Fest","Daglig"])
            self.assertEqual(audio.scene.currentText(),"")
            win.controls.songs(["a","b"])
            self.assertEqual(audio.song.currentText(),"")
            audio.song.setEditText("a");audio.vol.setValue(42)
            audio.scene.setEditText("Fest")
            self.assertEqual(audio.args(),["a",True,.42,True,"",""])
            audio.use_scene.setChecked(True)
            self.assertEqual(audio.args()[4],"Fest")
            win.controls.scenes(["Fest","Ny"])
            self.assertEqual(audio.scene.currentText(),"Fest")
            win.notice("Testmelding");win.indicator("mix","Takeover aktiv","#ffffff")
            self.assertEqual(win.chips["mix"].value,"Takeover aktiv")
            win.open_settings("Lysstyring")
            mode=win.settings.fields["LIGHT_SYSTEM"]
            mode.setCurrentText("Ingen");app.processEvents()
            self.assertFalse(win.settings.fields["ELC_IP"].isVisible())
            self.assertFalse(win.settings.fields["QLC_IP"].isVisible())
            mode.setCurrentText("ELC+");app.processEvents()
            self.assertTrue(win.settings.fields["ELC_IP"].isVisible())
            self.assertFalse(win.settings.fields["QLC_IP"].isVisible())
            self.core=self.start(LIGHT_SYSTEM="Ingen")
            win.core=self.core;win.refresh()
            win.show_page("Database");until(lambda:win.cards_loaded)
            self.assertEqual(win.controls.tiles.count(),0)
            win.controls.open_card()
            dlg=win.controls.dialog;self.assertIsNotNone(dlg)
            inputs=dlg.findChildren(QLineEdit)
            next(w for w in inputs if "Skann kort" in w.placeholderText()).setText("abc")
            # The name field is the plain empty line; select by form label.
            from PySide6.QtWidgets import QFormLayout
            form=dlg.findChild(QFormLayout)
            for i in range(form.rowCount()):
                item=form.itemAt(i,QFormLayout.ItemRole.LabelRole)
                if item and item.widget() and item.widget().text()=="Navn":
                    field=form.itemAt(i,QFormLayout.ItemRole.FieldRole)
                    if field.widget() and isinstance(field.widget(),QLineEdit) and not field.widget().placeholderText():
                        field.widget().setText("Testkort");break
            from eks_ui import Combo
            action=next(w for w in dlg.findChildren(Combo) if w.itemText(0)=="Start lydklipp")
            action.setCurrentIndex(1)
            dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
            until(lambda:win.controls.dialog is None)
            until(lambda:win.controls.tiles.count()==1)
            self.assertEqual(win.controls.rows[0][2],"Testkort")
            win.controls.search.setText("no match");self.assertEqual(win.controls.tiles.count(),0)
            win.controls.search.clear();self.assertEqual(win.controls.tiles.count(),1)
            win.controls.tiles.setCurrentRow(0);win.controls.edit_card()
            self.assertTrue(next(w for w in win.controls.dialog.findChildren(QLineEdit) if w.text()=="abc").isReadOnly())
            win.controls.dialog.reject()
        finally:
            if win.controls.dialog:win.controls.dialog.reject()
            win.core=None;win.close();app.processEvents()

if __name__=="__main__":unittest.main()
