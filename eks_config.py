"""Persistente, validerte innstillinger. Ingen kjøring av gammel config.py."""
from __future__ import annotations
import ast
import copy
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
DATA_ROOT = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share") / "Elektra" / "Kontoret System"
SERVER_DEFAULTS = dict(
    legacy_tcp_enabled=True, bind_host="0.0.0.0", serverPort=12000,
    broadcast_port=5005, broadcast_ip="255.255.255.255", LIGHT_SYSTEM="QLC+",
    QLC_IP="127.0.0.1", QLC_OSC_input_port=7705, QLC_web_port=9999,
    qlc_project="", ELC_IP="127.0.0.1", ELC_PORT=8765, ELC_API_KEY="",
    elink_enabled=False, elink_id="EKS-Server",
    elink_tcp_port=15000, elink_udp_port=25001, elink_broadcast_ip="255.255.255.255",
    elink_token="", elink_output_token="", godta_knapp=True, godta_kort=True,
    serial_port="", auto_start=False,
)
CLIENT_DEFAULTS = dict(server_host="192.168.68.100", server_port=12000,
    transport="TCP", elink_id="EKS-Client", elink_server_id="EKS-Server",
    elink_tcp_port=15002, elink_udp_port=25001, elink_broadcast_ip="255.255.255.255",
    elink_token="", serial_port="", auto_connect=False)


def check_port(value, label):
    if type(value) is not int or not 1 <= value <= 65535:
        raise ValueError(f"{label}: port må være 1–65535")
    return value


def check_id(value, label):
    if not isinstance(value,str) or not value.strip() or len(value)>128 or "\x00" in value:
        raise ValueError(f"{label}: ugyldig ID")
    return value


def validate(data, role):
    defaults = SERVER_DEFAULTS if role == "Server" else CLIENT_DEFAULTS
    cfg = copy.deepcopy(defaults)
    cfg.update({k: copy.deepcopy(v) for k,v in data.items() if k in defaults})
    for k,v in defaults.items():
        if type(v) is bool and type(cfg[k]) is not bool:
            raise ValueError(f"{k}: forventet av/på")
        if type(v) is str and not isinstance(cfg[k],str):
            raise ValueError(f"{k}: forventet tekst")
        if type(v) is int:
            check_port(cfg[k], k)
    socket.inet_aton(cfg["elink_broadcast_ip"])
    check_id(cfg["elink_id"], "E-Link-ID")
    if role == "Server":
        socket.inet_aton(cfg["broadcast_ip"])
        socket.inet_aton(cfg["bind_host"])
        if cfg["LIGHT_SYSTEM"] not in ("QLC+","ELC+","Ingen"):
            raise ValueError("Velg QLC+, ELC+ eller Ingen")
        if (cfg["LIGHT_SYSTEM"]=="QLC+" and not cfg["QLC_IP"].strip()) or (cfg["LIGHT_SYSTEM"]=="ELC+" and not cfg["ELC_IP"].strip()):
            raise ValueError("Lysmotorens adresse mangler")
        if cfg["elink_enabled"]:
            if cfg["legacy_tcp_enabled"] and cfg["elink_tcp_port"] == cfg["serverPort"]:
                raise ValueError("E-Link må ha en annen TCP-port enn ECS TCP")
            if cfg["elink_udp_port"] == cfg["broadcast_port"]:
                raise ValueError("E-Link discovery og ECS broadcast må ha ulike UDP-porter")
        if cfg["elink_token"] and len(cfg["elink_token"])<16:
            raise ValueError("Felles token må være tomt eller ha minst 16 tegn.")
        if cfg["elink_output_token"] and not 16 <= len(cfg["elink_output_token"].encode("utf-8")) <= 128:
            raise ValueError("Utgangstoken må være tomt eller 16–128 byte.")
    else:
        if cfg["transport"] not in ("TCP","E-Link"):
            raise ValueError("Velg TCP eller E-Link")
        check_id(cfg["elink_server_id"], "Server-ID")
        if cfg["elink_server_id"] == cfg["elink_id"]:
            raise ValueError("Server og Client må ha ulike E-Link-ID-er")
        if not cfg["server_host"].strip():
            raise ValueError("Serveradresse mangler")
    return cfg


def read_legacy(path):
    """Importerer bare literal assignments; kjører aldri Python-kode."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8-sig"))
    result={}
    for node in tree.body:
        if isinstance(node,ast.Assign):
            try: value=ast.literal_eval(node.value)
            except (ValueError,SyntaxError): continue
            for target in node.targets:
                if isinstance(target,ast.Name): result[target.id]=value
        elif isinstance(node,ast.AnnAssign) and isinstance(node.target,ast.Name):
            try: result[node.target.id]=ast.literal_eval(node.value)
            except (ValueError,SyntaxError): pass
    if "QLC_port" in result and "QLC_OSC_input_port" not in result:
        result["QLC_OSC_input_port"]=result["QLC_port"]
    if "LIGHT_SYSTEM" in result:
        value=str(result["LIGHT_SYSTEM"]).upper().strip()
        result["LIGHT_SYSTEM"]="Ingen" if value in ("INGEN","NONE","OFF") else value if value.endswith("+") else value+"+"
    return result


class ConfigStore:
    def __init__(self, role, root=None, legacy=None):
        self.role=role
        self.folder=Path(root or DATA_ROOT)/role
        self.path=self.folder/"config.json"
        self.legacy=Path(legacy or APP_DIR/"config.py")
        self.defaults=SERVER_DEFAULTS if role=="Server" else CLIENT_DEFAULTS
        self.notice=""
        self.data=copy.deepcopy(self.defaults)

    def migrate_access(self,raw):
        # Do not silently turn an access-controlled installation into an open API.
        if self.role=="Server" and self.data["elink_enabled"] and "elink_token" not in raw:
            self.data["elink_enabled"]=False
            self.notice="Aktiver E-Link på nytt i Innstillinger. Enhetslisten er erstattet av et valgfritt felles token."

    def load(self):
        if self.path.exists():
            try:
                raw=json.loads(self.path.read_text(encoding="utf-8"))
                self.data=validate(raw,self.role)
                self.migrate_access(raw)
            except Exception:
                # Never silently overwrite malformed data.
                self.notice="Kunne ikke lese config.json. Standardverdier vises; eksisterende fil bevares til du lagrer."
        elif self.role=="Server" and self.legacy.is_file():
            try:
                raw=read_legacy(self.legacy)
                self.data=validate(raw,self.role)
                self.notice="Innstillinger importert automatisk fra gammel config.py."
                self.migrate_access(raw)
                self.save(self.data)
            except Exception:
                self.notice="Kunne ikke importere alle gamle innstillinger. Kontroller Innstillinger; originalen er urørt."
        return copy.deepcopy(self.data)

    def save(self,data):
        cfg=validate(data,self.role)
        self.folder.mkdir(parents=True,exist_ok=True)
        if self.path.exists():
            import shutil
            shutil.copy2(self.path,self.folder/"config.backup.json")
        fd,tmp=tempfile.mkstemp(prefix=".config-",suffix=".json",dir=self.folder)
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as f:
                json.dump(cfg,f,ensure_ascii=False,indent=2); f.write("\n")
                f.flush(); os.fsync(f.fileno())
            os.replace(tmp,self.path)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
        self.data=copy.deepcopy(cfg)
        return cfg
