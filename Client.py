"""Elektra Control Client – native PySide6 GUI, TCP eller E-Link."""
from __future__ import annotations
import sys
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QFileDialog,QProgressBar
from eks_config import ConfigStore
from eks_protocol import TcpClient,LinkClient
from eks_ui import (Shell,SettingsPanel,ControlPages,group,card,label,button,row,line,spin,
                    set_status,logbox,set_log,GREEN,RED,MUTED,read_manual)
from les_fra_esp import les_fra_esp


class ClientWindow(Shell):
    def __init__(self,store=None):
        super().__init__("Elektra Control Client","Client","ELC_client.ico")
        self.store=store or ConfigStore("Client");self.cfg=self.store.load()
        self.transport=None;self.connected_cfg=None;self.busy=False;self.logs=[]
        home=self.page("Oversikt")
        status,self.status=card("Forbindelse","Frakoblet");home.addWidget(status)
        self.target=label("—","Muted",True);home.addWidget(self.target)
        self.connect_btn=button("Koble til",self.connect,"Primary")
        self.disconnect_btn=button("Koble fra",self.disconnect,"Danger");self.disconnect_btn.setEnabled(False)
        home.addLayout(row(self.connect_btn,self.disconnect_btn,button("Innstillinger",lambda:self.show_page("Innstillinger"))))
        self.remote=label("Serverstatus ukjent","Metric",True);g,f=group("Serverstatus");f.addRow(self.remote);home.addWidget(g)
        home.addWidget(label("Siste hendelser","Section"));self.recent=logbox();self.recent.setMinimumHeight(170);home.addWidget(self.recent);home.addStretch()
        self.controls=ControlPages(self,self.request,self.scan,self.refresh_songs)
        light=self.page("Lysstyring","Sender manuelle kommandoer til lysmotoren som er valgt på serveren.")
        g,f=group("Manuell lyskommando"); self.light_name=line();self.light_value=spin(255,0,255)
        f.addRow("API-navn / OSC-adresse",self.light_name);f.addRow("Verdi",self.light_value);light.addWidget(g)
        light.addLayout(row(button("Send",self.send_light,"Primary"),button("Aktiver / 255",lambda:self.send_light(255)),button("Deaktiver / 0",lambda:self.send_light(0))))
        light.addStretch()
        mp3=self.page("Send MP3","MP3 lastes opp gjennom den eksisterende TCP-protokollen. Serveren må tillate MP3-mottak.")
        self.upload_info=label("Ukjent status","Muted",True)
        mp3.addWidget(self.upload_info)
        g,f=group("Fil");self.file=line();f.addRow("MP3",row(self.file,button("Velg…",self.choose_file)))
        self.upload_progress=QProgressBar();self.upload_progress.setRange(0,100);f.addRow("Fremdrift",self.upload_progress);mp3.addWidget(g)
        self.upload_btn=button("Send MP3-fil",self.upload,"Primary");mp3.addWidget(self.upload_btn);mp3.addWidget(button("Oppdater lydklipp",self.refresh_songs));mp3.addStretch()
        self.jobs.progress.connect(self.upload_progress.setValue)
        settings=self.page("Innstillinger","Lagre serveradresse, transport og kortleser. Ingen konfigurasjonsfil må redigeres.")
        self.settings=SettingsPanel(self,self.store,self.saved);settings.addWidget(self.settings);settings.addWidget(button("Client manual",lambda:read_manual(self)));settings.addStretch()
        logs=self.page("Logg");self.logview=logbox();self.logview.setMinimumHeight(460);logs.addWidget(self.logview,1)
        self.finish_nav();self.show_page("Oversikt");self.update_target()
        self.poll_pending=False
        self.poll=QTimer(self);self.poll.timeout.connect(self.poll_status);self.poll.start(4000)
        if self.store.notice:self.notice(self.store.notice)
        if self.cfg["auto_connect"]:QTimer.singleShot(100,self.connect)
    def log(self,msg):
        self.logs.insert(0,f"{datetime.now():%H:%M:%S}; [Client] {msg}");del self.logs[2000:]
        set_log(self.logview,"\n".join(self.logs));set_log(self.recent,"\n".join(self.logs[:5]))
    def error(self,error):
        self.log(str(error));super().error(error)
    def connection_state(self,text,color):
        set_status(self.status,text,color)
        self.indicator("connection",text,color)

    def update_target(self):
        cfg=self.connected_cfg or self.store.data
        self.target.setText(f"E-Link → {cfg['elink_server_id']} · {cfg['elink_id']}" if cfg["transport"]=="E-Link" else f"TCP → {cfg['server_host']}:{cfg['server_port']}")
        self.stop_audio.setEnabled(self.transport is not None)
        self.indicator("target",self.target.text())
        if self.transport is None:
            self.upload_info.setText("Koble til serveren for å se om MP3-mottak er åpent.")
            self.connection_state("Frakoblet",MUTED)
            self.indicator("remote","Serverstatus ukjent")
        else:
            self.indicator("remote","Henter serverstatus …")
    def saved(self,cfg):
        self.cfg=cfg;self.update_target()
        return "Koble fra og til igjen for å bruke endringene." if self.transport else "Klar til tilkobling."
    def connect(self):
        if self.busy or self.transport:return
        self.busy=True;cfg=self.store.data.copy();self.connect_btn.setEnabled(False)
        self.connection_state("Kobler til …",MUTED)
        def worker():
            transport=LinkClient(cfg) if cfg["transport"]=="E-Link" else TcpClient(cfg["server_host"],cfg["server_port"])
            try:return transport,transport.request("get_lydklipp",[])
            except Exception:
                if isinstance(transport,LinkClient):transport.close()
                raise
        def done(result):
            self.busy=False;self.transport,songs=result;self.connected_cfg=cfg;self.disconnect_btn.setEnabled(True)
            self.controls.songs(songs);self.connection_state("Tilkoblet",GREEN);self.update_target();self.log("Tilkoblet");self.poll_status()
        def fail(error):
            self.busy=False;self.connect_btn.setEnabled(True);self.connection_state("Frakoblet",RED);self.error(error)
        self.jobs.run(worker,done,fail)
    def disconnect(self):
        if self.busy or self.transport is None:return
        old=self.transport;self.transport=None;self.connected_cfg=None;self.connect_btn.setEnabled(True);self.disconnect_btn.setEnabled(False)
        self.connection_state("Frakoblet",MUTED);self.remote.setText("Serverstatus ukjent");self.update_target()
        if isinstance(old,LinkClient):self.jobs.run(old.close,lambda _:self.log("Frakoblet"))
        else:self.log("Frakoblet")
    def request(self,command,args,callback=None):
        if self.transport is None:return self.error("Koble til serveren først.")
        transport=self.transport;self.log("Sendt: "+command)
        def done(value):
            if transport is not self.transport:return
            self.log("Svar: "+command);self.connection_state("Tilkoblet",GREEN)
            if callback:callback(value)
        def fail(e):
            if transport is self.transport:self.connection_state("Ingen respons",RED);self.error(e)
        self.jobs.run(lambda:transport.request(command,args),done,fail)
    def refresh_songs(self):self.request("get_lydklipp",[],self.controls.songs)
    def poll_status(self):
        if self.transport is None or self.poll_pending:return
        transport=self.transport;self.poll_pending=True
        def done(st):
            self.poll_pending=False
            if transport is not self.transport:return
            self.connection_state("Tilkoblet",GREEN)
            if isinstance(st,dict):self.remote.setText(str(st.get("sang") or "Ingen lydklipp spilles")+" · "+str(st.get("lys_system","")))
            else:self.remote.setText("Serveren støtter ikke statusoversikt")
            remaining=st.get("mp3_seconds") if isinstance(st,dict) else None
            if type(remaining) is int:
                set_status(self.upload_info,f"MP3-mottak åpent · ca. {remaining//60:02d}:{remaining%60:02d} igjen" if remaining else "MP3-mottak er stengt. Åpne det under Innstillinger → Generelt på serveren.",GREEN if remaining else MUTED)
            else:set_status(self.upload_info,"Serveren oppgir ikke status for MP3-mottak.")
            self.indicator("remote",self.remote.text(),GREEN if isinstance(st,dict) else MUTED)
        def fail(e):
            self.poll_pending=False
            if transport is self.transport:
                set_status(self.upload_info,"Status for MP3-mottak er ukjent.")
                self.remote.setText("Status utilgjengelig: "+str(e))
                self.indicator("remote",self.remote.text(),RED)
        self.jobs.run(lambda:transport.request("get_status",[]),done,fail)
    def scan(self,callback):
        self.notice("Venter på kort …");self.jobs.run(lambda:les_fra_esp(self.cfg["serial_port"]),callback)
    def send_light(self,value=None):
        if not self.light_name.text().strip():return self.error("Oppgi navn eller OSC-adresse")
        self.request("light_input",[self.light_name.text().strip(),self.light_value.value() if value is None else value],self.show_result)
    def choose_file(self):
        path,_=QFileDialog.getOpenFileName(self,"Velg MP3","","MP3 (*.mp3)")
        if path:self.file.setText(path)
    def upload(self):
        if self.transport is None:return self.error("Koble til serveren først.")
        cfg=self.connected_cfg;path=self.file.text()
        tcp=TcpClient(cfg["server_host"],cfg["server_port"])
        self.upload_progress.setValue(0)
        self.jobs.run(lambda:tcp.upload(path,lambda v:self.jobs.progress.emit(v)),
                      lambda v:(self.notice(v),self.log(str(v)),self.refresh_songs()),busy=self.upload_btn)
    def closeEvent(self,event):
        self.jobs.closed=True
        if isinstance(self.transport,LinkClient):
            try:self.transport.close()
            except Exception:pass
        event.accept()


def main():
    app=QApplication(sys.argv);app.setApplicationName("Elektra Control Client")
    w=ClientWindow();w.showMaximized();return app.exec()


if __name__=="__main__":raise SystemExit(main())
