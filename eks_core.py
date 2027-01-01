"""EKS servermotor uavhengig av GUI. Eksisterende lysmanagere beholdes."""
from __future__ import annotations
import math
import collections
import os
import queue
import socket
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path, PureWindowsPath
from ELink_Manager import ELinkManager, validate_args
from eks_config import DATA_ROOT, validate
from eks_protocol import recv_request, encode, MAX_MP3
from eks_waveform import sound_envelope
import database as db

DB_NAME="min_database.db"


class MP3Upload:
    """One bounded, streaming upload. Publish only after all bytes arrive."""
    def __init__(self,path,size,closing,log):
        self.path=path
        self.remaining=size
        self.closing=closing
        self.log=log
        self.deadline=time.monotonic()+300
        self.idle_until=time.monotonic()+15
        fd,self.temp=tempfile.mkstemp(prefix=".upload-",dir=path.parent)
        self.stream=os.fdopen(fd,"wb")

    def check(self):
        if self.closing.is_set() or time.monotonic()>min(self.deadline,self.idle_until):
            raise TimeoutError("Opplasting avbrutt")

    def write(self,data):
        self.check()
        if len(data)>self.remaining:raise ValueError("Ugyldig filstørrelse")
        self.stream.write(data)
        self.remaining-=len(data)
        self.idle_until=time.monotonic()+15

    def finish(self):
        self.check()
        if self.remaining:raise ValueError("Ufullstendig MP3-fil")
        self.stream.close()
        os.replace(self.temp,self.path)
        self.log("MP3 mottatt: "+self.path.name)
        return "MP3-fil mottatt og lagret"

    def abort(self):
        self.stream.close()
        if os.path.exists(self.temp):os.unlink(self.temp)


class ServerCore:
    def __init__(self, cfg, *, song_dir=None, light_factory=None, audio_enabled=True):
        self.cfg=validate(cfg,"Server")
        self.song_dir=Path(song_dir or DATA_ROOT/"Server"/"sanger_kontoret")
        self.song_dir.mkdir(parents=True,exist_ok=True)
        self.light_factory=light_factory; self.audio_enabled=audio_enabled
        self.lock=threading.RLock()
        self.lifecycle=threading.Lock()
        self.closing=threading.Event()
        self.stop_song=threading.Event()
        self.logs=collections.deque(maxlen=2000)
        self.log_version=0
        self.broadcasts=set()
        self.songs=queue.Queue(maxsize=1)
        self.state=dict(running=False,tcp=False,elink=False,elink_error="",audio=False,
                        song=None,playing=False,elapsed=0.,duration=0.,spotify_paused=False,spotify_muted=False,audio_error="",play_phase="Klar",waveform=())
        self.requests=set()
        self.slots=threading.BoundedSemaphore(8)
        self.listener=None; self.accept_thread=None; self.music_thread=None
        self.light=None; self.elink=None
        self.upload_until=0.0
        self.started=False

    def log(self,message):
        with self.lock:
            self.logs.appendleft(f"{datetime.now():%H:%M:%S}; [{threading.current_thread().name}] {message}")
            self.log_version+=1

    def update(self,**values):
        with self.lock: self.state.update(values)

    def snapshot(self):
        with self.lock:
            out=dict(self.state, broadcasts=sorted(self.broadcasts),logs_version=self.log_version,
                     logs=list(self.logs))
        light=self.light
        out["light"]={"connected":False,"latency_ms":None,"phase":"Av","buttons":[]}
        if light is not None:
            if self.cfg["LIGHT_SYSTEM"]=="ELC+":
                out["light"]=light.snapshot()
            else:
                out["light"]=dict(connected=light.ws is not None,latency_ms=light.latency_ms,
                                  phase=light.phase,buttons=[],error=light.last_error)
        elif self.cfg["LIGHT_SYSTEM"]=="ELC+" and not self.cfg["ELC_API_KEY"]:
            out["light"].update(phase="API-nøkkel mangler",error="Oppgi API-nøkkel i Innstillinger → Lysstyring og start serveren på nytt.")
        out["peers"]=[]
        out["peer_traffic"]={}
        if self.elink is not None and self.elink.running:
            try:
                out["peers"]=sorted(self.elink.connections())
                out["peer_traffic"]=self.elink.traffic_snapshot(out["peers"])
            except Exception: pass
        return out

    def list_songs(self):
        return sorted((p.stem for p in self.song_dir.iterdir() if p.is_file() and p.suffix.lower()==".mp3"),key=str.casefold)

    def song_path(self,name):
        candidate=self.song_dir/(name+".mp3")
        if candidate.is_file(): return candidate
        return next((p for p in self.song_dir.iterdir() if p.is_file() and p.suffix.lower()==".mp3" and p.stem.casefold()==name.casefold()),candidate)

    def _new_light(self):
        if self.cfg["LIGHT_SYSTEM"]=="Ingen":return None
        if self.cfg["LIGHT_SYSTEM"]=="ELC+" and not self.cfg["ELC_API_KEY"]:
            self.log("ELC+: API-nøkkel mangler. Lyd og nettverk kan fortsatt brukes.")
            return None
        if self.light_factory: return self.light_factory(self.cfg,self.log)
        if self.cfg["LIGHT_SYSTEM"]=="ELC+":
            from ELC_Manager import ELCManager
            return ELCManager(self.cfg["ELC_IP"],self.cfg["ELC_PORT"],self.cfg["ELC_API_KEY"],self.log)
        from QLC_Manager import QLCManager
        return QLCManager(self.cfg["QLC_IP"],self.cfg["QLC_OSC_input_port"],self.cfg["QLC_web_port"],self.log)

    def start(self):
        with self.lifecycle:
            if self.started: raise RuntimeError("Servermotoren er allerede startet")
            self.started=True
            db.Make_a_table(DB_NAME)
            try:
                if self.cfg["legacy_tcp_enabled"]:
                    self.listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
                    # Avoid SO_REUSEADDR on Windows (could steal another process's port).
                    if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
                        self.listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                    else: self.listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                    self.listener.bind((self.cfg["bind_host"],self.cfg["serverPort"]))
                    self.listener.listen(16); self.listener.settimeout(.4)
                    self.update(tcp=True)
                self.light=self._new_light()
                if self.light is not None:self.light.start()
                if self.light is not None and self.cfg["LIGHT_SYSTEM"]=="QLC+" and self.cfg["qlc_project"]:
                    self.set_project(self.cfg["qlc_project"])
                self.music_thread=threading.Thread(target=self._music_loop,name="Musikkspiller",daemon=False)
                self.music_thread.start()
                self.update(running=True)
                if self.listener is not None:
                    self.accept_thread=threading.Thread(target=self._accept,name="TCP-server",daemon=True)
                    self.accept_thread.start()
                    self.log(f"TCP lytter på {self.cfg['bind_host']}:{self.cfg['serverPort']}")
                if self.cfg["elink_enabled"]:
                    try:
                        self.elink=ELinkManager(device_id=self.cfg["elink_id"],tcp_port=self.cfg["elink_tcp_port"],
                            udp_port=self.cfg["elink_udp_port"],broadcast_ip=self.cfg["elink_broadcast_ip"],
                            token=self.cfg["elink_token"],output_token=self.cfg["elink_output_token"],dispatch=self.dispatch,upload_factory=self.begin_mp3,log=lambda m:self.log("E-Link: "+m))
                        self.elink.start(); self.update(elink=True)
                        self.log("E-Link aktiv som "+self.cfg["elink_id"])
                    except Exception as e:
                        self.update(elink_error=str(e)); self.log("E-Link oppstart feilet: "+str(e))
                        if self.elink:
                            try:self.elink.stop()
                            except Exception:pass
                        self.elink=None
                self.log("Server startet")
            except Exception:
                self._stop()
                raise

    def stop(self):
        with self.lifecycle:
            self._stop()

    def _stop(self):
        self.closing.set(); self.stop_song.set()
        self.set_upload_enabled(False)
        if self.listener is not None:
            try:self.listener.close()
            except OSError:pass
            self.listener=None
        with self.lock: clients=list(self.requests)
        for sock in clients:
            try:sock.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            try:sock.close()
            except OSError:pass
        if self.accept_thread and self.accept_thread.is_alive(): self.accept_thread.join(1)
        if self.music_thread and self.music_thread.is_alive():
            # This is run on a worker, not the Qt GUI thread; wait for Spotify/light release.
            self.music_thread.join()
        if self.elink is not None:
            try:self.elink.stop()
            except Exception as e:self.log("E-Link stoppfeil: "+str(e))
            self.elink=None
        if self.light is not None:
            try:
                if self.light.thread.is_alive():
                    self.light.submit("close")
                    self.light.thread.join(timeout=15)
                    if self.light.thread.is_alive():self.log("Lysmanager rakk ikke avslutte innen 15 sekunder")
            except Exception as e:self.log("Lysmanager stoppfeil: "+str(e))
            self.light=None
        self.update(running=False,tcp=False,elink=False,audio=False)
        self.log("Server stoppet")

    def _accept(self):
        listener=self.listener
        while not self.closing.is_set():
            try:sock,_=listener.accept()
            except socket.timeout:continue
            except OSError:break
            if not self.slots.acquire(False):
                try:sock.sendall(encode(dict(success=False,error="Serveren er opptatt")))
                except OSError:pass
                sock.close(); continue
            with self.lock:self.requests.add(sock)
            threading.Thread(target=self._handle,args=(sock,),name="TCP-klient",daemon=True).start()

    def _handle(self,sock):
        try:
            with sock:
                sock.settimeout(10)
                command,args,initial=recv_request(sock)
                self.log(f"TCP: {command}")
                try:
                    if command=="save_mp3":
                        response=self.receive_mp3(sock,args,initial)
                    else:
                        result=self.dispatch(command,args)
                        response=["OK",result] if command=="get_database" else result
                except Exception as e:
                    response=dict(success=False,error=str(e))
                    self.log(f"{command} avvist: {e}")
                sock.sendall(encode(response))
        except (OSError,ValueError,ConnectionError) as e:
            if not self.closing.is_set():self.log("TCP-feil: "+str(e))
        finally:
            with self.lock:self.requests.discard(sock)
            self.slots.release()

    def set_remote_controls(self,button,card):
        with self.lock:
            self.cfg.update(godta_knapp=button,godta_kort=card)

    def set_upload_enabled(self,enabled):
        with self.lock:
            if enabled and (self.closing.is_set() or not (self.state["tcp"] or self.state["elink"])):
                raise RuntimeError("Start TCP-serveren eller E-Link først.")
            self.upload_until=time.monotonic()+300 if enabled else 0.0
            self.log("MP3-mottak åpnet i 5 min" if enabled else "MP3-mottak stengt")

    def upload_seconds(self):
        with self.lock:
            return max(0,math.ceil(self.upload_until-time.monotonic()))

    def begin_mp3(self,args):
        if not self.upload_seconds() or self.closing.is_set():
            raise PermissionError("MP3-mottak er stengt. Åpne det under Innstillinger → Generelt på serveren.")
        if len(args)!=2 or not isinstance(args[0],str) or type(args[1]) is not int:
            raise ValueError("Ugyldig MP3-header")
        name,size=args
        if (PureWindowsPath(name).name!=name or any(ord(c)<32 or c in ':*?<>|/\\\"' for c in name)
                or not name.lower().endswith(".mp3") or len(name)>200):
            raise ValueError("Ugyldig MP3-filnavn")
        if not 0<size<=MAX_MP3:raise ValueError("MP3 må være 1 byte–100 MiB")
        return MP3Upload(self.song_dir/("M_"+name),size,self.closing,self.log)

    def receive_mp3(self,sock,args,initial):
        transfer=self.begin_mp3(args)
        try:
            transfer.write(initial)
            while transfer.remaining:
                transfer.check()
                part=sock.recv(min(65536,transfer.remaining))
                if not part:raise ConnectionError("Ufullstendig MP3-fil")
                transfer.write(part)
            return transfer.finish()
        finally:
            transfer.abort()

    def dispatch(self,command,args,*,local=False):
        if self.closing.is_set():raise RuntimeError("Serveren avsluttes")
        if command=="get_status":
            st=self.snapshot()
            # Keep logs and secrets out of API status.
            return {k:st[k] for k in ("running","tcp","elink","audio","song","playing","elapsed","duration",
                    "spotify_paused","spotify_muted","broadcasts")} | dict(spiller=st["playing"],sang=st["song"],
                    lys_system=self.cfg["LIGHT_SYSTEM"],godta_knapp=self.cfg["godta_knapp"],godta_kort=self.cfg["godta_kort"],mp3_seconds=self.upload_seconds())
        if command=="get_lydklipp":return self.list_songs()
        if command=="get_database":return db.Hent_tabell(DB_NAME)
        if not isinstance(args,list):raise ValueError("Parametre må være en liste")
        args=list(args)
        if command=="spill_sang":
            if len(args)==3 and args[1]==False:args.extend([False,"",""])
            args=validate_args(command,args)
            if not local and not self.cfg["godta_knapp"]:return 2 if args[1] else 4
            return self.queue_song(args,detail=True) if local else self.queue_song(args)
        if command=="spill_sang_fra_kort":
            if not local and not self.cfg["godta_kort"]:return [False,None]
            args=validate_args(command,args)
            song=db.hent_sang_fra_kortid(DB_NAME,args[1])
            if song is None:
                self.log("RFID: Kort ikke registrert")
                if local:raise ValueError("Kortet er ikke registrert.")
                return [False,None]
            self.log("RFID: Kort gjenkjent")
            values=validate_args("spill_sang",list(song))
            if local:return self.queue_song(values,detail=True)
            return [True,self.queue_song(values)]
        if local and command in ("create_card_local","edit_card_local"):
            values=validate_args("save_card",args)
            result=db.save_card(DB_NAME,*values[1:],mode="create" if command=="create_card_local" else "edit")
            self.log("RFID: Kort opprettet" if command=="create_card_local" else "RFID: Kort oppdatert")
            return result
        if command=="save_card":
            # Old TCP client sends volume as a string.
            if len(args) in (8,9):
                args[-4]=float(args[-4])
            values=validate_args(command,args)
            return db.save_card(DB_NAME,*values[1:])
        if command=="delete_card":
            # Historical UI allowed deletion using just ID or just name.
            if len(args)==3 and args[0]==DB_NAME: args=args[1:]
            if len(args)!=2 or not all(isinstance(v,str) for v in args) or not any(v.strip() for v in args):
                raise ValueError("Oppgi kort-ID eller navn")
            result=db.delete_card(DB_NAME,*args)
            if result.startswith("Slettet"):self.log("RFID: Kort slettet")
            return result
        if command in ("light_input","qlc_input","elc_input"):
            args=validate_args(command,args)
            if command=="elc_input" and self.cfg["LIGHT_SYSTEM"]!="ELC+":return False
            return self.light_input(*args,confirm=local)
        raise ValueError("Ukjent ECS-kommando")

    @staticmethod
    def _await_light(future):
        try:return future.result(timeout=12)
        except TimeoutError as exc:
            if future.cancel():raise TimeoutError("Testkommando utløpt før den ble sendt.") from exc
            raise TimeoutError("Ingen bekreftelse innen tidsfristen. Kontroller lysmotoren.") from exc

    def test_light(self):
        if self.light is None:raise RuntimeError("Ingen aktiv lysmotor. Kontroller innstillingene.")
        self._await_light(self.light.submit("refresh"))
        return "Forbindelsen er bekreftet"

    def light_input(self, name, value, *, confirm=False):
        if self.light is None:raise RuntimeError("Ingen aktiv lysmotor. Kontroller innstillingene.")
        elc=self.cfg["LIGHT_SYSTEM"]=="ELC+"
        name=name if elc or name.startswith("/") else "/"+name
        future=self.light.submit("input" if elc else "osc",name,value)
        def done(f):
            if not f.cancelled() and f.exception():self.log("Lyskommando feilet: "+str(f.exception()))
        future.add_done_callback(done)
        if confirm:
            result=self._await_light(future)
            if elc and result is False:return "Ingen aktiv test fra ECS å deaktivere"
            return "ELC+ bekreftet testkommandoen" if elc else "OSC sendt (UDP gir ingen mottaksbekreftelse)"
        return not (future.done() and (future.cancelled() or future.exception() is not None))

    def set_project(self,path):
        if self.cfg["LIGHT_SYSTEM"]!="QLC+" or self.light is None:raise ValueError("QLC+ er ikke valgt")
        if self.snapshot()["song"]:raise RuntimeError("Vent til lydklippet er ferdig")
        return self.light.submit("project",str(path))

    def broadcast(self,name,value):
        if not name:return
        with self.lock:
            if value:self.broadcasts.add(name)
            else:self.broadcasts.discard(name)
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
                sock.sendto(encode([name,value]),(self.cfg["broadcast_ip"],self.cfg["broadcast_port"]))
        except OSError as e:self.log(f"Broadcast {name} feilet: {e}")
        else:self.log(f"Broadcast: {name} = {value}")
        # The transports are independent: a UDP failure must not prevent E-Link.
        link=self.elink
        if link is not None:
            try:link.broadcast_output(name,value)
            except Exception as e:self.log(f"E-Link broadcast {name} feilet: {type(e).__name__}")

    def queue_song(self,args,*,detail=False):
        name,start=args[:2]
        def reject(reason,code):
            if detail:raise RuntimeError(reason)
            return code
        with self.lock:
            if start:
                if self.closing.is_set():return reject("Serveren stopper.",2)
                if not self.state["audio"]:return reject("Lydmotoren er ikke klar. Kontroller lydstatus og logg.",2)
                if self.state["song"] is not None:return reject("Et lydklipp er allerede aktivt. Stopp det først.",2)
                if not name or not self.song_path(name).is_file():return reject("Lydklippet finnes ikke på serveren.",2)
                self.stop_song.clear()
                self.state.update(song=name,playing=False,elapsed=0.,duration=0.,audio_error="",play_phase="Klargjør",waveform=())
                self.songs.put_nowait(args)
                return 1
            if self.state["song"] is not None and (name is None or name==self.state["song"]):
                self.stop_song.set();self.state["play_phase"]="Stopper";return 3
            return reject("Ingen tilsvarende lydklipp er aktivt.",4)

    def _music_loop(self):
        if not self.audio_enabled:return
        try:
            import pygame
            # Avoid pygame.init() initializing a window subsystem.
            pygame.mixer.init()
        except Exception as e:
            self.update(audio_error="Lydmotor utilgjengelig: "+str(e));self.log("Lydmotor utilgjengelig: "+str(e));return
        self.update(audio=True)
        try:
            while not self.closing.is_set():
                try:args=self.songs.get(timeout=.2)
                except queue.Empty:continue
                try:self.play_clip(pygame,args)
                except Exception as e:self.update(audio_error="Avspilling feilet: "+str(e));self.log("Avspilling feilet: "+str(e))
                finally:self.update(song=None,playing=False,elapsed=0.,duration=0.,spotify_paused=False,spotify_muted=False,play_phase="Klar",waveform=())
        finally:
            pygame.mixer.quit(); self.update(audio=False)

    def play_clip(self,pygame,data):
        name,_,volume,pause,scene,event=data
        take=False; started_audio=False; light_attempt=False; session_volumes=[]; paused=False; was_spotify=False; com=None
        music=pygame.mixer.music
        try:
            if self.stop_song.is_set() or self.closing.is_set():return
            if scene and self.light is None:self.log("Lysscene hoppet over: ingen aktiv lysmotor.")
            if scene and self.light is not None:
                self.update(play_phase="Klargjør lys")
                try:
                    if self.cfg["LIGHT_SYSTEM"]=="ELC+":
                        target=scene; wait=4.5
                    else: target=scene if scene.startswith("/") else "/"+scene; wait=3
                    light_attempt=True
                    self.light.submit("begin",target,time.monotonic()+wait).result(wait)
                except Exception as e:self.log("Lys kunne ikke klargjøres; spiller lyd videre: "+str(e))
            if self.stop_song.is_set() or self.closing.is_set():return
            take=True
            self.broadcast("Takeover",1)
            if event!="Takeover":self.broadcast(event,1)
            if pause:
                try:
                    import pythoncom
                    pythoncom.CoInitialize(); com=pythoncom
                    from pycaw.pycaw import AudioUtilities
                    import pyautogui
                    def spotify_sessions():
                        return [s for s in AudioUtilities.GetAllSessions() if s.Process and "spotify" in s.Process.name().lower()]
                    def is_running():
                        return any(s.State==1 for s in spotify_sessions())
                    was_spotify=is_running()
                    for session in spotify_sessions():
                        try:
                            interface=session.SimpleAudioVolume
                            original=interface.GetMasterVolume()
                            interface.SetMasterVolume(0.,None)
                            session_volumes.append((interface,original))
                        except Exception as e:self.log("Kunne ikke dempe Spotify-sesjon: "+str(e))
                    self.update(spotify_muted=bool(session_volumes))
                    if was_spotify and is_running():
                        pyautogui.press("playpause")
                        time.sleep(.15)
                        paused=not is_running()
                        self.update(spotify_paused=paused)
                except Exception as e:self.log("Spotify-kontroll utilgjengelig: "+str(e))
            path=str(self.song_path(name))
            duration=0.;waveform=()
            try:
                # Decode as before for duration. Read the buffer without copying the whole clip.
                sound=pygame.mixer.Sound(path)
                duration=sound.get_length()
                try:waveform=sound_envelope(sound,pygame.mixer.get_init())
                except Exception as exc:self.log("Bølgeform utilgjengelig: "+type(exc).__name__)
                finally:del sound
            except Exception:pass
            if self.stop_song.is_set() or self.closing.is_set():return
            music.load(path);music.set_volume(volume);music.play();started_audio=True
            self.log("Lydklipp startet: "+name)
            self.update(playing=True,duration=duration,play_phase="Spiller",waveform=waveform)
            while music.get_busy() and not self.stop_song.wait(.1) and not self.closing.is_set():
                self.update(elapsed=max(0.,music.get_pos()/1000))
                if pause and com is not None and was_spotify:
                    try:
                        if is_running():
                            pyautogui.press("playpause"); time.sleep(.15)
                            paused=not is_running() or paused
                            self.update(spotify_paused=paused)
                    except Exception:pass
        finally:
            try:music.stop()
            except Exception:pass
            self.update(playing=False,play_phase="Avslutter")
            if started_audio:self.log("Lydklipp avsluttet: "+name)
            for interface,original in session_volumes:
                try:interface.SetMasterVolume(original,None)
                except Exception as e:self.log("Spotify-volum kunne ikke gjenopprettes: "+str(e))
            if paused and was_spotify:
                try:
                    if not is_running():pyautogui.press("playpause")
                except Exception as e:self.log("Spotify kunne ikke gjenopptas: "+str(e))
            if com is not None:
                try:com.CoUninitialize()
                except Exception:pass
            if take:
                self.broadcast("Takeover",0)
                if event!="Takeover":self.broadcast(event,0)
            if light_attempt:
                try:self.light.submit("restore").result(timeout=8)
                except Exception as e:self.log("Lysgjenoppretting feilet eller tok for lang tid: "+str(e))
