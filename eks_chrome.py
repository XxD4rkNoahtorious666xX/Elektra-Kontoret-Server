"""Theme-aware chrome and show tiles. Presentation only; no transport I/O."""
from html import escape
import time
import re
import math
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt
from theme import COLORS
def draw_icon(p,kind,rect,color):
    """Small native-painted line icons; no external assets or icon fonts."""
    p.save();p.translate(rect.x(),rect.y());p.scale(rect.width()/24,rect.height()/24)
    p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    p.setPen(G.QPen(G.QColor(color),1.75,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    def line(x,y,X,Y):p.drawLine(C.QPointF(x,y),C.QPointF(X,Y))
    def circle(x,y,r):p.drawEllipse(C.QPointF(x,y),r,r)
    def shape(points,closed=False):
        path=G.QPainterPath(C.QPointF(*points[0]))
        for pt in points[1:]:path.lineTo(C.QPointF(*pt))
        if closed:path.closeSubpath()
        p.drawPath(path)
    def box(x,y,w,h,r=2):p.drawRoundedRect(C.QRectF(x,y,w,h),r,r)
    if kind=='sliders':
        for x,y in [(5,8),(12,15),(19,10)]:
            line(x,3,x,y-2);line(x,y+2,x,21);circle(x,y,2)
    elif kind=='map':
        shape([(3,5),(9,3),(15,6),(21,4),(21,19),(15,21),(9,18),(3,20)],True);line(9,3,9,18);line(15,6,15,21)
    elif kind in ('scene','layers'):
        shape([(12,3),(21,8),(12,13),(3,8)],True);shape([(3,12),(12,17),(21,12)]);shape([(3,16),(12,21),(21,16)])
    elif kind in ('play','takeover','sequence'):
        if kind=='takeover':
            shape([(12,2),(21,6),(20,15),(12,22),(4,15),(3,6)],True)
            shape([(10,8),(16,12),(10,16)],True)
        else:shape([(8,4),(20,12),(8,20)],True)
    elif kind in ('flash','macro','bolt'):
        shape([(13,2),(4,13),(11,13),(10,22),(20,10),(13,10)],True)
    elif kind in ('motion','effect'):
        shape([(2,16),(6,9),(10,17),(14,5),(18,13),(22,8)])
    elif kind=='light':
        circle(12,9,6);line(9,15,9,19);line(15,15,15,19);line(9,19,15,19);line(10,22,14,22)
    elif kind=='rfid':
        box(3,5,18,14);line(6,9,11,9);shape([(15,9),(17,12),(15,15)]);line(6,15,10,15)
    elif kind=='audio':
        line(4,10,4,14);line(8,6,8,18);line(12,3,12,21);line(16,7,16,17);line(20,10,20,14)
    elif kind=='error':
        shape([(12,3),(22,20),(2,20)],True);line(12,9,12,13);circle(12,17,.5)
    elif kind=='models':
        shape([(12,3),(21,8),(21,16),(12,21),(3,16),(3,8)],True);shape([(3,8),(12,13),(21,8)]);line(12,13,12,21)
    elif kind=='network':
        circle(12,5,2.5);circle(5,19,2.5);circle(19,19,2.5);line(12,8,5,16);line(12,8,19,16);line(8,19,16,19)
    elif kind=='grid':
        for x in (3,13):
            for y in (3,13):box(x,y,8,8,1)
    elif kind=='monitor':
        box(3,4,18,13);line(12,17,12,21);line(7,21,17,21);shape([(6,11),(9,8),(12,13),(15,9),(18,11)])
    elif kind in ('settings','dev'):
        circle(12,12,7);circle(12,12,3)
        for a,b,X,Y in [(12,2,12,5),(12,19,12,22),(2,12,5,12),(19,12,22,12),(5,5,7,7),(17,17,19,19),(5,19,7,17),(17,7,19,5)]:line(a,b,X,Y)
    else:box(4,4,16,16);circle(12,12,3)
    p.restore()


def icon(kind,color,size=20):
    pix=G.QPixmap(size*2,size*2);pix.setDevicePixelRatio(2);pix.fill(Qt.GlobalColor.transparent)
    p=G.QPainter(pix);draw_icon(p,kind,C.QRectF(0,0,size,size),color);p.end()
    return G.QIcon(pix)


class StatusChip(W.QWidget):
    def __init__(self,parent):
        super().__init__(parent);self.value='';self.color=COLORS["NAV_MUTED"];self.detail=''
        self.setFixedHeight(25);self.setMinimumWidth(0)
        self._pulse=0.0
        self.pulse_animation=C.QVariantAnimation(self);self.pulse_animation.setDuration(1250);self.pulse_animation.setStartValue(0.0);self.pulse_animation.setEndValue(1.0)
        self.pulse_animation.valueChanged.connect(self._animate);self.pulse_animation.finished.connect(lambda:self._animate(0.0))
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding,W.QSizePolicy.Policy.Fixed)
    def _animate(self,value):
        self._pulse=math.sin(math.pi*float(value));self.update()
    def set_status(self,text,color,detail=''):
        if detail!=self.detail:
            self.detail=detail;self.setToolTip('<p>'+escape(detail).replace('\n','<br>')+'</p>')
        if (text,color)!=(self.value,self.color):
            previous=self.color
            self.value=text;self.color=color;self.setAccessibleName(text);self.update()
            if color==COLORS['SUCCESS'] and (previous!=color or text.startswith('E-Link ·')):
                self.pulse_animation.stop();self.pulse_animation.start()
            elif color!=COLORS['SUCCESS']:
                self.pulse_animation.stop();self._animate(0.0)
    def paintEvent(self,event):
        p=G.QPainter(self);p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        r=C.QRectF(self.rect()).adjusted(1,1,-1,-1)
        p.setPen(G.QPen(G.QColor(COLORS["STATUS_BORDER"]),.8));p.setBrush(G.QColor(COLORS["CANVAS"]));p.drawRoundedRect(r,5,5)
        p.setPen(Qt.PenStyle.NoPen)
        if self._pulse>0:
            pulse=G.QColor(self.color);pulse.setAlpha(int(80*self._pulse));p.setBrush(pulse);p.drawEllipse(C.QPointF(10,r.center().y()),3.5+3*self._pulse,3.5+3*self._pulse)
        p.setBrush(G.QColor(self.color));p.drawEllipse(C.QPointF(10,r.center().y()),3.4,3.4)
        font=G.QFont('Segoe UI');font.setPixelSize(11);p.setFont(font);p.setPen(G.QColor(COLORS["NAV_TEXT"]))
        width=max(0,self.width()-20)
        p.drawText(C.QRectF(18,0,width,self.height()),int(Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft),
                   p.fontMetrics().elidedText(self.value,Qt.TextElideMode.ElideRight,width))
        p.end()



def alpha(color,amount):
    c=G.QColor(color);c.setAlpha(amount);return c


class AmbientPage(W.QWidget):
    """A static, very soft radial light; no continuous background rendering."""
    def paintEvent(self,event):
        p=G.QPainter(self)
        p.fillRect(self.rect(),G.QColor(COLORS["BACKGROUND"]))
        radius=max(280,min(780,self.width()*.78))
        grad=G.QRadialGradient(C.QPointF(self.width()*.74,0),radius)
        grad.setColorAt(0,alpha(COLORS["ACCENT"],23))
        grad.setColorAt(.56,alpha(COLORS["ACCENT"],7))
        grad.setColorAt(1,alpha(COLORS["ACCENT"],0))
        p.fillRect(self.rect(),grad)
        p.end()


class NavMarker(W.QWidget):
    """One sliding marker, independent of the selected button's hit area."""
    def __init__(self,parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedWidth(4);self.hide()
        self.animation=C.QPropertyAnimation(self,b"geometry",self)
        self.animation.setDuration(170)
        self.animation.setEasingCurve(C.QEasingCurve.Type.OutCubic)
    def move_to(self,button,animate=True):
        target=C.QRect(3,button.y()+5,4,max(4,button.height()-10))
        self.animation.stop()
        if not self.isVisible() or not animate:
            self.setGeometry(target);self.show()
        else:
            self.animation.setStartValue(self.geometry())
            self.animation.setEndValue(target);self.animation.start()
        self.raise_()
    def paintEvent(self,event):
        p=G.QPainter(self);p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(G.QColor(COLORS["ACCENT"]))
        p.drawRoundedRect(C.QRectF(self.rect()),2,2);p.end()


def active_glow(widget,active):
    from eks_fx import panel_active
    panel_active(widget,active)


class Waveform(W.QWidget):
    """Display the actual amplitude envelope, smoothly tracking playback progress."""
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setMinimumHeight(55);self.setMaximumHeight(76)
        self.samples=();self.elapsed=0.;self.duration=0.;self.playing=False
        self.song=None;self.clock=time.monotonic();self.timer=C.QTimer(self)
        self.timer.setInterval(40);self.timer.timeout.connect(self.update)
        self.setAccessibleName("Bølgeform for aktivt lydklipp")
    def set_playback(self,song,samples,elapsed,duration,playing):
        changed=song!=self.song or tuple(samples)!=self.samples or self.playing!=playing
        self.song=song;self.samples=tuple(samples)
        self.elapsed=max(0.,float(elapsed));self.duration=max(0.,float(duration))
        self.playing=bool(playing);self.clock=time.monotonic()
        self.sync_timer()
        if changed or self.isVisible():self.update()
    def sync_timer(self):
        if self.playing and (self.samples or self.duration>0) and self.isVisible():
            if not self.timer.isActive():self.timer.start()
        else:self.timer.stop()
    def showEvent(self,e):
        super().showEvent(e);self.sync_timer()
    def hideEvent(self,e):
        self.timer.stop();super().hideEvent(e)
    def fraction(self):
        advance=min(.35,max(0.,time.monotonic()-self.clock)) if self.playing else 0.
        return min(1.,(self.elapsed+advance)/self.duration) if self.duration else 0.
    def paintEvent(self,e):
        p=G.QPainter(self);p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height()
        if not self.samples:
            p.setPen(G.QColor(COLORS["MUTED"]))
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"Bølgeform utilgjengelig" if self.playing else "Venter på lydklipp")
            if self.playing and self.duration>0:
                # Fallback only: a single progress line takes the waveform's place.
                y=h-7
                p.setPen(G.QPen(G.QColor(COLORS["PROGRESS_BACKGROUND"]),3))
                p.drawLine(C.QPointF(2,y),C.QPointF(max(2,w-2),y))
                p.setPen(G.QPen(G.QColor(COLORS["PROGRESS"]),3))
                p.drawLine(C.QPointF(2,y),C.QPointF(2+max(0,w-4)*self.fraction(),y))
            p.end();return
        p.setPen(G.QPen(alpha(COLORS["ACCENT"],45),1));p.drawLine(0,h//2,w,h//2)
        n=min(len(self.samples),max(1,int(w/4)));step=w/n;fraction=self.fraction()
        for i in range(n):
            a=i*len(self.samples)//n;b=max(a+1,(i+1)*len(self.samples)//n)
            amp=max(self.samples[a:b]);height=max(2,amp*(h-8))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(G.QColor(COLORS["ACCENT"]) if (i+.5)/n<=fraction else alpha(COLORS["ACCENT"],65))
            p.drawRoundedRect(C.QRectF(i*step+1,(h-height)/2,max(1,step-2),height),1.5,1.5)
        if self.duration:
            x=min(w-1,max(0,w*fraction));p.setPen(G.QPen(G.QColor(COLORS["TEXT"]),1.2))
            p.drawLine(C.QPointF(x,1),C.QPointF(x,h-1))
        p.end()


USER_ROLE=int(Qt.ItemDataRole.UserRole)

def draw_text(p,text,rect,color,*,size=12,bold=False):
    font=G.QFont("Segoe UI");font.setPixelSize(size);font.setBold(bold)
    p.setFont(font);p.setPen(G.QColor(color))
    p.drawText(rect,int(Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft),
               p.fontMetrics().elidedText(str(text),Qt.TextElideMode.ElideRight,max(0,int(rect.width()))))


class TileDelegate(W.QStyledItemDelegate):
    def sizeHint(self,option,index):
        size=self.parent().gridSize()
        return C.QSize(max(100,size.width()-4),size.height()-2)
    def paint(self,p,option,index):
        p.save();p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        d=index.data(USER_ROLE) or {}
        r=C.QRectF(option.rect).adjusted(4,4,-4,-4)
        selected=bool(option.state & W.QStyle.StateFlag.State_Selected)
        hovered=bool(option.state & W.QStyle.StateFlag.State_MouseOver)
        accent=COLORS["SUCCESS"] if d.get("online") else COLORS["ACCENT"]
        fill=COLORS["NAV_ACTIVE"] if selected else COLORS["BUTTON_HOVER"] if hovered else COLORS["CARD"]
        p.setPen(G.QPen(G.QColor(COLORS["ACCENT"] if selected else COLORS["CARD_BORDER"]),1.3 if selected else 1))
        p.setBrush(G.QColor(fill));p.drawRoundedRect(r,10,10)
        if hovered:
            cursor=C.QPointF(self.parent().viewport().mapFromGlobal(G.QCursor.pos()))
            glow=G.QRadialGradient(cursor,125);glow.setColorAt(0,alpha(accent,40));glow.setColorAt(1,alpha(accent,0))
            path=G.QPainterPath();path.addRoundedRect(r,10,10);p.fillPath(path,glow)
        icon_rect=C.QRectF(r.x()+12,r.y()+14,34,34)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(alpha(accent,28));p.drawRoundedRect(icon_rect,8,8)
        draw_icon(p,d.get("icon","rfid"),icon_rect.adjusted(7,7,-7,-7),accent)
        x=r.x()+56;width=max(0,r.width()-66)
        draw_text(p,d.get("title",""),C.QRectF(x,r.y()+10,width,22),COLORS["TEXT"],size=14,bold=True)
        draw_text(p,d.get("subtitle",""),C.QRectF(x,r.y()+34,width,19),COLORS["MUTED"],size=11)
        draw_text(p,d.get("detail",""),C.QRectF(r.x()+12,r.y()+60,r.width()-24,18),accent,size=12)
        p.restore()


class TileList(W.QListWidget):
    """Responsive icon-mode card grid; native keyboard selection and double-click."""
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setObjectName("TileList")
        self.empty_text=""
        self.setViewMode(W.QListView.ViewMode.IconMode)
        self.setFlow(W.QListView.Flow.LeftToRight);self.setWrapping(True)
        self.setResizeMode(W.QListView.ResizeMode.Adjust);self.setMovement(W.QListView.Movement.Static)
        self.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMouseTracking(True);self.viewport().setMouseTracking(True);self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setItemDelegate(TileDelegate(self));self.setSpacing(0)
        self.setGridSize(C.QSize(240,96))
    def resizeEvent(self,event):
        super().resizeEvent(event)
        width=max(100,self.viewport().width()-8)
        columns=max(1,min(4,width//230))
        size=C.QSize(max(100,width//columns-1),96)
        if self.gridSize()!=size:self.setGridSize(size)
    def mouseMoveEvent(self,event):
        super().mouseMoveEvent(event)
        self.viewport().update()
    def paintEvent(self,event):
        super().paintEvent(event)
        if not self.count() and self.empty_text:
            p=G.QPainter(self.viewport());p.setPen(G.QColor(COLORS["MUTED"]))
            p.drawText(self.viewport().rect().adjusted(12,12,-12,-12),Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,self.empty_text)
            p.end()
    def set_tiles(self,tiles,selected=None):
        self.blockSignals(True);self.clear()
        for tile in tiles:
            item=W.QListWidgetItem(str(tile["title"]))
            item.setData(USER_ROLE,tile)
            item.setToolTip("\n".join(str(tile[k]) for k in ("title","subtitle","detail") if tile.get(k)))
            self.addItem(item)
            if selected is not None and tile.get("key")==selected:
                self.setCurrentItem(item)
        self.blockSignals(False);self.doItemsLayout()
    def keyPressEvent(self,event):
        if event.matches(G.QKeySequence.StandardKey.Copy) and self.currentItem():
            W.QApplication.clipboard().setText(self.currentItem().toolTip());return
        super().keyPressEvent(event)


def event_data(text):
    m=re.match(r"^(\d\d:\d\d:\d\d);\s*\[([^\]]+)\]\s*(.*)$",text,re.S)
    stamp,thread,message=m.groups() if m else ("","",text)
    content=(thread+" "+message).casefold()
    if any(word in content for word in ("feil","avvist","mislykk","utilgjengelig","advarsel","timeout","frakoblet","ingen tilgang","ikke registrert")):
        kind,color="error",COLORS["ERROR"]
    elif any(word in content for word in ("rfid","kort-id","kortles","kortet","kort fra","kort skann","_card","fra_kort")):
        kind,color="rfid",COLORS["WARNING"]
    elif any(word in content for word in ("e-link","tcp","udp","nettverk","broadcast","tilkoblet","server startet","server stoppet")):
        kind,color="network",COLORS["SUCCESS"]
    elif any(word in content for word in ("elc+","qlc+","lys","scene")):kind,color="light",COLORS.get("LOG_LIGHT",COLORS["ACCENT"])
    elif any(word in content for word in ("lyd","mp3","spotify","musikk","sang","avspilling")):kind,color="audio",COLORS.get("LOG_AUDIO",COLORS["ACCENT"])
    else:kind,color="monitor",COLORS["MUTED"]
    return stamp,thread,message,kind,color


class EventDelegate(W.QStyledItemDelegate):
    def sizeHint(self,option,index):return C.QSize(150,34)
    def paint(self,p,option,index):
        p.save();p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        r=C.QRectF(option.rect);stamp,thread,message,kind,color=index.data(USER_ROLE)
        if option.state & W.QStyle.StateFlag.State_Selected:
            p.fillRect(r,G.QColor(COLORS["NAV_ACTIVE"]))
        elif index.row()%2:p.fillRect(r,alpha(COLORS["CARD"],100))
        draw_icon(p,kind,C.QRectF(r.x()+9,r.y()+8,18,18),color)
        draw_text(p,stamp,C.QRectF(r.x()+35,r.y(),65,r.height()),COLORS["MUTED"],size=11)
        draw_text(p,message,C.QRectF(r.x()+105,r.y(),max(0,r.width()-114),r.height()),color if kind=="error" else COLORS["TEXT"],size=12)
        p.restore()


class EventList(W.QListWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.setObjectName("EventList")
        self.setItemDelegate(EventDelegate(self))
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(W.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._lines=[]
        self.empty_text="Ingen hendelser ennå"
    def paintEvent(self,e):
        super().paintEvent(e)
        if not self.count():
            p=G.QPainter(self.viewport());p.setPen(G.QColor(COLORS["MUTED"]))
            p.drawText(self.viewport().rect().adjusted(12,10,-12,-10),Qt.AlignmentFlag.AlignTop,self.empty_text);p.end()
    def make_item(self,text):
        item=W.QListWidgetItem(text);item.setData(USER_ROLE,event_data(text));item.setToolTip(text)
        return item
    def set_events(self,lines,follow=False):
        lines=list(lines)
        if lines==self._lines:return
        bar=self.verticalScrollBar();old_scroll=bar.value();at_top=old_scroll<=0
        old=self._lines
        # Incremental insert for normal newest-first logs, preserving selection and reading position.
        prefix=0
        if old and old[0] in lines:
            prefix=lines.index(old[0])
        overlap=min(len(old),len(lines)-prefix)
        if old and overlap>0 and lines[prefix:prefix+overlap]==old[:overlap]:
            for text in reversed(lines[:prefix]):self.insertItem(0,self.make_item(text))
            while self.count()>len(lines):self.takeItem(self.count()-1)
            for text in lines[self.count():]:self.addItem(self.make_item(text))
        else:
            previous=self.currentItem().text() if self.currentItem() else None
            self.clear()
            for text in lines:
                item=self.make_item(text);self.addItem(item)
                if text==previous:self.setCurrentItem(item)
            prefix=0
        self._lines=lines
        if follow or at_top:self.scrollToTop()
        else:bar.setValue(min(bar.maximum(),old_scroll+prefix*34))
        self.viewport().update()
    def keyPressEvent(self,event):
        if event.matches(G.QKeySequence.StandardKey.Copy) and self.currentItem():
            W.QApplication.clipboard().setText(self.currentItem().text());return
        super().keyPressEvent(event)
