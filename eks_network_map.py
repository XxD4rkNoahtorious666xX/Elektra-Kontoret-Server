"""Local E-Link topology and observed application-stream activity (not WAN discovery)."""
import math
import time
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt
from theme import COLORS
from eks_fx import color,tint

class NetworkMap(W.QWidget):
    PAGE_SIZE=8
    PULSE_SECONDS=1.4
    def __init__(self,parent=None):
        super().__init__(parent)
        self.server_id="";self.online=False;self.peers=();self.traffic={};self.page=0
        self.timer=C.QTimer(self);self.timer.setInterval(50);self.timer.timeout.connect(self.tick)
        self.setAccessibleName("E-Link nettverkskart. Blå: sendt til sendekø. Grønn: mottatt.")
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding,W.QSizePolicy.Policy.Fixed)
        self.setFixedHeight(188)
    def page_count(self):return max(1,math.ceil(len(self.peers)/self.PAGE_SIZE))
    def visible_peers(self):return self.peers[self.page*self.PAGE_SIZE:(self.page+1)*self.PAGE_SIZE]
    def set_page(self,page):
        self.page=max(0,min(page,self.page_count()-1));self.fit();self.tick()
    def set_network(self,server_id,online,peers,traffic):
        peers=tuple(peers)
        if not online:peers=()
        old=(self.server_id,self.online,self.peers,self.traffic)
        self.server_id=server_id;self.online=bool(online);self.peers=peers
        self.traffic={p:dict(traffic[p]) for p in peers if p in traffic}
        self.page=min(self.page,self.page_count()-1)
        if old!=(self.server_id,self.online,self.peers,self.traffic):
            self.fit();self.tick()
    def columns(self):return max(2,min(4,self.width()//185))
    def fit(self):
        rows=max(1,math.ceil(len(self.visible_peers())/self.columns()))
        height=97+rows*91
        if self.height()!=height:self.setFixedHeight(height)
    def resizeEvent(self,e):super().resizeEvent(e);self.fit()
    def showEvent(self,e):super().showEvent(e);self.tick()
    def hideEvent(self,e):self.timer.stop();super().hideEvent(e)
    def live(self,now=None):
        now=time.monotonic() if now is None else now
        return any(0<=now-self.traffic.get(peer,{}).get(d+"_at",0)<self.PULSE_SECONDS
                   and self.traffic.get(peer,{}).get(d,0)>0
                   for peer in self.visible_peers() for d in ("rx","tx"))
    def tick(self):
        if self.isVisible() and self.live():
            if not self.timer.isActive():self.timer.start()
        else:self.timer.stop()
        self.update()
    def abbreviated(self,amount):
        if amount>=1024*1024:return f"{amount/(1024*1024):.1f} MB"
        if amount>=1024:return f"{amount/1024:.1f} kB"
        return f"{amount} B"
    def text(self,p,rect,text,key="TEXT",size=12,bold=False):
        f=G.QFont("Segoe UI");f.setPixelSize(size);f.setBold(bold);p.setFont(f);p.setPen(color(key))
        p.drawText(rect,int(Qt.AlignmentFlag.AlignCenter),p.fontMetrics().elidedText(str(text),Qt.TextElideMode.ElideRight,max(0,int(rect.width()))))
    def node(self,p,r,title,detail,active,server=False):
        p.setBrush(color("CARD"));p.setPen(G.QPen(color("ACCENT" if server and active else "CARD_BORDER"),1.2));p.drawRoundedRect(r,9,9)
        c=color("SUCCESS" if active else "MUTED");p.setPen(Qt.PenStyle.NoPen);p.setBrush(c);p.drawEllipse(C.QPointF(r.left()+13,r.top()+14),3.5,3.5)
        self.text(p,r.adjusted(21,4,-8,-r.height()+28),title,size=13,bold=True)
        self.text(p,r.adjusted(5,29,-5,-4),detail,"MUTED",11)
    def paintEvent(self,e):
        p=G.QPainter(self);p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(color("CANVAS"));p.drawRoundedRect(C.QRectF(self.rect()),9,9)
        w=self.width();hub=C.QRectF((w-min(230,w-20))/2,12,min(230,w-20),57)
        self.node(p,hub,self.server_id or "ECS","E-Link aktiv" if self.online else "E-Link av",self.online,True)
        peers=self.visible_peers()
        if not peers:
            self.text(p,C.QRectF(5,95,w-10,80),"Ingen tilkoblede enheter","MUTED",13)
        else:
            cols=self.columns();cell=(w-16)/cols;now=time.monotonic()
            nodes=[]
            for i,peer in enumerate(peers):
                row,col=divmod(i,cols)
                count=min(cols,len(peers)-row*cols)
                x=(w-count*cell)/2+col*cell
                r=C.QRectF(x+5,120+row*91,cell-10,56)
                a=C.QPointF(hub.center().x(),hub.bottom());b=C.QPointF(r.center().x(),r.top())
                # Curved connection from the hub to the real peer.
                path=G.QPainterPath(a);path.cubicTo(C.QPointF(a.x(),a.y()+25+row*14),C.QPointF(b.x(),b.y()-31),b)
                p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(G.QPen(color("CARD_BORDER"),1.3));p.drawPath(path)
                stats=self.traffic.get(peer,{})
                for d,key in (("tx","TRAFFIC_TX"),("rx","TRAFFIC_RX")):
                    age=now-stats.get(d+"_at",0)
                    if stats.get(d,0)>0 and 0<=age<self.PULSE_SECONDS:
                        t=min(1.,age/self.PULSE_SECONDS)
                        start=t if d=="tx" else 1-t
                        pos=path.pointAtPercent(start)
                        c=color(key,"ACCENT" if d=="tx" else "SUCCESS")
                        p.setPen(Qt.PenStyle.NoPen);p.setBrush(tint(c,46));p.drawEllipse(pos,7,7)
                        p.setBrush(c);p.drawEllipse(pos,3.3,3.3)
                nodes.append((r,peer,f"↑ {self.abbreviated(stats.get('tx',0))}  ↓ {self.abbreviated(stats.get('rx',0))}"))
            for r,peer,detail in nodes:self.node(p,r,peer,detail,True)
        p.end()
