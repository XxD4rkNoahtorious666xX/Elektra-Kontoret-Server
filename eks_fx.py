"""Lightweight Qt-only Control Room effects; no animation work on hidden panels."""
import math
import time
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt
from theme import COLORS

def color(key, fallback="ACCENT"):
    return G.QColor(COLORS.get(key,COLORS[fallback]))

def tint(c,opacity):
    c=G.QColor(c);c.setAlpha(opacity);return c

class PanelEffects(W.QWidget):
    """Transparent overlay: never intercept input or animate an idle panel."""
    def __init__(self,panel):
        super().__init__(panel)
        self.panel=panel
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.active=False;self.hover=False
        self.timer=C.QTimer(self);self.timer.setInterval(50);self.timer.timeout.connect(self.advance)
        self.panel.installEventFilter(self)
        self.setGeometry(panel.rect());self.raise_();self.show()
    def set_active(self,active):
        active=bool(active)
        if active==self.active:return
        self.active=active
        self.sync();self.update()
    def sync(self):
        if self.isVisible() and (self.active or self.hover):
            if not self.timer.isActive():self.timer.start()
        else:self.timer.stop()
    def eventFilter(self,obj,event):
        if obj is self.panel:
            typ=event.type()
            if typ in (C.QEvent.Type.Resize,C.QEvent.Type.Show):
                self.setGeometry(self.panel.rect());self.raise_();self.hover=self.panel.underMouse();self.sync()
            elif typ==C.QEvent.Type.Enter:self.hover=True;self.sync();self.update()
            elif typ==C.QEvent.Type.Leave:self.hover=False;self.sync();self.update()
            elif typ==C.QEvent.Type.Hide:self.timer.stop();self.hover=False
        return False
    def showEvent(self,e):super().showEvent(e);self.sync()
    def hideEvent(self,e):self.timer.stop();super().hideEvent(e)
    def advance(self):
        if not self.isVisible():self.timer.stop();return
        if self.hover and not self.panel.rect().contains(self.panel.mapFromGlobal(G.QCursor.pos())):
            self.hover=False;self.sync()
        self.update()
    def paintEvent(self,event):
        if not (self.active or self.hover):return
        p=G.QPainter(self);p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        top=13 if isinstance(self.panel,W.QGroupBox) else 1
        r=C.QRectF(self.rect()).adjusted(1.5,top,-1.5,-1.5)
        path=G.QPainterPath();path.addRoundedRect(r,10,10)
        accent=color("ACCENT")
        if self.hover:
            pos=C.QPointF(self.mapFromGlobal(G.QCursor.pos()))
            glow=G.QRadialGradient(pos,145)
            glow.setColorAt(0,tint(accent,28));glow.setColorAt(.55,tint(accent,11));glow.setColorAt(1,tint(accent,0))
            p.fillPath(path,glow)
        if self.active:
            # Rotate a single soft highlight around the outline. No flashing.
            phase=(time.monotonic()%4.2)/4.2
            grad=G.QConicalGradient(r.center(),phase*360)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for at,opacity in ((0,36),(.18,38),(.38,65),(.53,218),(.64,64),(1,36)):
                grad.setColorAt(at,tint(accent,opacity))
            p.setPen(G.QPen(tint(accent,23),5));p.drawPath(path)
            p.setPen(G.QPen(G.QBrush(grad),1.7));p.drawPath(path)
        p.end()

def install_panel(panel):
    if not hasattr(panel,"control_room_fx"):
        panel.control_room_fx=PanelEffects(panel)
    return panel.control_room_fx

def panel_active(panel,active):
    install_panel(panel).set_active(active)

class PageEntrance(C.QObject):
    """Stagger independent visible panels; cancel safely on quick navigation."""
    def __init__(self,parent):
        super().__init__(parent)
        self.sequence=None;self.effects=[]
    def stop(self):
        if self.sequence:
            self.sequence.stop();self.sequence.deleteLater();self.sequence=None
        for w,effect in self.effects:
            if w.graphicsEffect() is effect:w.setGraphicsEffect(None)
        self.effects=[]
    def start(self,layout):
        self.stop()
        targets=[]
        def walk(l):
            for i in range(l.count()):
                item=l.itemAt(i);w=item.widget()
                if w is not None and w.isVisible() and (isinstance(w,(W.QGroupBox,W.QTabWidget,W.QAbstractItemView)) or w.objectName()=="Card"):
                    targets.append(w)
                elif item.layout() is not None:walk(item.layout())
                elif w is not None and w.isVisible() and w.layout() is not None:walk(w.layout())
        walk(layout)
        if not targets:return
        sequence=C.QParallelAnimationGroup(self)
        for i,w in enumerate(targets[:12]):
            # Never replace an existing graphics effect.
            if w.graphicsEffect() is not None:continue
            effect=W.QGraphicsOpacityEffect(w);effect.setOpacity(.32);w.setGraphicsEffect(effect)
            self.effects.append((w,effect))
            branch=C.QSequentialAnimationGroup(sequence)
            if i:branch.addPause(min(i,7)*45)
            anim=C.QPropertyAnimation(effect,b"opacity",branch)
            anim.setDuration(180);anim.setStartValue(.32);anim.setEndValue(1.)
            anim.setEasingCurve(C.QEasingCurve.Type.OutCubic)
            branch.addAnimation(anim);sequence.addAnimation(branch)
        if not self.effects:sequence.deleteLater();return
        self.sequence=sequence
        sequence.finished.connect(self.stop);sequence.start()
