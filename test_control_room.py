"""Control Room visual primitives and actual PCM envelope regression checks."""
import unittest
import time
from array import array
from PySide6.QtWidgets import QApplication
from eks_chrome import TileList, EventList, Waveform, event_data, USER_ROLE
from eks_waveform import amplitude_envelope, sound_envelope

class ControlRoomTests(unittest.TestCase):
    def test_pcm_envelope(self):
        data=array('h',[0,0]*1000+[16000,-16000]*1000)
        samples=amplitude_envelope(data,-16,2,20)
        self.assertEqual(samples[:10],(0.,)*10)
        self.assertAlmostEqual(samples[-1],1.)
        self.assertEqual(len(samples),20)
        self.assertEqual(amplitude_envelope(data,8,2),())
    def test_pcm_fallback(self):
        class Sound:
            def get_buffer(self):return object()
            def get_length(self):return 1.
            def get_raw(self):return array('h',[8000,-8000]*1000).tobytes()
        self.assertGreater(min(sound_envelope(Sound(),(44100,-16,2))),.99)
    def test_categories(self):
        for message,kind in [('RFID: Kort gjenkjent','rfid'),('TCP server startet','network'),
                            ('Lydklipp startet','audio'),('Tilkobling feilet','error')]:
            self.assertEqual(event_data('12:00:01; [Test] '+message)[3],kind)
    def test_widgets(self):
        app=QApplication.instance() or QApplication([])
        view=TileList();view.resize(850,300);view.show()
        view.set_tiles([dict(key=str(n),title='Kort '+str(n),subtitle='ID',detail='Lydklipp') for n in range(9)],selected='3')
        app.processEvents()
        self.assertEqual(view.count(),9)
        self.assertEqual(view.currentItem().data(USER_ROLE)['key'],'3')
        self.assertGreater(view.visualItemRect(view.item(0)).width(),235)
        self.assertLessEqual(view.visualItemRect(view.item(1)).right(),view.viewport().width())
        view.close()
        log=EventList();log.set_events(['a','b']);log.set_events(['c','a','b'])
        self.assertEqual(log.count(),3);self.assertEqual(log.item(0).text(),'c')
        wave=Waveform();wave.show();app.processEvents();wave.set_playback('clip',[0.,1.],2,10,True)
        self.assertTrue(wave.timer.isActive());self.assertGreaterEqual(wave.fraction(),.2)
        wave.set_playback("clip",(),2,10,True)
        self.assertTrue(wave.timer.isActive());self.assertGreaterEqual(wave.fraction(),.2)
        wave.hide();self.assertFalse(wave.timer.isActive());wave.close();log.close()

if __name__=='__main__':unittest.main()
