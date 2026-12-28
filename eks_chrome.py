"""Theme-aware chrome and show tiles. Presentation only; no transport I/O."""
from html import escape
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
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding,W.QSizePolicy.Policy.Fixed)
    def set_status(self,text,color,detail=''):
        if detail!=self.detail:
            self.detail=detail;self.setToolTip('<p>'+escape(detail).replace('\n','<br>')+'</p>')
        if (text,color)!=(self.value,self.color):
            self.value=text;self.color=color;self.setAccessibleName(text);self.update()
    def paintEvent(self,event):
        p=G.QPainter(self);p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        r=C.QRectF(self.rect()).adjusted(1,1,-1,-1)
        p.setPen(G.QPen(G.QColor(COLORS["STATUS_BORDER"]),.8));p.setBrush(G.QColor(COLORS["CANVAS"]));p.drawRoundedRect(r,5,5)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(G.QColor(self.color));p.drawEllipse(C.QPointF(10,r.center().y()),3.4,3.4)
        font=G.QFont('Segoe UI');font.setPixelSize(11);p.setFont(font);p.setPen(G.QColor(COLORS["NAV_TEXT"]))
        width=max(0,self.width()-20)
        p.drawText(C.QRectF(18,0,width,self.height()),int(Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft),
                   p.fontMetrics().elidedText(self.value,Qt.TextElideMode.ElideRight,width))
        p.end()


