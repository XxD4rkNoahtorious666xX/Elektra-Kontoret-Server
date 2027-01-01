"""Delt Qt-grensesnitt, widgets, innstillinger og asynkrone oppgaver."""
from __future__ import annotations
import copy
import threading
import traceback
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Slot, Qt, QTimer, QPropertyAnimation, QEasingCurve, QEvent
from PySide6.QtGui import QIcon, QTextCursor
from PySide6.QtWidgets import (
    QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QFormLayout,
    QLabel,QPushButton,QStackedWidget,QScrollArea,QFrame,QLineEdit,QSpinBox,QDoubleSpinBox,
    QComboBox,QCheckBox,QTabWidget,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,
    QPlainTextEdit,QDialog,QDialogButtonBox,QListWidget,QListWidgetItem,QFileDialog,
    QMessageBox,QGroupBox,QProgressBar,QToolButton,QGraphicsOpacityEffect
)
from eks_config import RESOURCE_DIR, validate
from theme import COLORS, STYLE, PALETTE_WARNING
from eks_chrome import StatusChip, AmbientPage, NavMarker, TileList, icon as nav_icon
from eks_fx import install_panel, PageEntrance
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
    layout.setSpacing(10);install_panel(w);return w,layout


def card(title,value="—"):
    w=QFrame();w.setObjectName("Card");l=QVBoxLayout(w);l.setContentsMargins(16,12,16,12)
    l.addWidget(label(title,"Muted"));v=label(value,"Metric",True);l.addWidget(v);install_panel(w);return w,v


def set_status(widget,text,color=MUTED):
    widget.setText(text);widget.setStyleSheet(f"color:{color}; font-weight:600")


def logbox():
    w=QPlainTextEdit();w.setReadOnly(True);w.document().setMaximumBlockCount(2000);return w


def set_log(widget,text,*,follow=True):
    old=widget.toPlainText()
    if old==text:return True
    cursor=widget.textCursor()
    if not follow and cursor.hasSelection():return False
    bar=widget.verticalScrollBar()
    previous=bar.value()
    # Keep the previously viewed lines in place when newer lines arrive.
    first=old.splitlines()[0] if old else ""
    offset=text.find(first) if first else -1
    extra=text[:offset].count("\n") if offset>=0 else 0
    widget.setPlainText(text)
    if follow or previous==0:widget.moveCursor(QTextCursor.MoveOperation.Start)
    else:bar.setValue(min(bar.maximum(),previous+extra))
    return True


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
    if w.isEditable():w.setEditText(old)
    else:w.setCurrentIndex(w.findText(old))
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
        self.sidebar=side;self.nav_marker=NavMarker(side);self.selected_nav=None
        self.entrance=PageEntrance(self)
        side.installEventFilter(self)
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
        self.status_message=label("", "Muted",True)
        self.status_message.hide();body.insertWidget(body.count()-1,self.status_message)
        self.message_timer=QTimer(self)
        self.message_timer.setSingleShot(True)
        self.message_timer.timeout.connect(self.restore_status)
        self.last_key=fields[-1][0]
        self.last_state=("Klar",MUTED,"Klar")

    def indicator(self,key,text,color=MUTED,detail=""):
        state=(text,color,detail or text)
        if key==self.last_key:
            self.last_state=state

        self.chips[key].set_status(*state)

    def restore_status(self):
        self.status_message.hide()
        self.chips[self.last_key].set_status(*self.last_state)

    def page(self,name,summary=None):
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        w=AmbientPage();w.setObjectName("Page");layout=QVBoxLayout(w);layout.setContentsMargins(26,22,26,22);layout.setSpacing(14)
        layout.addWidget(label(name,"PageTitle"))
        if summary:layout.addWidget(label(summary,"Muted",True))
        scroll.setWidget(w);self.stack.addWidget(scroll)
        self.pages[name]=(scroll,layout)
        return layout

    def finish_nav(self):
        groups={"BETJENING":{"Oversikt":"grid","Lydkontroller":"play","Lysstyring":"sliders","Send MP3":"layers"},
                "OPPSETT":{"Database":"rfid","E-Link":"network"},
                "SYSTEM":{"Innstillinger":"settings","Logg":"monitor"}}
        for title,items in groups.items():
            self.nav.addSpacing(10)
            heading=label(title,"Group")
            heading.setIndent(6)
            self.nav.addWidget(heading)
            for name,kind in items.items():
                if name not in self.pages:continue
                nav=button({"Lydkontroller":"Lydavspilling","Database":"RFID-kort","Logg":"Hendelseslogg"}.get(name,name),lambda checked=False,n=name:self.show_page(n),"Nav")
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

    def eventFilter(self,watched,event):
        if watched is getattr(self,"sidebar",None) and event.type()==QEvent.Type.Resize:
            QTimer.singleShot(0,self.align_nav)
        return super().eventFilter(watched,event)
    def align_nav(self):
        if self.selected_nav in self.buttons:
            self.nav_marker.move_to(self.buttons[self.selected_nav],False)
    def show_page(self,name):
        target=self.pages[name][0]
        old=self.stack.currentWidget()
        if old is not target:self.entrance.stop()
        self.stack.setCurrentWidget(target)
        previous=self.selected_nav;self.selected_nav=name
        for key,b in self.buttons.items():
            b.setChecked(key==name)
            b.setIcon(nav_icon(b.kind,COLORS["ACCENT"] if key==name else COLORS["NAV_MUTED"],18))
        if name in self.buttons:self.nav_marker.move_to(self.buttons[name],previous is not None and previous!=name)
        if old is not target and self.isVisible():
            self.entrance.start(self.pages[name][1])
    def notice(self,message):
        self.status_message.setText(str(message));self.status_message.show()
        self.message_timer.start(7000)
    def error(self,error):
        self.notice(error);QMessageBox.warning(self,"ECS",str(error))
    def show_result(self,value):
        if isinstance(value,int) and not isinstance(value,bool):
            self.notice({1:"Lydklipp lagt i kø",2:"Start avvist / lydklipp utilgjengelig",3:"Stopp forespurt",4:"Stopp avvist"}.get(value,str(value)))
        elif isinstance(value,bool):self.notice("Utført" if value else "Kommando avvist")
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
        def advanced(layout,title="Avanserte innstillinger"):
            toggle=QToolButton();toggle.setText(title);toggle.setCheckable(True)
            toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            toggle.setArrowType(Qt.ArrowType.RightArrow);layout.addWidget(toggle)
            box,form=group("");layout.addWidget(box);box.hide()
            def show(visible):
                box.setVisible(visible);toggle.setArrowType(Qt.ArrowType.DownArrow if visible else Qt.ArrowType.RightArrow)
            toggle.toggled.connect(show)
            return form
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
            f=subsection(net,"TCP-server")
            self.field(f,"legacy_tcp_enabled","Server",check("Aktiver TCP-server"))
            self.field(f,"serverPort","TCP-port",spin(12000))
            net.addWidget(label("Legacy TCP har ikke autentisering. Bruk bare betrodd lokalnett, eller deaktiver TCP og bruk E-Link.","Muted",True))
            f=advanced(net);self.field(f,"bind_host","Lytteadresse",line());self.field(f,"broadcast_port","UDP-broadcast-port",spin(5005));self.field(f,"broadcast_ip","Broadcast-IP",line())
            light=tab("Lysstyring")
            f=subsection(light,"Valg av lysmotor");self.field(f,"LIGHT_SYSTEM","Lysmotor",combo(["Ingen","QLC+","ELC+"]))
            f=subsection(light,"ELC+");elc_group=f.parentWidget();self.field(f,"ELC_IP","Adresse",line());self.field(f,"ELC_PORT","TCP-port",spin(8765))
            key=line(secret=True);self.field(f,"ELC_API_KEY","API-nøkkel",key)
            f.addRow("",button("Vis / skjul nøkkel",lambda:key.setEchoMode(QLineEdit.EchoMode.Normal if key.echoMode()==QLineEdit.EchoMode.Password else QLineEdit.EchoMode.Password)))
            f=subsection(light,"QLC+");qlc_group=f.parentWidget();self.field(f,"QLC_IP","Adresse",line());self.field(f,"QLC_OSC_input_port","OSC-port",spin(7705));self.field(f,"QLC_web_port","Web-port",spin(9999))
            proj=line();self.fields["qlc_project"]=proj;f.addRow("Prosjekt",row(proj,button("Velg…",lambda:self.choose_project(proj))))
            def light_mode(mode):
                elc_group.setVisible(mode=="ELC+");qlc_group.setVisible(mode=="QLC+")
            self.fields["LIGHT_SYSTEM"].currentTextChanged.connect(light_mode)
            self.update_light_mode=light_mode
            light.addStretch()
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
        self.field(f,"elink_udp_port","Search-port (UDP)",spin(25001))
        f=advanced(link);self.field(f,"elink_tcp_port","TCP-port",spin(15000));self.field(f,"elink_broadcast_ip","Broadcast-IP",line())
        link.addWidget(label("Enheter kobler til med serverens ID. Search-porten må være lik for alle enheter som skal oppdage hverandre. Uten token har alle tilkoblede enheter API-tilgang. Bruk et betrodd lokalnett; token sendes ukryptert.","Muted",True))
        if self.role=="Server":
            f=subsection(link,"Broadcast til utganger")
            self.field(f,"elink_output_token","Utgangstoken (valgfritt)",line(secret=True))
            f.addRow(label("Broadcast sendes som set_output til alle tilkoblede enheter. Bruk samme utgangs-ID som broadcast-navnet. Utgangstoken sendes til alle; ikke bruk serverens tilgangstoken.","Muted",True))
        link.addStretch()
        self.message=label("","Muted",True);main.addWidget(self.message)
        main.addLayout(row(button("Lagre innstillinger",self.save,"Primary"),button("Gjenopprett standard",self.reset,"Danger"),button("Last lagrede innstillinger",lambda:self.populate(self.store.data))))
        self.populate(store.data)
        if self.role=="Server":self.update_light_mode(self.fields["LIGHT_SYSTEM"].currentText())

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
    """Optional song actions, with wire values preserved (volume 0–1)."""
    def __init__(self,form,with_action=False):
        self.form=form;self.action=combo(["Start lydklipp","Stopp lydklipp"]) if with_action else None
        if self.action:form.addRow("Handling",self.action)
        self.song=combo([],editable=True);self.song.lineEdit().setPlaceholderText("Velg lydklipp")
        form.addRow("Lydklipp",self.song)
        self.vol=spin(100,0,100);self.vol.setSuffix(" %")
        self.pause=check("Pause Spotify",True)
        self.use_scene=check("Aktiver lys under avspilling")
        self.scene=combo([],editable=True);self.scene.lineEdit().setPlaceholderText("Velg sekvens eller Flash / OSC-adresse")
        self.use_broadcast=check("Send ekstra broadcast")
        self.broadcast=line();self.broadcast.setPlaceholderText("Utgangens ID / broadcast-navn")
        form.addRow("Volum",self.vol);form.addRow("",self.pause)
        form.addRow("",self.use_scene);form.addRow("Lysscene",self.scene)
        form.addRow("",self.use_broadcast);form.addRow("Navn",self.broadcast)
        self.takeover_hint=label("Takeover sendes automatisk ved start og stopp.","Muted",True)
        form.addRow(self.takeover_hint)
        self.use_scene.toggled.connect(self.update_visibility)
        self.use_broadcast.toggled.connect(self.update_visibility)
        if self.action:self.action.currentIndexChanged.connect(self.update_visibility)
        self.update_visibility()
    def update_visibility(self,*_):
        start=self.action is None or self.action.currentIndex()==0
        for widget in (self.vol,self.pause,self.use_scene,self.use_broadcast,self.takeover_hint):
            self.form.setRowVisible(widget,start)
        self.form.setRowVisible(self.scene,start and self.use_scene.isChecked())
        self.form.setRowVisible(self.broadcast,start and self.use_broadcast.isChecked())
        self.form.labelForField(self.song).setText("Lydklipp" if start else "Lydklipp (tomt = alle)")
    def args(self,start=None):
        if start is None:start=self.action is None or self.action.currentIndex()==0
        name=self.song.currentText().strip() or None
        if start and not name:raise ValueError("Velg et lydklipp")
        scene=self.scene.currentText().strip() if start and self.use_scene.isChecked() else ""
        event=self.broadcast.text().strip() if start and self.use_broadcast.isChecked() else ""
        if start and self.use_scene.isChecked() and not scene:raise ValueError("Velg en lysscene, eller fjern avkrysningen.")
        if start and self.use_broadcast.isChecked() and not event:raise ValueError("Oppgi broadcast-navnet, eller fjern avkrysningen.")
        return [name,bool(start),self.vol.value()/100,self.pause.isChecked() if start else False,scene,event]
    def fill(self,record):
        self.song.setEditText(str(record[3] or ""));self.action.setCurrentIndex(0 if int(record[4]) else 1)
        self.vol.setValue(round(float(record[5])*100));self.pause.setChecked(bool(int(record[6])))
        self.scene.setEditText(str(record[7] or ""));self.use_scene.setChecked(bool(record[7]))
        self.broadcast.setText(str(record[8] or ""));self.use_broadcast.setChecked(bool(record[8]))
        self.update_visibility()


class ControlPages:
    """Serverens lokale operatørverktøy. Ingen endring av nettverksprotokollen."""
    def __init__(self,window,request,scan,refresh):
        self.window=window;self.request=request;self.scan=scan;self.rows=[];self.visible_rows=[]
        self.song_values=[];self.scene_values=[];self.dialog=None;self.running=False
        self.card_busy=False
        audio=window.page("Lydkontroller")
        audio.itemAt(0).widget().setText("Lydavspilling")
        a,form=group("Lydklipp");self.audio=SongFields(form)
        audio.addWidget(a)
        self.play_status=label("Start serveren for å spille av lyd.","Muted",True);audio.addWidget(self.play_status)
        self.play_btn=button("Spill lydklipp",self.start_song,"Primary")
        self.stop_btn=button("Stopp",self.stop_song,"Danger")
        self.scan_btn=button("Skann og spill",self.scan_play)
        audio.addLayout(row(self.play_btn,self.stop_btn,self.scan_btn))
        self.refresh_btn=button("Oppdater lydklipp",refresh)
        audio.addLayout(row(self.refresh_btn,button("Åpne lydklippmappe",window.open_songs)));audio.addStretch()
        cards=window.page("Database");cards.itemAt(0).widget().setText("RFID-kort")
        self.search=line();self.search.setPlaceholderText("Søk på navn, kort-ID eller lydklipp")
        self.search.textChanged.connect(self.filter_rows)
        self.new_btn=button("Nytt kort",lambda:self.open_card(),"Primary")
        cards.addLayout(row(self.search,self.new_btn))
        self.tiles=TileList();self.tiles.empty_text="Start serveren for å hente kortene.";self.tiles.setMinimumHeight(280);cards.addWidget(self.tiles,1)
        self.tiles.itemSelectionChanged.connect(self.update_actions)
        self.tiles.itemDoubleClicked.connect(lambda *_:self.edit_card())
        self.card_status=label("Start serveren for å hente kortene.","Muted",True);cards.addWidget(self.card_status)
        self.edit_btn=button("Rediger",self.edit_card);self.test_btn=button("Test kort",self.test_card)
        self.delete_btn=button("Slett",self.delete_card,"Danger")
        self.cards_refresh=button("Oppdater",lambda:self.window.refresh_cards())
        cards.addLayout(row(self.edit_btn,self.test_btn,self.delete_btn,self.cards_refresh))
        self.set_running(False,False,False)
    def set_running(self,running,audio,active,phase="",error=""):
        self.running=running
        self.play_btn.setEnabled(running and audio and not active)
        self.stop_btn.setEnabled(running and active)
        self.scan_btn.setEnabled(running and audio and not active and not self.window.scan_busy)
        self.refresh_btn.setEnabled(running)
        self.new_btn.setEnabled(running and not self.card_busy)
        self.cards_refresh.setEnabled(running)
        self.play_status.setText(error or (phase if active else "Klar til avspilling" if running and audio else "Lydmotoren er ikke klar" if running else "Start serveren for å spille av lyd."))
        self.update_actions()
        if not running:self.card_status.setText("Start serveren for å hente kortene.")
        elif self.window.cards_error:self.card_status.setText(self.window.cards_error)
        elif not self.rows:self.card_status.setText("Ingen registrerte kort" if self.window.cards_loaded else "Henter kort …")
        empty="Start serveren for å hente kortene." if not running else "Ingen kort matcher søket." if self.rows else "Opprett et nytt kort for å knytte det til et lydklipp." if self.window.cards_loaded else "Henter kort …"
        if self.tiles.empty_text!=empty:self.tiles.empty_text=empty;self.tiles.viewport().update()
    def start_song(self):
        try:self.request("spill_sang",self.audio.args())
        except Exception as e:self.window.error(e)
    def stop_song(self):
        self.request("spill_sang",[None,False,1,False,"",""])
    def scan_play(self):
        self.scan(lambda card:self.request("spill_sang_fra_kort",["min_database.db",str(card)]))
    def selected(self):
        i=self.tiles.currentRow()
        return self.visible_rows[i] if 0<=i<len(self.visible_rows) and self.tiles.selectedItems() else None
    def update_actions(self):
        enabled=self.running and self.selected() is not None and not self.card_busy
        for w in (self.edit_btn,self.test_btn,self.delete_btn):w.setEnabled(enabled)
    def filter_rows(self,*_):
        selected=self.selected()
        query=self.search.text().strip().casefold()
        self.visible_rows=[r for r in self.rows if query in " ".join(str(x or "") for x in r[1:]).casefold()]
        self.tiles.set_tiles([dict(key=r[1],title=str(r[2]),subtitle=f"ID: {r[1]}",
                                   detail=("Spill · "+str(r[3] or "Ingen lydfil")) if r[4] else ("Stopp · "+str(r[3] or "Aktivt lydklipp")),icon="rfid")
                              for r in self.visible_rows],selected[1] if selected else None)
        self.update_actions()
        if self.rows:self.tiles.empty_text="Ingen kort matcher søket.";self.tiles.viewport().update()
        self.card_status.setText(f"{len(self.visible_rows)} av {len(self.rows)} kort" if self.rows else "Ingen registrerte kort")
    def show_rows(self,rows):
        if isinstance(rows,list) and len(rows)==2 and rows[0]=="OK":rows=rows[1]
        if not isinstance(rows,list):return self.window.error("Ugyldig databasesvar")
        if self.rows!=rows:self.rows=rows;self.filter_rows()
    def edit_card(self):
        record=self.selected()
        if record:self.open_card(record)
    def open_card(self,record=None):
        if not self.running or self.dialog is not None:return
        dlg=QDialog(self.window);dlg.setWindowTitle("Rediger RFID-kort" if record else "Nytt RFID-kort");dlg.resize(560,520)
        layout=QVBoxLayout(dlg)
        box,form=group("Kort og handling");layout.addWidget(box)
        cid=line(str(record[1]) if record else "");cid.setReadOnly(record is not None)
        cid.setPlaceholderText("Skann kort eller skriv ID")
        scan_btn=button("Skann kort")
        scan_state=label("","Muted",True)
        def do_scan():
            scan_btn.setEnabled(False);scan_state.setText("Hold kortet mot leseren (5 sekunder) …")
            def scanned(value):
                if self.dialog is dlg:cid.setText(str(value));scan_state.setText("Kort lest");scan_btn.setEnabled(True)
            def failed(error):
                if self.dialog is dlg:scan_state.setText(str(error));scan_btn.setEnabled(True)
            self.scan(scanned,failed)
        scan_btn.clicked.connect(do_scan)
        form.addRow("Kort-ID",row(cid,scan_btn) if record is None else cid)
        if record is None:form.addRow(scan_state)
        name=line(str(record[2]) if record else "");form.addRow("Navn",name)
        fields=SongFields(form,True)
        update_combo(fields.song,self.song_values);update_combo(fields.scene,self.scene_values)
        if record:fields.fill(record)
        feedback=label("","Muted",True);layout.addWidget(feedback)
        actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        actions.button(QDialogButtonBox.StandardButton.Save).setText("Lagre kort")
        actions.button(QDialogButtonBox.StandardButton.Cancel).setText("Avbryt")
        layout.addWidget(actions)
        def save():
            if not cid.text().strip() or not name.text().strip():feedback.setText("Kort-ID og navn må fylles ut.");return
            try:args=["min_database.db",cid.text().strip(),name.text().strip(),*fields.args()]
            except ValueError as exc:feedback.setText(str(exc));return
            actions.setEnabled(False);feedback.setText("Lagrer …")
            def ok(value):
                self.window.notice(value)
                if self.dialog is dlg:dlg.accept()
                self.window.refresh_cards()
            def fail(error):
                if self.dialog is dlg:feedback.setText(str(error));actions.setEnabled(True)
            self.request("edit_card_local" if record else "create_card_local",args,ok,fail)
        actions.accepted.connect(save);actions.rejected.connect(dlg.reject)
        self.dialog=dlg
        dlg.finished.connect(lambda *_:setattr(self,"dialog",None));dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.open()
    def delete_card(self):
        record=self.selected()
        if not record:return
        if confirm(self.window,"Slett kort",f"Slett kortet «{record[2]}» ({record[1]})?"):
            self.card_busy=True;self.update_actions()
            def done(value):
                self.card_busy=False;self.window.notice(value);self.window.refresh_cards()
            def fail(error):self.card_busy=False;self.window.error(error)
            # Never fall back to a possibly unrelated name.
            self.request("delete_card",["min_database.db",str(record[1]),""],done,fail)
    def test_card(self):
        record=self.selected()
        if record and confirm(self.window,"Test RFID-kort",f"Utføre handlingen til «{record[2]}» nå?"):
            self.request("spill_sang_fra_kort",["min_database.db",str(record[1])])
    def songs(self,values):
        if not isinstance(values,list):return
        self.song_values=values;update_combo(self.audio.song,values)
    def scenes(self,values):
        self.scene_values=values;update_combo(self.audio.scene,values)
