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


class LinkClient:
    def __init__(self,cfg):
        from ELink_Manager import load_elink
        self.target=cfg["elink_server_id"]; self.token=cfg["elink_token"]
        self.link=load_elink()(cfg["elink_id"],network_broadcast_ip=cfg["elink_broadcast_ip"],
            connect_port=cfg["elink_tcp_port"],search_port=cfg["elink_udp_port"])
        self.lock=threading.Lock()
        self.closed=threading.Event()
        self.link.add_connection(self.target); self.link.start()

    def request(self,command,args):
        with self.lock:
            end=time.monotonic()+10
            while not self.link.is_connected(self.target):
                if self.closed.wait(.1): raise ConnectionError("E-Link er stengt")
                if time.monotonic()>=end: raise TimeoutError("Fant ikke server-ID via E-Link")
            ident=uuid.uuid4().hex
            if command in ("get_status","get_lydklipp","get_database"): args=[]
            message=dict(request_id=ident,command=command,args=args)
            if self.token:message["token"]=self.token
            if not self.link.send(self.target,message):
                raise ConnectionError("Kunne ikke sende E-Link-kommando")
            end=time.monotonic()+8
            while time.monotonic()<end and not self.closed.is_set():
                item=self.link.receive(timeout=.25)
                if item and item[0]==self.target and item[1].get("request_id")==ident:
                    reply=item[1]
                    if not reply.get("success"): raise RuntimeError(reply.get("error","Avvist"))
                    return reply.get("result")
            raise TimeoutError("Ingen respons fra ECS")

    def close(self):
        self.closed.set()
        self.link.stop()
