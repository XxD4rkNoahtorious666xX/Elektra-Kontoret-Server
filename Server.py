"""Elektra Control Server – native PySide6 GUI."""
from __future__ import annotations
import os
import socket
import shutil
import subprocess
import sys
from pathlib import Path
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtNetwork import QNetworkInterface, QAbstractSocket
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog, QProgressBar
from eks_config import ConfigStore, DATA_ROOT, RESOURCE_DIR
from eks_core import ServerCore
from eks_ui import (Shell,SettingsPanel,ControlPages,card,group,label,button,row,line,spin,
                    combo,table,put_rows,set_log,logbox,update_combo,set_status,GREEN,RED,MUTED,AMBER,
                    read_manual,confirm)
from les_fra_esp import les_fra_esp


class ServerWindow(Shell):
    def __init__(self,store=None):
        super().__init__("Elektra Control Server","Server","ELC_server.ico")
        self.store=store or ConfigStore("Server");self.cfg=self.store.load()
        self.core=None;self.transition=False;self.want_close=False;self.allow_close=False
        self.last_snapshot={};self.last_log_version=None;self.history=[];self.peer_rows=None
        self.song_signature=None;self.last_scenes=None
        home=self.page("Oversikt")
        self.start_btn=button("Start server",self.start,"Primary"); self.stop_btn=button("Stopp server",self.stop,"Danger")
        self.stop_btn.setEnabled(False);home.addLayout(row(self.start_btn,self.stop_btn,button("Innstillinger",lambda:self.show_page("Innstillinger"))))
        self.address_timer=QTimer(self)
        self.address_timer.timeout.connect(self.update_addresses)
        self.address_timer.start(5000)
        self.address_config=None
        metrics=[]
        for title in ("TCP-server","E-Link","Lysstyring","Lydmotor"):
            w,v=card(title,"Av");metrics.append(w)
            if title=="TCP-server":self.tcp_status=v
            elif title=="E-Link":self.link_status=v
            elif title=="Lysstyring":self.light_status=v
            else:self.audio_status=v
        for metric in metrics:metric.setMinimumHeight(96)
        home.addLayout(row(*metrics))
        p,form=group("Lydavspilling");self.song_status=label("Ingen lydklipp spilles","Metric",True)
        self.progress=QProgressBar();self.progress.setRange(0,1000);self.progress.setValue(0);self.progress.setTextVisible(False)
        self.timing=label("00:00 / 00:00","Muted")
        self.spotify=label("Ingen aktiv pause");self.takeover=label("Takeover av")
        form.addRow(self.song_status);form.addRow(self.progress);form.addRow(self.timing)
        form.addRow("Spotify",self.spotify);form.addRow("Miksebord",self.takeover);home.addWidget(p)
        b,f=group("Aktive broadcasts");self.broadcasts=label("Ingen aktive broadcasts",wrap=True);f.addRow(self.broadcasts);home.addWidget(b)
        home.addWidget(label("Siste hendelser","Section"));self.recent=logbox();self.recent.setMaximumHeight(155);home.addWidget(self.recent)
        home.addStretch()
        self.controls=ControlPages(self,self.request,self.scan,self.refresh_songs)
        light=self.page("Lysstyring","Manuell kontroll av valgt ELC+- eller QLC+-motor.")
        info,form=group("Lysmotor");self.light_info=label("Serveren er stoppet",wrap=True);form.addRow("Status",self.light_info)
        self.light_field=combo([],editable=True);self.light_value=spin(255,0,255)
        form.addRow("API-navn / OSC-adresse",self.light_field);form.addRow("Verdi",self.light_value)
        light.addWidget(info)
        light.addLayout(row(button("Send verdi",lambda:self.light_send(self.light_value.value()),"Primary"),
                            button("Aktiver / 255",lambda:self.light_send(255)),button("Deaktiver / 0",lambda:self.light_send(0))))
        self.light_detail=label("","Muted",True);light.addWidget(self.light_detail)
        self.qlc_open=button("Åpne QLC+ prosjekt (Kiosk + Web)",self.open_qlc);light.addWidget(self.qlc_open)
        light.addWidget(button("QLC+ dokumentasjon",lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(RESOURCE_DIR/"QLC_Dokumentasjon.pdf")))))
        light.addStretch()
        link=self.page("E-Link")
        g,form=group("Tilkobling");self.link_info=label("Deaktivert",wrap=True);self.link_id=label("—");form.addRow("Status",self.link_info);form.addRow("ID / porter",self.link_id);link.addWidget(g)
        link.addWidget(label("Tilkoblede enheter","Section"));self.peers=table(["E-Link-ID","Status"]);self.peers.setMinimumHeight(200);link.addWidget(self.peers)
        link.addWidget(label("Enheter vises automatisk når de kobler til serverens ID.","Muted",True))
        link.addStretch()
        settings=self.page("Innstillinger","Endre alle serverinnstillinger her. Lagre, og start serveren på nytt for nettverks- og lysendringer.")
        self.settings=SettingsPanel(self,self.store,self.saved);settings.addWidget(self.settings)
        settings.addLayout(row(button("Åpne lydklippmappe",self.open_songs),button("Client manual",lambda:read_manual(self))))
        settings.addStretch()
        logs=self.page("Logg");self.logview=logbox();self.logview.setMinimumHeight(460);logs.addWidget(self.logview,1)
        self.finish_nav();self.show_page("Oversikt")
        self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(250)
        self.refresh()
        if self.store.notice:
            warning=label(self.store.notice,wrap=True)
            warning.setStyleSheet(f"color:{AMBER}")
            home.insertWidget(2,warning)
            self.settings.message.setText(self.store.notice)
            self.migration_notice=warning
        if self.cfg["auto_start"]:QTimer.singleShot(100,self.start)
    def update_addresses(self):
        host,port,enabled=self.address_config
        if host=="0.0.0.0":
            addresses=sorted({a.toString() for a in QNetworkInterface.allAddresses()
                if a.protocol()==QAbstractSocket.NetworkLayerProtocol.IPv4Protocol and not a.isLoopback()})
            if not addresses:
                try:
                    addresses=sorted({ip for ip in socket.gethostbyname_ex(socket.gethostname())[2]
                                      if not ip.startswith("127.") and ip!="0.0.0.0"})
                except OSError:pass
        else:
            addresses=[host]
        ips="   ·   ".join(addresses) or "Ingen aktiv IPv4-adresse"
        suffix=f"TCP-port {port}" if enabled else "TCP deaktivert"
        primary=addresses[0] if addresses else "Ikke funnet"
        extra=f" +{len(addresses)-1}" if len(addresses)>1 else ""
        self.indicator("ip",f"IP {primary}{extra}",GREEN if addresses else MUTED,
                       f"Server-IP: {ips}\n{suffix}")

    def change_upload(self,enabled):
        if self.core is None or self.transition:return
        try:self.core.set_upload_enabled(enabled)
        except (ValueError,RuntimeError) as exc:return self.error(exc)
        self.refresh()

    def open_settings(self,tab):
        self.show_page("Innstillinger")
        for i in range(self.settings.tabs.count()):
            if self.settings.tabs.tabText(i)==tab:self.settings.tabs.setCurrentIndex(i)
    def saved(self,cfg):
        self.cfg=cfg
        if hasattr(self,"migration_notice"):self.migration_notice.hide()
        if self.core:
            self.core.set_remote_controls(cfg["godta_knapp"],cfg["godta_kort"])
            return "Fjernstart er oppdatert. Nettverk og lys krever omstart av serveren."
        self.refresh();return "Klar til oppstart."
    def start(self):
        if self.transition or self.core:return
        cfg=self.store.data
        if cfg["LIGHT_SYSTEM"]=="ELC+" and not cfg["ELC_API_KEY"]:
            self.open_settings("Lysstyring");return self.error("Oppgi ELC+ TCP-API-nøkkel.")
        self.transition=True;self.start_btn.setEnabled(False);self.stop_btn.setEnabled(False);self.notice("Starter server …")
        def worker():
            core=ServerCore(cfg);core.start();return core
        def ok(core):
            self.core=core;self.transition=False;self.stop_btn.setEnabled(True);self.notice("Server startet")
            self.last_log_version=None;self.refresh_songs();self.refresh()
            if self.want_close:self.stop()
        def fail(e):
            self.transition=False;self.start_btn.setEnabled(True)
            if self.want_close:self.finish_close()
            else:self.error(e)
        self.jobs.run(worker,ok,fail)
    def stop(self):
        if self.transition or self.core is None:return
        core=self.core;self.transition=True;self.stop_btn.setEnabled(False);self.start_btn.setEnabled(False);self.notice("Avslutter server og gjenoppretter lys …")
        def done(_=None):
            self.history=core.snapshot()["logs"];self.core=None;self.transition=False
            self.start_btn.setEnabled(True);self.notice("Server stoppet");self.last_log_version=None;self.refresh()
            if self.want_close:self.finish_close()
        def fail(error):
            self.error(error);done()
        self.jobs.run(core.stop,done,fail)
    def request(self,command,args,callback=None):
        if self.core is None or self.transition:return self.error("Start serveren først.")
        core=self.core
        self.jobs.run(lambda:core.dispatch(command,args,local=True),callback or self.show_result)
    def refresh_songs(self):
        core=self.core
        if core:self.jobs.run(core.list_songs,self.controls.songs)
    def scan(self,callback):
        port=self.cfg["serial_port"]
        self.notice("Venter på kort …");self.jobs.run(lambda:les_fra_esp(port),callback)
    def open_songs(self):
        p=DATA_ROOT/"Server"/"sanger_kontoret";p.mkdir(parents=True,exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
    def light_send(self,value):
        name=self.light_field.currentText().strip()
        if not name:return self.error("Velg en knapp eller skriv OSC-adressen.")
        self.request("light_input",[name,value])
    def open_qlc(self):
        core=self.core
        if core is None or core.cfg["LIGHT_SYSTEM"]!="QLC+":return self.error("Start serveren med QLC+ valgt.")
        if core.snapshot()["song"]:return self.error("Vent til lydklippet er ferdig.")
        path,_=QFileDialog.getOpenFileName(self,"Velg QLC+-prosjekt",core.cfg["qlc_project"],"QLC+ (*.qxw)")
        if not path:return
        exe=shutil.which("qlcplus.exe")
        if not exe:
            for base in (r"C:\QLC+",r"C:\Program Files\QLC+",r"C:\Program Files (x86)\QLC+"):
                p=Path(base)/"qlcplus.exe"
                if p.is_file():exe=str(p);break
        if not exe:return self.error("Fant ikke QLC+.")
        def run():
            subprocess.Popen([exe,"-k","-w","-o",path])
            return core.set_project(path).result(timeout=15)
        self.jobs.run(run,lambda _:self.notice("QLC+ startet"))
    @staticmethod
    def fmt(seconds):
        seconds=max(0,int(seconds));return f"{seconds//60:02d}:{seconds%60:02d}"
    def refresh(self):
        if self.core is None:
            st=dict(running=False,tcp=False,elink=False,elink_error="",audio=False,song=None,playing=False,
                    elapsed=0,duration=0,spotify_paused=False,spotify_muted=False,broadcasts=[],peers=[],
                    light=dict(connected=False,phase="Stoppet",buttons=[],latency_ms=None),
                    logs=self.history,logs_version=-1)
            cfg=self.store.data
        else:
            st=self.core.snapshot();cfg=self.core.cfg
        config=(cfg["bind_host"],cfg["serverPort"],cfg["legacy_tcp_enabled"])
        if config!=self.address_config:
            self.address_config=config
            self.update_addresses()
        remaining=self.core.upload_seconds() if self.core else 0
        self.settings.upload_open.setEnabled(bool(st["tcp"] and not self.transition))
        self.settings.upload_open.setText("Forny i 5 min" if remaining else "Godta MP3-opplasting i 5 min")
        self.settings.upload_close.setEnabled(bool(remaining and not self.transition))
        set_status(self.settings.upload_state,f"MP3 · {remaining//60:02d}:{remaining%60:02d}" if remaining else "Stengt" if st["tcp"] else "TCP av",GREEN if remaining else MUTED)
        set_status(self.tcp_status,"Aktiv" if st["tcp"] else "Av",GREEN if st["tcp"] else MUTED)
        set_status(self.link_status,f"Aktiv · {len(st['peers'])}" if st["elink"] else "Feil" if st["elink_error"] else "Av",GREEN if st["elink"] else RED if st["elink_error"] else MUTED)
        light=st["light"]
        set_status(self.light_status,cfg["LIGHT_SYSTEM"]+(" · Tilkoblet" if light["connected"] else " · Frakoblet"),GREEN if light["connected"] else MUTED)
        set_status(self.audio_status,"Klar" if st["audio"] else "Av",GREEN if st["audio"] else MUTED)
        self.stop_audio.setEnabled(bool(st["running"] and st["audio"]))
        self.indicator("server","Server aktiv" if st["running"] else "Server stoppet",GREEN if st["running"] else MUTED)
        self.indicator("tcp","TCP · "+str(cfg["serverPort"]) if st["tcp"] else "TCP av",GREEN if st["tcp"] else MUTED)
        self.indicator("link","E-Link · "+self.link_status.text(),GREEN if st["elink"] else RED if st["elink_error"] else MUTED,str(st["elink_error"] or ""))
        self.indicator("light",self.light_status.text(),GREEN if light["connected"] else MUTED)
        self.indicator("audio",st["song"] or "Lyd · "+self.audio_status.text(),GREEN if st["audio"] else MUTED)
        takeover="Takeover" in st["broadcasts"]
        self.indicator("mix","Takeover aktiv" if takeover else "Takeover av",AMBER if takeover else MUTED)
        self.song_status.setText(st["song"] or "Ingen lydklipp spilles")
        elapsed,duration=st["elapsed"],st["duration"]
        self.progress.setValue(min(1000,int(1000*elapsed/duration)) if duration else 0)
        self.timing.setText(f"{self.fmt(elapsed)} / {self.fmt(duration)}  •  {self.fmt(max(0,duration-elapsed))} igjen")
        set_status(self.spotify,"Pauset" if st["spotify_paused"] else "Dempet" if st["spotify_muted"] else "Ingen aktiv pause",AMBER if st["spotify_muted"] or st["spotify_paused"] else MUTED)
        set_status(self.takeover,"Lyd kuttet" if "Takeover" in st["broadcasts"] else "Lyd aktiv",AMBER if "Takeover" in st["broadcasts"] else GREEN)
        self.broadcasts.setText("\n".join("● "+n for n in st["broadcasts"]) or "Ingen aktive broadcasts")
        access="Felles token" if cfg["elink_token"] else "Åpent API uten token"
        self.link_info.setText(st["elink_error"] or ("Aktiv · "+access if st["elink"] else "Deaktivert"))
        self.link_id.setToolTip("Felles token kreves" if cfg["elink_token"] else "Uten token")
        self.link_id.setText(f"{cfg['elink_id']} · TCP {cfg['elink_tcp_port']} · UDP {cfg['elink_udp_port']}")
        peers=tuple((peer,"Tilkoblet") for peer in st["peers"])
        if self.peer_rows!=peers:
            put_rows(self.peers,peers);self.peer_rows=peers
        ms=light.get("latency_ms")
        self.light_info.setText(f"{cfg['LIGHT_SYSTEM']} · {light['phase']}"+(f" · {ms:.1f} ms" if ms is not None else ""))
        buttons=light.get("buttons",[]);names=[b["name"] for b in buttons]
        update_combo(self.light_field,names)
        self.controls.scenes([b["name"] for b in buttons if b["type"] in ("sequence","flash")])
        self.qlc_open.setVisible(cfg["LIGHT_SYSTEM"]=="QLC+")
        selected=next((b for b in buttons if b["name"]==self.light_field.currentText()),None)
        self.light_detail.setText(f"{selected.get('label',selected['name'])} · {selected['type']}" if selected else "")
        if st["logs_version"]!=self.last_log_version:
            self.last_log_version=st["logs_version"]
            set_log(self.logview,"\n".join(st["logs"]));set_log(self.recent,"\n".join(st["logs"][:5]))
    def closeEvent(self,event):
        if self.allow_close or (self.core is None and not self.transition):
            self.jobs.closed=True;event.accept();return
        event.ignore();self.want_close=True
        if not self.transition:self.stop()
    def finish_close(self):
        self.allow_close=True;self.close()


def main():
    app=QApplication(sys.argv);app.setApplicationName("Elektra Control Server")
    w=ServerWindow();w.showMaximized();return app.exec()


if __name__=="__main__":raise SystemExit(main())
