"""Valgfri ECS-transport over E-Link 0.3 rå TCP-strøm."""
import hmac
import json
import math
import threading
import time
import uuid
from pathlib import PureWindowsPath

COMMANDS = frozenset({
    "spill_sang", "spill_sang_fra_kort", "get_lydklipp", "qlc_input",
    "get_status", "get_database", "save_card", "delete_card", "light_input", "elc_input",
})


def load_elink():
    try:
        from elink import ELink, StreamEvent, _native
        if not hasattr(ELink,"receive_event") or not hasattr(ELink,"get_session"):
            raise ImportError("E-Link 0.3 kreves")
    except ImportError as exc:
        raise RuntimeError("Installer riktig C++-wheel for elektra-elink (0.3.0) i ECS-miljøet.") from exc
    return ELink


def _text(value, *, optional=False):
    if optional and value is None:
        return ""
    if not isinstance(value, str) or len(value) > 512 or "\x00" in value:
        raise ValueError("Ugyldig tekstparameter")
    if not optional and not value.strip():
        raise ValueError("Påkrevd tekstparameter")
    return value


def _flag(value):
    if type(value) not in (bool, int) or value not in (0, 1):
        raise ValueError("Forventet true/false eller 0/1")
    return bool(value)


def _song(value, start):
    if value is None and not start:
        return None
    value = _text(value)
    if PureWindowsPath(value).name != value or value in (".", "..") or any(c in value for c in '/\\:*?"<>|'):
        raise ValueError("Bruk bare navn på lydklippet, ikke filsti")
    return value


def _play(args):
    if len(args) != 6:
        raise ValueError("spill_sang krever 6 parametre")
    song, start, volume, pause, scene, event = args
    start = _flag(start)
    if type(volume) not in (int, float) or not math.isfinite(volume) or not 0 <= volume <= 1:
        raise ValueError("Volum må være mellom 0 og 1")
    return [_song(song, start), start, volume, _flag(pause),
            _text(scene, optional=True), _text(event, optional=True)]


def validate_args(command, args):
    if not isinstance(args, list):
        raise ValueError("args må være en liste")
    if command == "spill_sang":
        return _play(args)
    if command in ("qlc_input", "light_input", "elc_input"):
        if len(args) != 2 or type(args[1]) is not int or not 0 <= args[1] <= 255:
            raise ValueError("Lyskommando krever navn/adresse og heltall 0–255")
        return [_text(args[0]), args[1]]
    if command in ("get_status", "get_lydklipp"):
        if args:
            raise ValueError("Kommandoen tar ingen parametre")
        return []
    # E-Link får kun tilgang til ECS sin faste database, aldri klientvalgt filsti.
    db = "min_database.db"
    if command == "get_database":
        if args not in ([], [db]):
            raise ValueError("Ugyldig database")
        return [db]
    if command == "spill_sang_fra_kort":
        if len(args) == 2 and args[0] == db:
            args = args[1:]
        if len(args) != 1:
            raise ValueError("Forventet kort-ID")
        return [db, _text(args[0])]
    if command == "delete_card":
        if len(args) == 3 and args[0] == db:
            args = args[1:]
        if len(args) != 2:
            raise ValueError("Forventet kort-ID og navn")
        a,b=_text(args[0], optional=True),_text(args[1], optional=True)
        if not a.strip() and not b.strip(): raise ValueError("Oppgi kort-ID eller navn")
        return [db,a,b]
    if command == "save_card":
        if len(args) == 9 and args[0] == db:
            args = args[1:]
        if len(args) != 8:
            raise ValueError("Forventet kort-ID, navn og seks sangparametre")
        return [db, _text(args[0]), _text(args[1]), *_play(args[2:])]
    raise ValueError("Ukjent kommando")


MAX_LINE = 65536
MAX_REPLY = 1024 * 1024
MAX_UPLOADS = 4


class ELinkManager:
    def __init__(self, *, device_id, tcp_port, udp_port, broadcast_ip,
                 dispatch, log, token="", link_factory=None, upload_factory=None, output_token=""):
        self.token=token.encode("utf-8")
        factory=link_factory or load_elink()
        self.link=factory(device_id, network_broadcast_ip=broadcast_ip,
                          connect_port=tcp_port, search_port=udp_port)
        self.dispatch=dispatch
        self.upload_factory=upload_factory
        self.log=log
        self.thread=None
        self.closing=threading.Event()
        self.sessions={}
        self.output_token=output_token
        self.output_lock=threading.RLock()
        self.active_outputs=set()
        self.traffic_lock=threading.Lock()
        self.traffic={}

    def start(self):
        if self.link.start() is False:
            raise RuntimeError(self.link.last_error or "Kunne ikke starte E-Link")
        self.thread=threading.Thread(target=self._loop, daemon=True, name="E-Link Manager")
        self.thread.start()

    def stop(self):
        self.closing.set()
        self.link.stop()
        if self.thread is not None:
            self.thread.join(timeout=3)

    @property
    def running(self):
        return self.link.running and not self.closing.is_set()

    def connections(self):
        return self.link.get_connections()

    def _traffic(self,peer,session,direction,size):
        # Local UI metadata only; do not keep message content, credentials or history.
        with self.traffic_lock:
            entry=self.traffic.get(peer)
            if entry is None or entry["session"]!=session:return
            entry[direction]+=size
            entry[direction+"_at"]=time.monotonic()

    def traffic_snapshot(self,peers):
        with self.traffic_lock:
            return {peer:dict(self.traffic[peer]) for peer in peers if peer in self.traffic}

    def _send_output(self,peer,session,name,value):
        payload=dict(request_id="ecs-output-"+uuid.uuid4().hex,
                     command="set_output",args=[name,bool(value)])
        if self.output_token:
            payload["token"]=self.output_token
        try:
            data=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode()+b"\n"
            if self.link.send(peer,data,session=session):
                self._traffic(peer,session,"tx",len(data))
                return True
        except Exception as exc:
            self.log(f"Utgang til {peer!r}: {type(exc).__name__}")
            return False
        self.log(f"Utgang {name!r} til {peer!r} kunne ikke sendes")
        return False

    def broadcast_output(self,name,value):
        """Send til alle aktive E-Link-sesjoner, også uten registrering."""
        if not name:return 0
        with self.output_lock:
            if value:self.active_outputs.add(name)
            else:self.active_outputs.discard(name)
            if not self.running:return 0
            sent=0
            for peer in self.connections():
                session=self.link.get_session(peer)
                if session is not None:
                    sent+=self._send_output(peer,session,name,value)
            self.log(f"set_output: {name} = {bool(value)} (sendekø: {sent} enheter)")
            return sent

    def _reply(self,peer,session,response):
        try:
            data=json.dumps(response,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()+b"\n"
            if len(data)>MAX_REPLY:raise ValueError("Svar for stort")
        except (TypeError,ValueError):
            data=json.dumps({"request_id":response["request_id"],"success":False,
                             "error":"Svaret er for stort eller ugyldig"}).encode()+b"\n"
        if not self.link.send(peer,data,session=session):
            self.log(f"Svar til {peer!r} kunne ikke legges i sendekø")
            return False
        self._traffic(peer,session,"tx",len(data))
        return True

    def handle(self,peer,session,payload,state):
        # Firmware replies are not new ECS commands (avoid reply loops).
        if "command" not in payload and type(payload.get("success")) is bool:
            return
        request_id=payload.get("request_id")
        if not (type(request_id) is int or isinstance(request_id,str) and len(request_id)<=128):
            request_id=None
        response={"request_id":request_id,"success":False}
        token=payload.get("token")
        if self.token and (not isinstance(token,str) or not hmac.compare_digest(token.encode("utf-8"),self.token)):
            response["error"]="Ingen tilgang"
        elif request_id is None:
            response["error"]="request_id mangler eller er ugyldig"
        else:
            command=payload.get("command")
            try:
                if command=="save_mp3":
                    args=payload.get("args")
                    if not isinstance(args,list) or self.upload_factory is None:
                        raise ValueError("MP3-opplasting er ikke tilgjengelig")
                    if sum(v["upload"] is not None for v in self.sessions.values())>=MAX_UPLOADS:
                        raise ValueError("For mange samtidige opplastinger")
                    state["upload"]=self.upload_factory(args)
                    state["request_id"]=request_id
                    if not self._reply(peer,session,dict(request_id=request_id,success=True,phase="ready")):
                        raise ConnectionError("Kunne ikke bekrefte opplasting")
                    return
                if not isinstance(command,str) or command not in COMMANDS:
                    raise ValueError("Kommando ikke tillatt")
                args=validate_args(command,payload.get("args",[]))
                result=self.dispatch(command,args)
                response.update(success=True,result=result)
                self.log(f"{peer!r}: {command}")
            except (ValueError,TypeError,OverflowError,PermissionError) as exc:
                response["error"]=str(exc)
            except Exception as exc:
                self.log(f"{peer!r}: {command} feilet ({type(exc).__name__})")
                response["error"]="Kommandoen feilet på serveren"
                if state["upload"] is not None:
                    self._drop(peer,session,disconnect=True)
                    return
        self._reply(peer,session,response)

    def _drop(self,peer,session,disconnect=False):
        with self.traffic_lock:
            if self.traffic.get(peer,{}).get("session")==session:self.traffic.pop(peer,None)
        state=self.sessions.pop((peer,session),None)
        if state and state["upload"] is not None:
            state["upload"].abort()
        if disconnect and self.link.get_session(peer)==session:
            self.link.disconnect(peer)

    def _data(self,peer,session,data):
        key=(peer,session)
        state=self.sessions.get(key)
        if state is None:return
        while data and key in self.sessions:
            transfer=state["upload"]
            if transfer is not None:
                n=min(len(data),transfer.remaining)
                transfer.write(data[:n])
                data=data[n:]
                if transfer.remaining==0:
                    result=transfer.finish()
                    transfer.abort()
                    state["upload"]=None
                    self._reply(peer,session,dict(request_id=state["request_id"],success=True,phase="complete",result=result))
                continue
            line,sep,rest=data.partition(b"\n")
            if len(state["buffer"])+len(line)>MAX_LINE:raise ValueError("Forespørsel for stor")
            state["buffer"].extend(line)
            if not sep:return
            raw=bytes(state["buffer"]);state["buffer"].clear()
            data=rest
            payload=json.loads(raw.decode("utf-8"))
            if not isinstance(payload,dict):raise ValueError("Forventet JSON-objekt")
            self.handle(peer,session,payload,state)

    def _loop(self):
        try:
            while self.running:
                event=self.link.receive_event(timeout=.25)
                if event:
                    peer,session=event.sender,event.session
                    try:
                        if event.kind=="connected":
                            self.sessions[(peer,session)]={"buffer":bytearray(),"upload":None,"request_id":None}
                            with self.traffic_lock:
                                self.traffic[peer]={"session":session,"rx":0,"tx":0,"rx_at":0.,"tx_at":0.}
                            self.log(f"Tilkoblet: {peer!r}")
                            with self.output_lock:
                                for name in sorted(self.active_outputs):
                                    self._send_output(peer,session,name,True)
                        elif event.kind=="disconnected":
                            self._drop(peer,session)
                            self.log(f"Frakoblet: {peer!r}")
                        elif event.kind=="data":
                            if (peer,session) in self.sessions:self._traffic(peer,session,"rx",len(event.data))
                            self._data(peer,session,event.data)
                    except Exception as exc:
                        self.log(f"{peer!r}: E-Link-strøm avbrutt ({type(exc).__name__})")
                        self._drop(peer,session,disconnect=True)
                for (peer,session),state in list(self.sessions.items()):
                    if state["upload"] is not None:
                        try:state["upload"].check()
                        except TimeoutError:self._drop(peer,session,disconnect=True)
        finally:
            for peer,session in list(self.sessions):
                self._drop(peer,session)
