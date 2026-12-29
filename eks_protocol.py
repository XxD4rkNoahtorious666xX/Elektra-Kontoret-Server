"""Legacy EKS JSON/TCP, streaming MP3 og E-Link klienttransport."""
from __future__ import annotations
import json
import socket
import threading
import time
import uuid
from pathlib import Path

MAX_HEADER=65536
MAX_REPLY=16*1024*1024
MP3_HEADER=1024
MAX_MP3=100*1024*1024


def encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")


def recv_request(sock):
    """Les til ett komplett JSON-objekt, også ved TCP-fragmentering.
    MP3 bruker den historiske 1024-byte utfylte headeren."""
    buf=bytearray()
    decoder=json.JSONDecoder()
    while len(buf)<MAX_HEADER:
        chunk=sock.recv(min(1024,MAX_HEADER-len(buf), MP3_HEADER-len(buf) if len(buf)<MP3_HEADER else 1024))
        if not chunk: raise ConnectionError("Ufullstendig forespørsel")
        buf.extend(chunk)
        try:
            text=buf.decode("utf-8")
            stripped=text.lstrip()
            msg,end=decoder.raw_decode(stripped)
        except (UnicodeDecodeError,json.JSONDecodeError):
            continue
        if not isinstance(msg,list) or len(msg)!=2 or not isinstance(msg[0],str) or not isinstance(msg[1],list):
            raise ValueError("Forventet [kommando, parametre]")
        end_bytes=len(text[:len(text)-len(stripped)+end].encode("utf-8"))
        if msg[0]=="save_mp3":
            if end_bytes>MP3_HEADER: raise ValueError("MP3-header for stor")
            while len(buf)<MP3_HEADER:
                data=sock.recv(MP3_HEADER-len(buf))
                if not data: raise ConnectionError("Ufullstendig MP3-header")
                buf.extend(data)
            if bytes(buf[end_bytes:MP3_HEADER]).strip(): raise ValueError("Ugyldig MP3-header")
            return msg[0],msg[1],bytes(buf[MP3_HEADER:])
        if stripped[end:].strip(): raise ValueError("Bare én forespørsel per TCP-forbindelse")
        return msg[0],msg[1],b""
    raise ValueError("Forespørsel for stor")


def recv_reply(sock):
    chunks=[]; total=0
    while True:
        try: chunk=sock.recv(65536)
        except socket.timeout:
            if chunks: break
            raise
        if not chunk: break
        total+=len(chunk)
        if total>MAX_REPLY: raise ValueError("Svar for stort")
        chunks.append(chunk)
    if not chunks: raise ConnectionError("Serveren returnerte ikke noe svar")
    # Eldre EKS kunne sende ["OK", rows] etterfulgt av en tekstverdi.
    text=b"".join(chunks).decode("utf-8").lstrip()
    response,_=json.JSONDecoder().raw_decode(text)
    if isinstance(response,dict) and response.get("success") is False:
        raise RuntimeError(response.get("error","Serverfeil"))
    return response


class TcpClient:
    def __init__(self,host,port,timeout=8):
        self.host,self.port,self.timeout=host,port,timeout

    def request(self,command,args):
        with socket.create_connection((self.host,self.port),timeout=self.timeout) as s:
            s.settimeout(self.timeout)
            s.sendall(encode([command,args]))
            # Half-close breaks no historical request/reply behavior, and signals EOF.
            s.shutdown(socket.SHUT_WR)
            return recv_reply(s)

    def upload(self,path,progress=lambda n:None):
        path=Path(path)
        if path.suffix.lower()!=".mp3" or not path.is_file(): raise ValueError("Velg en MP3-fil")
        size=path.stat().st_size
        if not 0<size<=MAX_MP3: raise ValueError("MP3 må være 1 byte–100 MiB")
        header=encode(["save_mp3",[path.name,size]])
        if len(header)>MP3_HEADER: raise ValueError("Filnavnet er for langt")
        with socket.create_connection((self.host,self.port),timeout=self.timeout) as s:
            s.settimeout(15); s.sendall(header.ljust(MP3_HEADER,b" "))
            sent=0
            with path.open("rb") as f:
                while sent<size:
                    chunk=f.read(min(65536,size-sent))
                    if not chunk: raise IOError("Filen ble endret under opplasting")
                    s.sendall(chunk); sent+=len(chunk); progress(sent*100//size)
            s.shutdown(socket.SHUT_WR)
            return recv_reply(s)


def load_elink():
    try:
        from elink import ELink, StreamEvent, JSONLinesDecoder, _native
        if not hasattr(ELink,"receive_event"):raise ImportError("E-Link 0.3 kreves")
    except ImportError as exc:
        raise RuntimeError("Installer E-Link 0.3.0 i samme Python-miljø.") from exc
    return ELink


class LinkClient:
    def __init__(self,cfg):
        self.target=cfg["elink_server_id"];self.token=cfg["elink_token"]
        self.link=load_elink()(cfg["elink_id"],network_broadcast_ip=cfg["elink_broadcast_ip"],
            connect_port=cfg["elink_tcp_port"],search_port=cfg["elink_udp_port"])
        self.lock=threading.Lock()
        self.closed=threading.Event()
        self.link.add_connection(self.target)
        if self.link.start() is False:
            error=self.link.last_error or "Kunne ikke starte E-Link"
            self.link.stop()
            raise RuntimeError(error)

    def _session(self):
        deadline=time.monotonic()+10
        while not self.closed.is_set():
            session=self.link.get_session(self.target)
            if session is not None:return session
            if time.monotonic()>=deadline:raise TimeoutError("Fant ikke server-ID via E-Link")
            self.closed.wait(.05)
        raise ConnectionError("E-Link er stengt")

    def _send(self,session,data,deadline):
        while not self.closed.is_set() and self.link.get_session(self.target)==session:
            if self.link.send(self.target,data,session=session):return
            if time.monotonic()>=deadline:raise TimeoutError("E-Link sendekø er full")
            self.closed.wait(.01)
        raise ConnectionError("E-Link-forbindelsen ble brutt")

    def _reply(self,session,ident,decoder,deadline):
        while time.monotonic()<deadline and not self.closed.is_set():
            event=self.link.receive_event(timeout=.1)
            if event is None:
                if self.link.get_session(self.target)!=session:raise ConnectionError("E-Link-forbindelsen ble brutt")
                continue
            if event.sender!=self.target or event.session!=session:continue
            if event.kind=="disconnected":raise ConnectionError("E-Link-forbindelsen ble brutt")
            if event.kind!="data":continue
            for reply in decoder.feed(event.data):
                if isinstance(reply,dict) and reply.get("request_id")==ident:
                    return reply
        raise TimeoutError("Ingen respons fra ECS")

    def _header(self,session,command,args,ident,deadline):
        message=dict(request_id=ident,command=command,args=args)
        if self.token:message["token"]=self.token
        self._send(session,encode(message)+b"\n",deadline)

    def _reset(self,session):
        if not self.closed.is_set():
            if self.link.get_session(self.target)==session:self.link.disconnect(self.target)
            self.link.add_connection(self.target)

    def request(self,command,args):
        from elink import JSONLinesDecoder
        with self.lock:
            session=self._session()
            ident=uuid.uuid4().hex
            if command in ("get_status","get_lydklipp","get_database"):args=[]
            deadline=time.monotonic()+8
            try:
                self._header(session,command,args,ident,deadline)
                reply=self._reply(session,ident,JSONLinesDecoder(),deadline)
            except Exception:
                self._reset(session)
                raise
            if not reply.get("success"):raise RuntimeError(reply.get("error","Avvist"))
            return reply.get("result")

    def upload(self,path,progress=lambda n:None):
        from elink import JSONLinesDecoder
        path=Path(path)
        if path.suffix.lower()!=".mp3" or not path.is_file():raise ValueError("Velg en MP3-fil")
        size=path.stat().st_size
        if not 0<size<=MAX_MP3:raise ValueError("MP3 må være 1 byte–100 MiB")
        with self.lock:
            session=self._session()
            ident=uuid.uuid4().hex
            decoder=JSONLinesDecoder()
            deadline=time.monotonic()+8
            try:
                self._header(session,"save_mp3",[path.name,size],ident,deadline)
                reply=self._reply(session,ident,decoder,deadline)
            except Exception:
                self._reset(session)
                raise
            if not reply.get("success"):raise RuntimeError(reply.get("error","Avvist"))
            try:
                if reply.get("phase")!="ready":raise RuntimeError("Uventet svar på MP3-forespørsel")
                deadline=time.monotonic()+300
                sent=0
                with path.open("rb") as stream:
                    while sent<size:
                        part=stream.read(min(65536,size-sent))
                        if not part:raise IOError("Filen ble endret under opplasting")
                        self._send(session,part,min(deadline,time.monotonic()+15))
                        sent+=len(part)
                        progress(min(99,sent*100//size))
                reply=self._reply(session,ident,decoder,min(deadline,time.monotonic()+30))
                if not reply.get("success") or reply.get("phase")!="complete":
                    raise RuntimeError(reply.get("error","Opplasting ikke bekreftet"))
                progress(100)
                return reply.get("result")
            except Exception:
                self._reset(session)
                raise

    def close(self):
        self.closed.set()
        self.link.stop()
