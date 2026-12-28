"""Valgfri ECS-transport over eksisterende E-Link-protokoll v1."""
import hmac
import json
import math
import threading
from pathlib import PureWindowsPath

COMMANDS = frozenset({
    "spill_sang", "spill_sang_fra_kort", "get_lydklipp", "qlc_input",
    "get_status", "get_database", "save_card", "delete_card", "light_input", "elc_input",
})


def load_elink():
    try:
        from elink import ELink, _native
    except ImportError as exc:
        raise RuntimeError("Installer riktig C++-wheel for elektra-elink (0.2.0) i ECS-miljøet.") from exc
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


class ELinkManager:
    def __init__(self, *, device_id, tcp_port, udp_port, broadcast_ip,
                 dispatch, log, token="", link_factory=None):
        self.token=token.encode("utf-8")
        factory = link_factory or load_elink()
        self.link = factory(device_id, network_broadcast_ip=broadcast_ip,
                            connect_port=tcp_port, search_port=udp_port)
        self.dispatch = dispatch
        self.log = log
        self.thread = None
        self.closing = threading.Event()

    def start(self):
        self.link.start()
        self.thread = threading.Thread(target=self._loop, daemon=True, name="E-Link Manager")
        self.thread.start()

    def stop(self):
        self.closing.set()
        self.link.stop()
        if self.thread is not None:
            self.thread.join(timeout=2)

    @property
    def running(self):
        return self.link.running and not self.closing.is_set()

    def connections(self):
        return self.link.get_connections()

    def _reply(self, peer, response):
        try:
            if len(json.dumps(response, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 60_000:
                raise ValueError("Svar for stort")
            sent = self.link.send(peer, response)
        except (TypeError, ValueError):
            sent = self.link.send(peer, {
                "request_id": response["request_id"], "success": False,
                "error": "Svaret kan ikke sendes som én E-Link-melding",
            })
        if not sent:
            self.log(f"Svar til {peer!r} kunne ikke leveres")

    def handle(self, peer, payload):
        request_id = payload.get("request_id")
        if not (type(request_id) is int or isinstance(request_id, str) and len(request_id) <= 128):
            request_id = None
        response = {"request_id": request_id, "success": False}
        token = payload.get("token")
        if self.token and (not isinstance(token,str) or
                not hmac.compare_digest(token.encode("utf-8"),self.token)):
            response["error"] = "Ingen tilgang"
        elif request_id is None:
            response["error"] = "request_id mangler eller er ugyldig"
        else:
            command = payload.get("command")
            if not isinstance(command, str) or command not in COMMANDS:
                response["error"] = "Kommando ikke tillatt"
            else:
                try:
                    args = validate_args(command, payload.get("args", []))
                except (ValueError, OverflowError, TypeError) as exc:
                    response["error"] = str(exc)
                else:
                    try:
                        result = self.dispatch(command, args)
                        response.update(success=True, result=result)
                        self.log(f"{peer!r}: {command}")
                    except Exception as exc:
                        self.log(f"{peer!r}: {command} feilet ({type(exc).__name__})")
                        response["error"] = "Kommandoen feilet på serveren"
        self._reply(peer, response)

    def _loop(self):
        previous = set()
        while self.running:
            try:
                item = self.link.receive(timeout=0.5)
                current = set(self.connections())
                for peer in sorted(current - previous):
                    self.log(f"Tilkoblet: {peer!r}")
                for peer in sorted(previous - current):
                    self.log(f"Frakoblet: {peer!r}")
                previous = current
                if item and not self.closing.is_set():
                    self.handle(*item)
            except Exception as exc:
                if not self.closing.is_set():
                    self.log(f"Meldingsfeil: {type(exc).__name__}")
                    self.closing.wait(0.2)
