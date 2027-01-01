"""Delt Qt-grensesnitt, widgets, innstillinger og asynkrone oppgaver."""
from __future__ import annotations
import copy
import threading
import traceback
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Slot, Qt, QTimer
from PySide6.QtGui import QIcon, QTextCursor
from PySide6.QtWidgets import (
    QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QFormLayout,
    QLabel,QPushButton,QStackedWidget,QScrollArea,QFrame,QLineEdit,QSpinBox,QDoubleSpinBox,
    QComboBox,QCheckBox,QTabWidget,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,
    QPlainTextEdit,QDialog,QDialogButtonBox,QListWidget,QListWidgetItem,QFileDialog,
    QMessageBox,QGroupBox,QProgressBar
)
from eks_config import RESOURCE_DIR, validate
from theme import COLORS, STYLE, PALETTE_WARNING
from eks_chrome import StatusChip, icon as nav_icon
from PySide6.QtCore import QSize

GREEN=COLORS["SUCCESS"]
RED=COLORS["ERROR"]
MUTED=COLORS["MUTED"]
AMBER=COLORS["WARNING"]


class Spin(QSpinBox):
    def wheelEvent(self,event):event.ignore()
class DoubleSpin(QDoubleSpinBox):
    def wheelEvent(self,event):event.ignore()
class Combo(QComboBox):
    def wheelEvent(self,event):event.ignore()


def label(text="", name=None, wrap=False):
    w=QLabel(text)
    if name:w.setObjectName(name)
    if wrap:w.setWordWrap(True)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def button(text,slot=None,kind=None):
    w=QPushButton(text)
    if kind:w.setObjectName(kind)
    if slot:w.clicked.connect(lambda checked=False:slot())
    return w


def line(text="",secret=False):
    w=QLineEdit(str(text))
    if secret:w.setEchoMode(QLineEdit.EchoMode.Password)
    return w


def spin(value,minval=1,maxval=65535):
    w=Spin();w.setRange(minval,maxval);w.setValue(int(value));return w


def combo(values=(),value="",editable=False):
    w=Combo();w.setEditable(editable);w.addItems([str(v) for v in values])
    if value:w.setCurrentText(str(value))
    return w


def check(text="",value=False):
    w=QCheckBox(text);w.setChecked(bool(value));return w


def row(*widgets):
    layout=QHBoxLayout()
    for w in widgets: layout.addWidget(w)
    return layout


def group(title):
    w=QGroupBox(title); layout=QFormLayout(w);layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    layout.setSpacing(10);return w,layout


def card(title,value="—"):
    w=QFrame();w.setObjectName("Card");l=QVBoxLayout(w);l.setContentsMargins(16,12,16,12)
    l.addWidget(label(title,"Muted"));v=label(value,"Metric",True);l.addWidget(v);return w,v


def set_status(widget,text,color=MUTED):
    widget.setText(text);widget.setStyleSheet(f"color:{color}; font-weight:600")


def logbox():
    w=QPlainTextEdit();w.setReadOnly(True);w.document().setMaximumBlockCount(2000);return w


def set_log(widget,text):
    # Newest first; keep view at the top.
    if widget.toPlainText()!=text:
        widget.setPlainText(text);widget.moveCursor(QTextCursor.MoveOperation.Start)


def table(headers,editable=False):
    w=QTableWidget(0,len(headers));w.setHorizontalHeaderLabels(headers);w.setAlternatingRowColors(True)
    w.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    w.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    if not editable:w.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    w.horizontalHeader().setStretchLastSection(True)
    w.verticalHeader().hide()
    return w


def put_rows(w,rows):
    w.setRowCount(len(rows))
    for i,record in enumerate(rows):
        for j,value in enumerate(record):
            if j<w.columnCount():
                w.setItem(i,j,QTableWidgetItem("" if value is None else str(value)))
    w.resizeColumnsToContents()


def update_combo(w,values):
    values=[str(v) for v in values]
    if [w.itemText(i) for i in range(w.count())]==values:return
    old=w.currentText();w.blockSignals(True);w.clear();w.addItems(values)
    if old:w.setCurrentText(old)
    w.blockSignals(False)


def confirm(parent,title,message):
    return QMessageBox.question(parent,title,message)==QMessageBox.StandardButton.Yes


def read_manual(parent):
    dlg=QDialog(parent);dlg.setWindowTitle("ECS-manual");dlg.resize(850,640)
    layout=QVBoxLayout(dlg);text=logbox()
    path=RESOURCE_DIR/"Funksjoner_manual.txt"
    text.setPlainText(path.read_text(encoding="utf-8",errors="replace") if path.exists() else "Manualen mangler.")
    layout.addWidget(text);layout.addWidget(button("Lukk",dlg.accept));dlg.exec()


class Jobs(QObject):
    """Resultater leveres tilbake til Qt-tråden gjennom et signal."""
    finished=Signal(int,object,object)
    progress=Signal(int)
    def __init__(self,parent):
        super().__init__(parent);self.parent_window=parent;self.seq=0;self.pending={};self.closed=False
        self.finished.connect(self._done,Qt.ConnectionType.QueuedConnection)
    def run(self,fn,ok=None,fail=None,busy=None):
        if self.closed:return
        self.seq+=1; ident=self.seq;self.pending[ident]=(ok,fail,busy)
        if busy:busy.setEnabled(False)
        def worker():
            try:result,error=fn(),None
            except Exception as exc:result,error=None,exc
            if not self.closed:
                try:self.finished.emit(ident,result,error)
                except RuntimeError:pass
        threading.Thread(target=worker,name="GUI-jobb",daemon=True).start()
    @Slot(int,object,object)
    def _done(self,ident,result,error):
        callbacks=self.pending.pop(ident,None)
        if self.closed or callbacks is None:return
        ok,fail,busy=callbacks
        if busy:busy.setEnabled(True)
        try:
            if error is not None:
                (fail or self.parent_window.error)(error)
            elif ok:ok(result)
        except Exception as exc:self.parent_window.error(exc)


class Shell(QMainWindow):
    def __init__(self,title,role,icon):
        super().__init__();self.setWindowTitle(title);self.setMinimumSize(900,620);self.resize(1180,760)
        if PALETTE_WARNING:
            QTimer.singleShot(0,lambda:QMessageBox.warning(self,"Palett",PALETTE_WARNING))
        self.setStyleSheet(STYLE);self.setWindowIcon(QIcon(str(RESOURCE_DIR/icon)))
        root=QWidget()
        self.setCentralWidget(root)
        body=QVBoxLayout(root)
        body.setContentsMargins(8,8,8,4)
        body.setSpacing(4)
        outer=QHBoxLayout()
        body.addLayout(outer,1)
        side=QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(198)
        self.nav=QVBoxLayout(side)
        self.nav.setContentsMargins(8,14,8,8)
        self.nav.setSpacing(4)
        brand=QHBoxLayout()
        logo=label()
        logo.setPixmap(self.windowIcon().pixmap(32,32))
        brand.addWidget(logo)
        title_box=QVBoxLayout()
        title_box.setSpacing(0)
        title_box.addWidget(label("ECS","Brand"))
        title_box.addWidget(label("CONTROL "+role.upper(),"Group"))
        brand.addLayout(title_box,1)
        self.nav.addLayout(brand)
        self.stack=QStackedWidget()
        outer.addWidget(side)
        outer.addWidget(self.stack,1)
        self.buttons={}
        self.pages={}
        self.jobs=Jobs(self)
        strip=QFrame()
        strip.setObjectName("Strip")
        strip.setFixedHeight(35)
        body.addWidget(strip)
        cells=QHBoxLayout(strip)
        cells.setContentsMargins(5,3,5,3)
        cells.setSpacing(5)
        self.chips={}
        fields=[("server",4),("tcp",2),("link",3),("light",3),("audio",2),("mix",2)] if role=="Server" else [
            ("connection",2),("target",3),("remote",4)]
        for key,weight in fields:
            chip=StatusChip(strip)
            self.chips[key]=chip
            cells.addWidget(chip,weight)
        self.message_timer=QTimer(self)
        self.message_timer.setSingleShot(True)
        self.message_timer.timeout.connect(self.restore_status)
        self.last_key=fields[-1][0]
        self.last_state=("Klar",MUTED,"Klar")

    def indicator(self,key,text,color=MUTED,detail=""):
        state=(text,color,detail or text)
        if key==self.last_key:
            self.last_state=state
            if self.message_timer.isActive():return
        self.chips[key].set_status(*state)

    def restore_status(self):
        self.chips[self.last_key].set_status(*self.last_state)

    def page(self,name,summary=None):
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        w=QWidget();w.setObjectName("Page");layout=QVBoxLayout(w);layout.setContentsMargins(26,22,26,22);layout.setSpacing(14)
        layout.addWidget(label(name,"PageTitle"))
        if summary:layout.addWidget(label(summary,"Muted",True))
        scroll.setWidget(w);self.stack.addWidget(scroll)
        self.pages[name]=(scroll,layout)
        return layout

    def finish_nav(self):
        groups={"BETJENING":{"Oversikt":"grid","Lydkontroller":"play","Lysstyring":"sliders","Send MP3":"layers"},
                "OPPSETT":{"Database":"models","E-Link":"network"},
                "SYSTEM":{"Innstillinger":"settings","Logg":"monitor"}}
        for title,items in groups.items():
            self.nav.addSpacing(10)
            heading=label(title,"Group")
            heading.setIndent(6)
            self.nav.addWidget(heading)
            for name,kind in items.items():
                if name not in self.pages:continue
                nav=button(name,lambda checked=False,n=name:self.show_page(n),"Nav")
                nav.setCheckable(True)
                nav.setFixedHeight(37)
                nav.setIconSize(QSize(18,18))
                nav.kind=kind
                self.buttons[name]=nav
                self.nav.addWidget(nav)
        self.nav.addStretch(1)
        self.stop_audio=button("STOPP LYD",self.controls.stop_song,"StopAudio")
        self.stop_audio.setToolTip("Stopp lydklippet som spilles på serveren")
        self.stop_audio.setFixedHeight(46)
        self.nav.addWidget(self.stop_audio)

    def show_page(self,name):
        self.stack.setCurrentWidget(self.pages[name][0])
        for key,b in self.buttons.items():
            b.setChecked(key==name)
            b.setIcon(nav_icon(b.kind,COLORS["ACCENT"] if key==name else COLORS["NAV_MUTED"],18))

    def notice(self,message):
        self.chips[self.last_key].set_status(str(message),AMBER,str(message))
        self.message_timer.start(7000)
    def error(self,error):
        self.notice(error);QMessageBox.warning(self,"ECS",str(error))
    def show_result(self,value):
        if isinstance(value,int) and not isinstance(value,bool):
            self.notice({1:"Lydklipp lagt i kø",2:"Start avvist / lydklipp utilgjengelig",3:"Stopp forespurt",4:"Stopp avvist"}.get(value,str(value)))
        else:self.notice(str(value))


class SettingsPanel(QWidget):
    def __init__(self,parent,store,on_saved):
        super().__init__(parent);self.store=store;self.on_saved=on_saved;self.role=store.role
        self.fields={};self.current=copy.deepcopy(store.data)
        main=QVBoxLayout(self);main.setContentsMargins(0,0,0,0)
        self.tabs=QTabWidget();main.addWidget(self.tabs)
        def tab(title):
            widget=QWidget();layout=QVBoxLayout(widget);layout.setContentsMargins(14,14,14,14)
            self.tabs.addTab(widget,title);return layout
        def subsection(layout,title):
            w,f=group(title);layout.addWidget(w);return f
        general=tab("Generelt");f=subsection(general,"Oppstart og kortleser")
        self.field(f,"serial_port","COM-port (tom = automatisk)",line())
        self.field(f,"auto_start" if self.role=="Server" else "auto_connect","Oppstart",check("Start automatisk"))
        if self.role=="Server":
            f=subsection(general,"Fjernstart · TCP og E-Link")
            self.field(f,"godta_knapp","",check("Godta fjernstart fra knapp"))
            self.field(f,"godta_kort","",check("Godta fjernstart fra kort"))
            upload,layout=group("MP3-opplasting")
            general.addWidget(upload)
            self.upload_open=button("Godta MP3-opplasting i 5 min",lambda:parent.change_upload(True),"Primary")
            self.upload_close=button("Steng nå",lambda:parent.change_upload(False))
            self.upload_state=label("Stengt")
            layout.addRow(row(self.upload_open,self.upload_state,self.upload_close))
            layout.addRow(label("Krever aktiv TCP-server eller E-Link. Knappene virker med én gang.","Muted",True))
        general.addWidget(label("Lydklipp og database beholdes i brukerens datamappe. Konfigurasjon lagres lokalt.","Muted",True));general.addStretch()
        net=tab("Nettverk")
        if self.role=="Server":
            f=subsection(net,"Eksisterende TCP")
            self.field(f,"legacy_tcp_enabled","Server",check("Aktiver TCP-server"))
            self.field(f,"bind_host","Lytteadresse",line());self.field(f,"serverPort","TCP-port",spin(12000))
            net.addWidget(label("Legacy TCP har ikke autentisering. Bruk bare betrodd lokalnett, eller deaktiver TCP og bruk E-Link.","Muted",True))
            f=subsection(net,"UDP-broadcast");self.field(f,"broadcast_port","Port",spin(5005));self.field(f,"broadcast_ip","Broadcast-IP",line())
            light=tab("Lysstyring")
            f=subsection(light,"Valg av lysmotor");self.field(f,"LIGHT_SYSTEM","Lysmotor",combo(["QLC+","ELC+"]))
            f=subsection(light,"ELC+");self.field(f,"ELC_IP","Adresse",line());self.field(f,"ELC_PORT","TCP-port",spin(8765))
            key=line(secret=True);self.field(f,"ELC_API_KEY","API-nøkkel",key)
            f.addRow("",button("Vis / skjul nøkkel",lambda:key.setEchoMode(QLineEdit.EchoMode.Normal if key.echoMode()==QLineEdit.EchoMode.Password else QLineEdit.EchoMode.Password)))
            f=subsection(light,"QLC+");self.field(f,"QLC_IP","Adresse",line());self.field(f,"QLC_OSC_input_port","OSC-port",spin(7705));self.field(f,"QLC_web_port","Web-port",spin(9999))
            proj=line();self.fields["qlc_project"]=proj;f.addRow("Prosjekt",row(proj,button("Velg…",lambda:self.choose_project(proj))))
        else:
            f=subsection(net,"Serverforbindelse");self.field(f,"transport","Metode",combo(["TCP","E-Link"]))
            self.field(f,"server_host","Server-IP / vertsnavn",line());self.field(f,"server_port","TCP-port",spin(12000))
            net.addWidget(label("MP3-opplasting bruker valgt tilkoblingsmetode. E-Link kobler til via serverens E-Link-ID.","Muted",True))
        link=tab("E-Link");f=subsection(link,"Oppdagelse og tilkobling")
        if self.role=="Server": self.field(f,"elink_enabled","Status",check("Aktiver E-Link"))
        self.field(f,"elink_id","Egen ID",line())
        if self.role=="Client":
            self.field(f,"elink_server_id","Serverens ID",line())
        token=line(secret=True);self.field(f,"elink_token","Felles token (valgfritt)",token)
        f.addRow("",button("Vis / skjul token",lambda:token.setEchoMode(QLineEdit.EchoMode.Normal if token.echoMode()==QLineEdit.EchoMode.Password else QLineEdit.EchoMode.Password)))
        self.field(f,"elink_tcp_port","TCP-port",spin(15000));self.field(f,"elink_udp_port","Search-port (UDP)",spin(25001))
        self.field(f,"elink_broadcast_ip","Broadcast-IP",line())
        link.addWidget(label("Enheter kobler til med serverens ID. Search-porten må være lik for alle enheter som skal oppdage hverandre. Alle tilkoblede enheter kan bruke hele API-et uten token hvis feltet står tomt. Bruk bare et betrodd lokalnett. Token sendes ukryptert.","Muted",True))
        if self.role=="Server":
            f=subsection(link,"Broadcast til utganger")
            self.field(f,"elink_output_token","Utgangstoken (valgfritt)",line(secret=True))
            f.addRow(label("Broadcast sendes også som set_output til alle tilkoblede E-Link-enheter. Utgangs-ID må matche broadcast-navnet. Eventuelt utgangstoken sendes til alle disse enhetene; bruk et eget token, ikke serverens tilgangstoken.","Muted",True))
        link.addStretch()
        self.message=label("","Muted",True);main.addWidget(self.message)
        main.addLayout(row(button("Lagre innstillinger",self.save,"Primary"),button("Gjenopprett standard",self.reset,"Danger"),button("Last lagrede innstillinger",lambda:self.populate(self.store.data))))
        self.populate(store.data)

    def choose_project(self,w):
        path,_=QFileDialog.getOpenFileName(self,"Velg QLC+-prosjekt",w.text(),"QLC+ (*.qxw)")
        if path:w.setText(path)
    def field(self,form,key,title,w):
        self.fields[key]=w;form.addRow(title,w)
    def populate(self,data):
        self.current=copy.deepcopy(data)
        for k,w in self.fields.items():
            value=data[k]
            if isinstance(w,QCheckBox):w.setChecked(value)
            elif isinstance(w,QSpinBox):w.setValue(value)
            elif isinstance(w,QComboBox):w.setCurrentText(value)
            else:w.setText(str(value))
    def reset(self):
        if confirm(self,"Standardinnstillinger","Tilbakestill feltene? Du må lagre for å bruke dem."):
            self.populate(self.store.defaults)
    def collect(self):
        data=copy.deepcopy(self.current)
        for k,w in self.fields.items():
            if isinstance(w,QCheckBox):data[k]=w.isChecked()
            elif isinstance(w,QSpinBox):data[k]=w.value()
            elif isinstance(w,QComboBox):data[k]=w.currentText()
            else:data[k]=w.text().strip()
        return validate(data,self.role)
    def save(self):
        try:
            cfg=self.store.save(self.collect());self.current=copy.deepcopy(cfg)
            self.message.setText("Innstillinger lagret. "+self.on_saved(cfg))
        except Exception as exc:QMessageBox.warning(self,"Kunne ikke lagre",str(exc))


class SongFields:
    def __init__(self,form,with_action=False):
        self.song=combo([],editable=True);form.addRow("Lydklipp",self.song)
        self.vol=DoubleSpin();self.vol.setRange(0,1);self.vol.setSingleStep(.1);self.vol.setDecimals(2);self.vol.setValue(1)
        self.pause=check("Pause Spotify",True);self.scene=combo([],editable=True);self.broadcast=line()
        if with_action:
            self.action=combo(["Start","Stopp"]);form.addRow("Funksjon",self.action)
        else:self.action=None
        form.addRow("Volum",self.vol);form.addRow("Spotify",self.pause)
        form.addRow("Lysscene",self.scene);form.addRow("Broadcast",self.broadcast)
    def args(self,start=None):
        if start is None:start=self.action.currentText()=="Start" if self.action else True
        name=self.song.currentText().strip() or None
        if start and not name:raise ValueError("Velg et lydklipp")
        return [name,bool(start),self.vol.value(),self.pause.isChecked(),self.scene.currentText().strip(),self.broadcast.text().strip()]
    def fill(self,row):
        self.song.setCurrentText(str(row[3] or ""));self.action.setCurrentText("Start" if int(row[4]) else "Stopp")
        self.vol.setValue(float(row[5]));self.pause.setChecked(bool(int(row[6])))
        self.scene.setCurrentText(str(row[7] or ""));self.broadcast.setText(str(row[8] or ""))


class ControlPages:
    """Gjenbruk av avspilling og kortmodul i Server og Client."""
    def __init__(self,window,request,scan,refresh):
        self.window=window;self.request=request;self.scan=scan;self.rows=[]
        audio=window.page("Lydkontroller","Velg lydklipp og eventuelle lys- og broadcast-handlinger.")
        a,form=group("Musikkspiller");self.audio=SongFields(form)
        audio.addWidget(a);audio.addLayout(row(button("Start lydklipp",self.start_song,"Primary"),
                        button("Stopp",self.stop_song,"Danger"),button("Skann og spill",self.scan_play)))
        audio.addWidget(button("Oppdater lydklipp",refresh));audio.addStretch()
        cards=window.page("Database","Behandle RFID-kort og tilhørende lydklipp.")
        q,form=group("Kort");self.cid=line();self.cname=line();form.addRow("Kort-ID",self.cid);form.addRow("Navn",self.cname)
        self.card=SongFields(form,True);cards.addWidget(q)
        cards.addLayout(row(button("Skann kort",lambda:self.scan(lambda v:self.cid.setText(str(v)))),button("Lagre kort",self.save_card,"Primary"),button("Slett kort",self.delete_card,"Danger")))
        cards.addWidget(label("Lagrede kort","Section"))
        self.table=table(["ID","Kort-ID","Navn","Lydklipp","Start","Volum","Spotify","Scene","Broadcast"])
        self.table.setMinimumHeight(200);cards.addWidget(self.table)
        self.table.itemSelectionChanged.connect(self.selected)
        cards.addLayout(row(button("Oppdater kortliste",self.refresh_cards),button("Oppdater lydklipp",refresh),button("Tøm felter",self.clear_card)))
        cards.addStretch()
    def start_song(self):
        try:self.request("spill_sang",self.audio.args(),self.window.show_result)
        except Exception as e:self.window.error(e)
    def stop_song(self):
        self.request("spill_sang",[None,False,1,False,"",""],self.window.show_result)
    def scan_play(self):
        self.scan(lambda card:self.request("spill_sang_fra_kort",["min_database.db",str(card)],self.window.show_result))
    def save_card(self):
        try:
            cid,name=self.cid.text().strip(),self.cname.text().strip()
            if not cid or not name:raise ValueError("Kort-ID og navn kreves")
            args=["min_database.db",cid,name,*self.card.args()]
            self.request("save_card",args,lambda value:(self.window.show_result(value),self.refresh_cards()))
        except Exception as e:self.window.error(e)
    def delete_card(self):
        cid,name=self.cid.text().strip(),self.cname.text().strip()
        if not cid and not name:return self.window.error("Velg et kort eller oppgi ID/navn")
        if confirm(self.window,"Slett kort",f"Slett kortet {cid or name}?"):
            self.request("delete_card",["min_database.db",cid,name],lambda value:(self.window.show_result(value),self.refresh_cards()))
    def refresh_cards(self):
        self.request("get_database",["min_database.db"],self.show_rows)
    def show_rows(self,rows):
        if isinstance(rows,list) and len(rows)==2 and rows[0]=="OK":rows=rows[1]
        if not isinstance(rows,list):return self.window.error("Ugyldig databasesvar")
        self.rows=rows;put_rows(self.table,rows)
    def selected(self):
        i=self.table.currentRow()
        if not 0<=i<len(self.rows):return
        r=self.rows[i];self.cid.setText(str(r[1]));self.cname.setText(str(r[2]));self.card.fill(r)
    def clear_card(self):
        self.table.clearSelection();self.cid.clear();self.cname.clear()
    def songs(self,values):
        if not isinstance(values,list):return
        for fields in (self.audio,self.card):update_combo(fields.song,values)
    def scenes(self,values):
        for fields in (self.audio,self.card):update_combo(fields.scene,values)
