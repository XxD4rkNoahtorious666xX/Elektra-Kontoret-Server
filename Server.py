"""Elektra Control Server – native PySide6 GUI."""
from __future__ import annotations
import os
import socket
import shutil
import subprocess
import sys
from pathlib import Path
from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtNetwork import QNetworkInterface, QAbstractSocket
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog, QHeaderView, QSizePolicy
from eks_config import ConfigStore, DATA_ROOT, RESOURCE_DIR
from eks_core import ServerCore
from eks_ui import (Shell,SettingsPanel,ControlPages,card,group,label,button,row,line,spin,
                    combo,table,put_rows,set_log,logbox,update_combo,set_status,GREEN,RED,MUTED,AMBER,
                    read_manual,confirm)
from les_fra_esp import les_fra_esp
from eks_chrome import Waveform, TileList, EventList, active_glow
from eks_network_map import NetworkMap


class ServerWindow(Shell):
    def __init__(self,store=None):
        super().__init__("Elektra Control Server","Server","ELC_server.ico")
        self.store=store or ConfigStore("Server");self.cfg=self.store.load()
        self.core=None;self.transition=False;self.want_close=False;self.allow_close=False
        self.last_snapshot={};self.last_log_version=None;self.history=[];self.peer_rows=None
        self.song_signature=None;self.last_scenes=None
        self.scan_busy=False;self.cards_loaded=False;self.cards_error="";self.cards_pending=False;self.songs_pending=False;self.light_busy=False
        home=self.page("Oversikt")
        self.start_btn=button("Start server",self.start,"Primary"); self.stop_btn=button("Stopp server",self.stop,"Danger")
        self.stop_btn.setEnabled(False)
        # Serverhandlingene hører til overskrift, ikke en egen statusrad.
        heading=home.takeAt(0).widget()
        header=row(heading,self.start_btn,self.stop_btn)
        header.setStretch(0,1)
        home.addLayout(header)
        self.address_timer=QTimer(self)
        self.address_timer.timeout.connect(self.update_addresses)
        self.address_timer.start(5000)
        self.address_config=None
        self.addresses=[]
        self.server_running=False

        # Control Room: playback and live service summaries; full IP/transport status stays below.
        playback,form=group("Spilles nå");self.playback_panel=playback
        self.song_status=label("Ingen lydklipp spilles","Metric",True)
        self.timing=label("00:00 / 00:00","Muted")
        self.spotify=label("Ingen aktiv pause")
        self.play_phase=label("","Muted",True)
        self.audio_error=label("",wrap=True);self.audio_error.setStyleSheet(f"color:{RED}");self.audio_error.hide()
        self.waveform=Waveform()
        form.addRow(self.song_status);form.addRow(self.play_phase);form.addRow(self.waveform);form.addRow(self.timing);form.addRow(self.audio_error)
        form.addRow("Spotify",self.spotify)

        broadcasts,form=group("Aktive broadcasts");self.broadcast_panel=broadcasts
        self.broadcasts=label("Ingen aktive broadcasts",wrap=True)
        form.addRow(self.broadcasts)
        activity=row(playback,broadcasts)
        activity.setStretch(0,3);activity.setStretch(1,2)
        home.addLayout(activity)
        link_card,self.overview_link=card("E-Link","0")
        self.overview_link_note=label("Ingen tilkoblede enheter","Muted",True);link_card.layout().addWidget(self.overview_link_note)
        self.overview_link_panel=link_card
        light_card,self.overview_light=card("Lysmotor","Frakoblet")
        self.overview_latency=label("—","Muted",True);light_card.layout().addWidget(self.overview_latency)
        self.overview_light_panel=light_card
        access,form=group("Fjerntilgang")
        self.remote_status=label("",wrap=True);self.upload_summary=label("",wrap=True)
        form.addRow("Fjernstart",self.remote_status);form.addRow("MP3-mottak",self.upload_summary)
        summary=row(link_card,light_card,access)
        summary.setStretch(0,1);summary.setStretch(1,1);summary.setStretch(2,2);home.addLayout(summary)
        self.restart_hint=label("",wrap=True);self.restart_hint.setStyleSheet(f"color:{AMBER}");self.restart_hint.hide()
        home.addWidget(self.restart_hint)
        home.addWidget(label("Siste hendelser","Section"))
        self.recent=EventList()
        self.recent.setMinimumHeight(140)
        self.recent.setMaximumHeight(220)
        home.addWidget(self.recent)
        home.addStretch(1)
        self.controls=ControlPages(self,self.request,self.scan,self.refresh_songs)
        light=self.page("Lysstyring","Test kommunikasjonen med valgt lysmotor. Selve lysoppsettet styres i ELC+ eller QLC+.")
        info,form=group("Forbindelse")
        self.light_info=label("Serveren er stoppet",wrap=True);form.addRow("Status",self.light_info)
        self.light_address=label("—",wrap=True);form.addRow("Adresse",self.light_address)
        self.light_api_count=label("—");form.addRow("API-knapper",self.light_api_count)
        self.light_error=label("",wrap=True);self.light_error.setStyleSheet(f"color:{RED}");form.addRow(self.light_error)
        self.light_test=button("Test forbindelse",self.test_light,"Primary");form.addRow(self.light_test)
        light.addWidget(info)
        self.light_api_form=form
        self.light_commands,form=group("Testkommando")
        self.light_field=combo([],editable=True);self.light_field.lineEdit().setPlaceholderText("Velg API-knapp / skriv OSC-adresse")
        self.light_value=spin(255,0,255)
        form.addRow("API-knapp / OSC-adresse",self.light_field);form.addRow("OSC-verdi",self.light_value)
        self.light_send_value=button("Send OSC",lambda:self.light_send(self.light_value.value()),"Primary")
        self.light_activate=button("Aktiver",lambda:self.light_send(255),"Primary")
        self.light_deactivate=button("Deaktiver",lambda:self.light_send(0))
        form.addRow(row(self.light_send_value,self.light_activate,self.light_deactivate))
        self.light_detail=label("","Muted",True);form.addRow(self.light_detail)
        self.light_result=label("",wrap=True);form.addRow(self.light_result)
        self.light_command_form=form
        light.addWidget(self.light_commands)
        self.light_field.currentTextChanged.connect(lambda *_:self.refresh_light_controls())
        self.qlc_open=button("Åpne QLC+ prosjekt (Kiosk + Web)",self.open_qlc);light.addWidget(self.qlc_open)
        self.qlc_doc=button("QLC+ dokumentasjon",lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(RESOURCE_DIR/"QLC_Dokumentasjon.pdf"))));light.addWidget(self.qlc_doc)
        self.light_state={};self.light_cfg=self.cfg;light.addStretch()
        link=self.page("E-Link")
        heading=link.takeAt(0).widget()
        self.link_info=label("Deaktivert","Muted")
        link_header=row(heading,self.link_info);link_header.setStretch(0,1)
        link.addLayout(link_header)

        id_card,self.link_id=card("Serverens E-Link-ID","—")
        self.link_id.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.link_id.setAccessibleName("Serverens E-Link-ID")
        id_card.layout().addWidget(label("Bruk denne ID-en som mål på enheten.","Muted",True))
        id_card.layout().addWidget(button("Kopier ID",self.copy_link_id))

        port_card,self.link_search_port=card("Search-port (UDP)","—")
        self.link_search_port.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.link_search_port.setAccessibleName("Search-port (UDP)")
        port_card.layout().addWidget(label("Search-porten må være lik på serveren og alle E-Link-enhetene som skal kommunisere.","Muted",True))
        port_card.layout().addStretch()
        cards=row(id_card,port_card)
        cards.setStretch(0,1);cards.setStretch(1,1)
        link.addLayout(cards)

        link.addWidget(label("Enhetene må være på samme lokalnett. De kobler seg til serverens ID uten manuell registrering.","Muted",True))
        self.link_token_hint=label("Felles token kreves for kommandoer.","Muted",True)
        self.link_token_hint.hide();link.addWidget(self.link_token_hint)
        self.link_error=label("",wrap=True)
        self.link_error.setStyleSheet(f"color:{RED}")
        self.link_error.hide();link.addWidget(self.link_error)
        self.map_group,map_form=group("Nettverkskart")
        self.network_map=NetworkMap()
        map_form.addRow(self.network_map)
        self.map_legend=label("↑ Blå: sendekø  ·  ↓ Grønn: mottatt  ·  Totalt per tilkobling","Muted",True)
        self.map_page_status=label("","Muted")
        self.map_prev=button("Forrige",lambda:self.change_map_page(-1))
        self.map_next=button("Neste",lambda:self.change_map_page(1))
        self.map_page_row=row(self.map_legend,self.map_page_status,self.map_prev,self.map_next)
        self.map_page_row.setStretch(0,1)
        map_form.addRow(self.map_page_row)
        link.addWidget(self.map_group)
        self.peer_group,form=group("Tilkoblede enheter (0)")
        self.peer_group.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Maximum)
        self.peer_empty=label("Ingen enheter tilkoblet",wrap=True)
        form.addRow(self.peer_empty)
        self.peers=TileList();self.peers.setMinimumHeight(100);self.peers.setMaximumHeight(330)
        self.peers.hide();form.addRow(self.peers)
        link.addWidget(self.peer_group)
        link.addStretch(1)
        settings=self.page("Innstillinger","Endre alle serverinnstillinger her. Lagre, og start serveren på nytt for nettverks- og lysendringer.")
        self.settings=SettingsPanel(self,self.store,self.saved);settings.addWidget(self.settings)
        settings.addLayout(row(button("Åpne lydklippmappe",self.open_songs),button("Kommandooversikt",lambda:read_manual(self))))
        settings.addStretch()
        logs=self.page("Logg");self.logview=EventList();self.logview.setMinimumHeight(460);logs.addWidget(self.logview,1)
        self.finish_nav();self.show_page("Oversikt")
        self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(250)
        self.catalog_timer=QTimer(self);self.catalog_timer.timeout.connect(self.refresh_catalogs);self.catalog_timer.start(3000)
        self.refresh()
        if self.store.notice:
            warning=label(self.store.notice,wrap=True)
            warning.setStyleSheet(f"color:{AMBER}")
            home.insertWidget(1,warning)
            self.settings.message.setText(self.store.notice)
            self.migration_notice=warning
        if self.cfg["auto_start"]:QTimer.singleShot(100,self.start)
    def update_addresses(self):
        if self.address_config is None:return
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
        self.addresses=addresses
        self.update_server_indicator()

    def update_server_indicator(self):
        if self.address_config is None:return
        _,port,enabled=self.address_config
        addresses=self.addresses
        if self.transition:
            state="Server stopper" if self.core is not None else "Server starter"
            color=AMBER
        else:
            state="Server aktiv" if self.server_running else "Server stoppet"
            color=(GREEN if addresses else AMBER) if self.server_running else MUTED
        primary=addresses[0] if addresses else "Ingen IP"
        extra=f" +{len(addresses)-1}" if len(addresses)>1 else ""
        ips="   ·   ".join(addresses) or "Ingen aktiv IPv4-adresse"
        suffix=f"TCP-port {port}" if enabled else "TCP deaktivert"
        self.indicator("server",f"{state} · {primary}{extra}",color,
                       f"{state}\nServer-IP: {ips}\n{suffix}")

    def copy_link_id(self):
        QApplication.clipboard().setText(self.link_id.text())
        self.notice("Serverens E-Link-ID er kopiert")

    def change_map_page(self,delta):
        self.network_map.set_page(self.network_map.page+delta)
        self.update_map_navigation()
    def update_map_navigation(self):
        pages=self.network_map.page_count()
        self.map_page_status.setText(f"{self.network_map.page+1} / {pages}")
        self.map_page_status.setVisible(pages>1);self.map_prev.setVisible(pages>1);self.map_next.setVisible(pages>1)
        self.map_prev.setEnabled(self.network_map.page>0);self.map_next.setEnabled(self.network_map.page<pages-1)
    def refresh_elink_page(self,st,cfg):
        self.link_id.setText(cfg["elink_id"])
        self.link_search_port.setText(str(cfg["elink_udp_port"]))
        if st["elink_error"]:
            status,color="Tilkoblingsfeil",RED
        elif st["elink"]:
            status,color="E-Link aktiv",GREEN
        elif not cfg["elink_enabled"]:
            status,color="E-Link deaktivert",MUTED
        elif not st["running"]:
            status,color="Server stoppet",MUTED
        else:
            status,color="E-Link ikke aktiv",AMBER
        set_status(self.link_info,status,color)
        self.link_token_hint.setVisible(bool(cfg["elink_token"]))
        self.link_error.setText(st["elink_error"])
        self.link_error.setVisible(bool(st["elink_error"]))

        self.network_map.set_network(cfg["elink_id"],st["elink"],st["peers"],st.get("peer_traffic",{}))
        self.update_map_navigation()
        peers=tuple((peer,"Tilkoblet") for peer in st["peers"])
        if self.peer_rows!=peers:
            self.peers.set_tiles([dict(key=peer,title=peer,subtitle="E-Link-ID",detail="● Tilkoblet",icon="network",online=True) for peer,_ in peers])
            self.peer_rows=peers
        self.peer_group.setTitle(f"Tilkoblede enheter ({len(peers)})")
        self.peer_empty.setText("Ingen enheter tilkoblet ennå." if st["elink"] else
                                "Enheter vises her når E-Link er aktiv.")
        self.peer_group.layout().setRowVisible(self.peer_empty,not peers)
        self.peer_group.layout().setRowVisible(self.peers,bool(peers))
        self.peer_group.setMaximumHeight(16777215 if peers else 86)
        if peers:
            columns=max(1,min(4,self.peers.viewport().width()//230))
            self.peers.setMinimumHeight(min(330,max(100,((len(peers)+columns-1)//columns)*96+6)))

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
            self.refresh()
            return "Endringer i nettverk og lys krever omstart." if not self.restart_hint.isHidden() else "Innstillingene er i bruk."
        self.refresh();return "Klar til oppstart."
    def start(self):
        if self.transition or self.core:return
        cfg=self.store.data
        self.transition=True;self.start_btn.setEnabled(False);self.stop_btn.setEnabled(False);self.notice("Starter server …")
        def worker():
            core=ServerCore(cfg);core.start();return core
        def ok(core):
            self.core=core;self.transition=False;self.stop_btn.setEnabled(True);self.notice("Server startet")
            self.last_log_version=None;self.cards_loaded=False;self.cards_error="";self.light_result.clear();self.refresh_catalogs();self.refresh()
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
            self.start_btn.setEnabled(True);self.notice("Server stoppet");self.last_log_version=None;self.cards_loaded=False;self.cards_error="";self.light_result.clear();self.refresh()
            if self.want_close:self.finish_close()
        def fail(error):
            self.error(error);done()
        self.jobs.run(core.stop,done,fail)
    def request(self,command,args,callback=None,fail=None):
        if self.core is None or self.transition:return (fail or self.error)("Start serveren først.")
        core=self.core
        self.jobs.run(lambda:core.dispatch(command,args,local=True),callback or self.show_result,fail)
    def refresh_catalogs(self):
        if self.core and not self.transition:
            self.refresh_songs()
            if not self.cards_loaded or self.stack.currentWidget()==self.pages["Database"][0]:
                self.refresh_cards()
    def refresh_songs(self):
        core=self.core
        if not core or self.transition or self.songs_pending:return
        self.songs_pending=True
        def done(values):
            self.songs_pending=False
            if self.core is core:self.controls.songs(values)
        def fail(err):
            self.songs_pending=False
            if self.core is core:self.notice("Kunne ikke hente lydklipp: "+str(err))
        self.jobs.run(core.list_songs,done,fail)
    def refresh_cards(self):
        core=self.core
        if not core or self.transition or self.cards_pending:return
        self.cards_pending=True
        def done(values):
            self.cards_pending=False
            if self.core is core:self.cards_loaded=True;self.cards_error="";self.controls.show_rows(values)
        def fail(error):
            self.cards_pending=False
            if self.core is core:self.cards_error="Kunne ikke hente kort: "+str(error);self.controls.card_status.setText(self.cards_error)
        self.jobs.run(lambda:core.dispatch("get_database",[],local=True),done,fail)
    def show_page(self,name):
        super().show_page(name)
        if name=="Database" and hasattr(self,"controls"):self.refresh_cards()
        if name=="Lydkontroller" and hasattr(self,"controls"):self.refresh_songs()
    def scan(self,callback,fail=None):
        if self.scan_busy:return (fail or self.error)("En kortskanning pågår.")
        port=self.cfg["serial_port"];self.scan_busy=True
        self.notice("Hold kortet mot leseren (5 sekunder) …")
        def ok(value):
            self.scan_busy=False;callback(value)
        def failed(error):
            self.scan_busy=False;(fail or self.error)(error)
        self.jobs.run(lambda:les_fra_esp(port),ok,failed)
    def open_songs(self):
        p=DATA_ROOT/"Server"/"sanger_kontoret";p.mkdir(parents=True,exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
    def run_light_test(self,fn):
        if self.light_busy or not self.core or self.transition:return
        self.light_busy=True;self.light_result.setText("Tester …");self.refresh_light_controls()
        core=self.core
        def ok(value):
            self.light_busy=False
            if self.core is core:set_status(self.light_result,str(value),AMBER if str(value).startswith(("OSC sendt","Ingen aktiv")) else GREEN)
            self.refresh_light_controls()
        def fail(error):
            self.light_busy=False
            if self.core is core:set_status(self.light_result,str(error),RED)
            self.refresh_light_controls()
        self.jobs.run(fn,ok,fail)
    def test_light(self):
        if self.core:self.run_light_test(self.core.test_light)
    def light_send(self,value):
        name=self.light_field.currentText().strip()
        if not name:return self.error("Velg en API-knapp eller skriv inn en OSC-adresse.")
        if self.core:
            core=self.core
            self.run_light_test(lambda:core.dispatch("light_input",[name,value],local=True))
    def refresh_light_controls(self):
        if not hasattr(self,"light_cfg"):return
        cfg=self.light_cfg;light=self.light_state
        mode=cfg["LIGHT_SYSTEM"];elc=mode=="ELC+";qlc=mode=="QLC+"
        enabled=bool(self.core and not self.transition and self.core.light is not None and not self.light_busy)
        self.light_commands.setVisible(elc or qlc)
        self.light_api_form.setRowVisible(self.light_api_count,elc)
        self.light_command_form.setRowVisible(self.light_value,qlc)
        self.light_send_value.setVisible(qlc)
        self.light_activate.setVisible(elc);self.light_deactivate.setVisible(elc)
        self.light_field.setEnabled(enabled)
        self.light_value.setEnabled(enabled)
        self.light_test.setEnabled(enabled)
        self.light_send_value.setEnabled(enabled and bool(self.light_field.currentText().strip()))
        selected=next((b for b in light.get("buttons",[]) if b["name"]==self.light_field.currentText()),None)
        self.light_activate.setEnabled(enabled and bool(light.get("connected")) and selected is not None)
        # Release a previously started sequence/Flash by API name, including after a reconnect.
        self.light_deactivate.setEnabled(enabled and bool(self.light_field.currentText().strip()) and (selected is None or selected["type"]!="trigger"))
        self.light_detail.setText(f"{selected.get('label',selected['name'])} · {selected['type']}"+(" (frigjøres automatisk etter 10 sekunder)" if selected["type"]=="flash" else "") if selected else "OSC sendes uten mottaksbekreftelse." if qlc else "Velg en API-godkjent knapp.")
        self.qlc_open.setVisible(qlc);self.qlc_open.setEnabled(enabled)
        self.qlc_doc.setVisible(qlc)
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
        self.server_running=st["running"]
        config=(cfg["bind_host"],cfg["serverPort"],cfg["legacy_tcp_enabled"])
        if config!=self.address_config:
            self.address_config=config
            self.update_addresses()
        else:
            self.update_server_indicator()
        remaining=self.core.upload_seconds() if self.core else 0
        self.settings.upload_open.setEnabled(bool((st["tcp"] or st["elink"]) and not self.transition))
        self.settings.upload_open.setText("Forny i 5 min" if remaining else "Godta MP3-opplasting i 5 min")
        self.settings.upload_close.setEnabled(bool(remaining and not self.transition))
        set_status(self.settings.upload_state,f"MP3 · {remaining//60:02d}:{remaining%60:02d}" if remaining else "Stengt" if (st["tcp"] or st["elink"]) else "Nettverk av",GREEN if remaining else MUTED)
        light=st["light"]
        active=bool(st["song"])
        self.stop_audio.setEnabled(bool(st["running"] and active and not self.transition))
        running=bool(st["running"] and not self.transition)
        self.controls.set_running(running,st["audio"],active,st.get("play_phase",""),st.get("audio_error",""))
        self.remote_status.setText(("Knapp: tillatt" if cfg["godta_knapp"] else "Knapp: av") + "  ·  " + ("Kort: tillatt" if cfg["godta_kort"] else "Kort: av") if running else "Server stoppet")
        self.upload_summary.setText(f"Åpent i {remaining//60:02d}:{remaining%60:02d}" if remaining else "Stengt")
        restart=bool(self.core and any(cfg[k]!=self.store.data[k] for k in cfg if k not in ("godta_knapp","godta_kort","serial_port","auto_start")))
        self.restart_hint.setText("Innstillinger lagret – start serveren på nytt for å ta i bruk nettverks- og lysendringer.")
        self.restart_hint.setVisible(restart)
        self.indicator("tcp","TCP · "+str(cfg["serverPort"]) if st["tcp"] else "TCP av",GREEN if st["tcp"] else MUTED)
        count=len(st["peers"])
        link_text=f"E-Link · {count} enhet" + ("" if count==1 else "er") if st["elink"] else "E-Link · Feil" if st["elink_error"] else "E-Link av"
        self.indicator("link",link_text,GREEN if st["elink"] else RED if st["elink_error"] else MUTED,str(st["elink_error"] or ""))
        self.indicator("light","Lys av" if cfg["LIGHT_SYSTEM"]=="Ingen" else cfg["LIGHT_SYSTEM"]+(" · Tilkoblet" if light["connected"] else " · Frakoblet"),GREEN if light["connected"] else AMBER if light.get("error") else MUTED,light.get("error") or light["phase"])
        audio_text="Lyd · Spiller" if st["playing"] else "Lyd · Klar" if st["audio"] else "Lyd av"
        self.indicator("audio",audio_text,GREEN if st["audio"] else MUTED,st["song"] or audio_text)
        self.overview_link.setText(str(count))
        self.overview_link_note.setText("Tilkoblede enheter" if st["elink"] else "E-Link av" if not st["elink_error"] else "Tilkoblingsfeil")
        self.overview_light.setText("Tilkoblet" if light["connected"] else "Ingen" if cfg["LIGHT_SYSTEM"]=="Ingen" else "Frakoblet")
        latency=light.get("latency_ms")
        self.overview_latency.setText(f"{cfg['LIGHT_SYSTEM']} · {latency:.1f} ms" if latency is not None else cfg["LIGHT_SYSTEM"])
        active_glow(self.overview_link_panel,st["elink"] and count>0)
        active_glow(self.overview_light_panel,light["connected"])
        takeover="Takeover" in st["broadcasts"]
        active_glow(self.playback_panel,st["playing"])
        active_glow(self.broadcast_panel,any(name!="Takeover" for name in st["broadcasts"]))
        self.indicator("mix","Takeover aktiv" if takeover else "Takeover av",AMBER if takeover else MUTED)
        self.song_status.setText(st["song"] or "Ingen lydklipp spilles")
        self.play_phase.setText((st.get("play_phase","")+(" · Lys aktivt" if light["phase"] in ("Sangstyring aktiv","Scene aktiv") else "")) if active else "")
        self.play_phase.setVisible(active)
        self.audio_error.setText(st.get("audio_error",""));self.audio_error.setVisible(bool(st.get("audio_error")))
        elapsed,duration=st["elapsed"],st["duration"]
        self.waveform.set_playback(st["song"],st.get("waveform",()),elapsed,duration,st["playing"])
        self.timing.setText(f"{self.fmt(elapsed)} / {self.fmt(duration)}  •  {self.fmt(max(0,duration-elapsed))} igjen")
        set_status(self.spotify,"Pauset" if st["spotify_paused"] else "Dempet" if st["spotify_muted"] else "Ingen aktiv pause",AMBER if st["spotify_muted"] or st["spotify_paused"] else MUTED)
        self.broadcasts.setText("\n".join("● "+n for n in st["broadcasts"]) or "Ingen aktive broadcasts")
        self.refresh_elink_page(st,cfg)
        ms=light.get("latency_ms")
        mode=cfg["LIGHT_SYSTEM"]
        self.light_info.setText("Ingen lysmotor valgt" if mode=="Ingen" else f"{mode} · {light['phase']}"+(f" · {ms:.1f} ms" if ms is not None else ""))
        self.light_address.setText(cfg["ELC_IP"] if mode=="ELC+" else cfg["QLC_IP"] if mode=="QLC+" else "—")
        self.light_command_form.labelForField(self.light_field).setText("API-knapp" if mode=="ELC+" else "OSC-adresse")
        self.light_field.lineEdit().setPlaceholderText("Velg API-knapp" if mode=="ELC+" else "Skriv OSC-adresse")
        buttons=light.get("buttons",[])
        self.light_api_count.setText(str(len(buttons)) if light["connected"] else "—")
        self.light_error.setText(light.get("error") or "");self.light_error.setVisible(bool(light.get("error")))
        self.light_state=light;self.light_cfg=cfg
        update_combo(self.light_field,[b["name"] for b in buttons])
        self.controls.scenes([b["name"] for b in buttons if b["type"] in ("sequence","flash")])
        self.refresh_light_controls()
        if st["logs_version"]!=self.last_log_version:
            self.logview.set_events(st["logs"],follow=False)
            self.recent.set_events(st["logs"][:5],follow=True)
            self.last_log_version=st["logs_version"]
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
