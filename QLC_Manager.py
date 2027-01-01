import time
import queue
import threading
import xml.etree.ElementTree as ET
from concurrent.futures import Future
import websocket
from pythonosc.udp_client import SimpleUDPClient

def qlc_query(ws, command, ident=None):
    ws.send('|'.join(['QLC+API', command] + ([] if ident is None else [str(ident)])))
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        ws.settimeout(max(0.01, deadline-time.monotonic()))
        try:
            p = ws.recv().split('|')
        except websocket.WebSocketTimeoutException as exc:
            raise TimeoutError(f'Ingen respons på {command} (ID: {ident})') from exc
        if p[:2] == ['QLC+API', command]:
            if ident is None:
                return p[2:]
            if len(p) >= 4 and p[2] == str(ident):
                return p[3:]
    raise TimeoutError(command)

def qlc_pairs(values):
    if len(values)%2 and values[-1] == '': values = values[:-1]
    if len(values)%2: raise ValueError('Uventet liste fra QLC+')
    return dict(zip(values[::2], values[1::2]))

class QLCManager:
    def __init__(self, host, osc_port, web_port=9999, log=print):
        self.host, self.osc_port, self.web_port = host, osc_port, web_port
        self.log = log
        self.jobs = queue.Queue()
        self.ws = None
        self.widgets = None
        self.current = None
        self.saved = None
        self.flash_ids = set()
        self.flash_names = {"strobe", "bobler", "blackout"}
        self.excluded_ids = set()
        self.excluded_names = {"server: stopp takeover", "reset hoder", "bpm tap"}
        self.latency_ms = None
        self.phase = "Starter"
        self.last_error = None
        self.thread = threading.Thread(target=self.run, name="QLC+ Manager", daemon=True)

    def start(self):
        self.thread.start()

    def submit(self, action, *args):
        future = Future()
        self.jobs.put((action, args, future))
        return future

    def disconnect(self):
        if self.ws is not None:
            try: self.ws.close()
            except Exception: pass
        self.ws = None
        self.widgets = None
        self.current = None
        self.latency_ms = None

    def connect(self):
        if self.ws is None:
            self.ws = websocket.create_connection(f"ws://{self.host}:{self.web_port}/qlcplusWS", timeout=3)
            self.log(f"QLC+: WebSocket tilkoblet {self.host}:{self.web_port}")
        return self.ws

    def project(self, path):
        root = ET.parse(path).getroot()
        ids = set()
        excluded = set()
        console = root.find("{*}VirtualConsole")
        if console is None: raise ValueError("Prosjektet mangler VirtualConsole")
        for node in console.iter():
            if node.tag.split('}')[-1].lower() != 'button':
                continue
            mode = node.get('Action', node.get('Mode', ''))
            for child in node:
                if child.tag.split('}')[-1].lower() in ('action', 'mode'):
                    mode = child.text or mode
            if mode.strip().lower() == 'flash' and node.get('ID') is not None:
                ids.add(node.get('ID'))
            function = node.find("{*}Function")
            if node.get("Caption", "").strip().casefold() in self.excluded_names or (function is not None and function.get("ID") == "4294967295"):
                excluded.add(node.get("ID"))
        self.excluded_ids = excluded
        self.flash_ids = ids
        self.saved = None
        self.disconnect()
        self.log(f'QLC+: Prosjekt lest, {len(ids)} Flash-knapper funnet')

    def is_flash(self, ident, widget):
        return ident in self.flash_ids or (not self.flash_ids and widget.get("name", "").strip().casefold() in self.flash_names)

    def excluded(self, ident, widget):
        return "button" in widget["type"].lower() and (ident in self.excluded_ids or widget["name"].strip().casefold() in self.excluded_names)

    def batch_query(self, command, ids, deadline=None):
        ws = self.connect()
        pending = set(ids)
        values = {}
        end = min(time.monotonic()+5, deadline or float('inf'))
        # Bounded batches avoid filling the socket buffers on large projects.
        ids = list(pending)
        for offset in range(0, len(ids), 64):
            waiting = set(ids[offset:offset+64])
            for ident in waiting:
                remaining = end-time.monotonic()
                if remaining <= 0: raise TimeoutError(command)
                ws.settimeout(remaining)
                ws.send(f'QLC+API|{command}|{ident}')
            while waiting:
                remaining = end-time.monotonic()
                if remaining <= 0: raise TimeoutError(command)
                ws.settimeout(remaining)
                parts = ws.recv().split('|')
                if len(parts)>=4 and parts[:2]==['QLC+API',command] and parts[2] in waiting:
                    values[parts[2]]=parts[3]
                    waiting.remove(parts[2])
        return values

    def capture(self, refresh=False, deadline=None):
        ws = self.connect()
        if refresh or self.widgets is None:
            names = qlc_pairs(qlc_query(ws, 'getWidgetsList'))
            kinds = self.batch_query('getWidgetType', names, deadline)
            self.widgets = {i:dict(name=name,type=kinds[i]) for i,name in names.items()
                            if kinds[i].lower() in ('button','slider','vcbutton','vcslider')
                            and not self.excluded(i,dict(name=name,type=kinds[i]))}
        started = time.monotonic()
        values = self.batch_query('getWidgetStatus', self.widgets, deadline)
        self.latency_ms = (time.monotonic()-started)*1000
        self.current = {i:dict(v,value=int(values[i])) for i,v in self.widgets.items()}
        return self.current

    def apply(self, target, current=None, deadline=None):
        def check():
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError('QLC+ scene tidsavbrudd')
        check()
        current = self.capture(deadline=deadline) if current is None else current
        signature = lambda d: {i:(v['name'],v['type']) for i,v in d.items()}
        if signature(target) != signature({i:v for i,v in current.items() if i in target}):
            raise RuntimeError('QLC+ prosjekt endret')
        ws = self.connect()
        for i,v in current.items():
            if self.is_flash(i,v) and v['value'] != 0:
                check(); ws.send(f'{i}|0')
        def pulse(ids):
            pressed = []
            try:
                for i in ids:
                    check(); ws.send(f'{i}|255'); pressed.append(i)
                if pressed: time.sleep(.03)
            finally:
                for i in pressed: ws.send(f'{i}|0')
            if pressed: time.sleep(.04)
        wanted = {i:v for i,v in target.items() if not self.is_flash(i,v) and not self.excluded(i,v)}
        # Off before on; refresh between phases to account for Solo Frames.
        for attempt in range(2):
            for desired in (0,255):
                ids = [i for i,v in wanted.items() if 'button' in v['type'].lower()
                       and v['value']==desired and current[i]['value']==255-desired]
                if ids:
                    pulse(ids)
                    current = self.capture(deadline=deadline)
            sliders = [i for i,v in wanted.items() if 'slider' in v['type'].lower() and current[i]['value']!=v['value']]
            for i in sliders:
                check(); ws.send(f"{i}|{wanted[i]['value']}")
            if sliders:
                time.sleep(.04)
                current = self.capture(deadline=deadline)
            if all(current[i]['value']==v['value'] for i,v in wanted.items()): break
        return [f"{v['name']}: ønsket {v['value']}, fikk {current[i]['value']}" for i,v in wanted.items() if current[i]['value']!=v['value']]

    def osc(self, name, value):
        if name:
            SimpleUDPClient(self.host,self.osc_port).send_message(name,value)
            self.log(f"QLC+: OSC sendt: {name} = {value}")

    def begin(self, scene, deadline=None):
        def check():
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError('QLC+ scene tidsavbrudd')
        check()
        if self.saved is not None:
            self.restore()
        check()
        self.phase = "Lagrer snapshot"
        snapshot = self.capture(deadline=deadline)
        check()
        self.saved = {i:v for i,v in snapshot.items() if not self.is_flash(i,v)}
        self.log(f"QLC+: Snapshot lagret ({len(self.saved)} widgets)")
        self.phase = "Klargjør scene"
        zero = {i:dict(v,value=0) for i,v in snapshot.items()}
        try:
            errors = self.apply(zero,snapshot,deadline)
            if errors: self.log('QLC+: Advarsel: ' + '; '.join(errors))
            check()
            self.osc(scene,255)
            self.log(f'QLC+: Scene {scene} sendt')
        except Exception:
            self.disconnect()
            try: self.restore()
            except Exception as e: self.log(f'QLC+: rollback feilet: {e}')
            raise

    def restore(self):
        if self.saved is None: return
        self.phase = "Gjenoppretter"
        errors = self.apply(self.saved)
        if errors: self.log('QLC+: Delvis gjenopprettet: ' + '; '.join(errors))
        else: self.log('QLC+: Tilstand gjenopprettet')
        self.saved = None

    def run(self):
        next_poll = 0
        while True:
            try: action,args,future = self.jobs.get(timeout=max(0,min(.25,next_poll-time.monotonic())))
            except queue.Empty:
                if time.monotonic() >= next_poll:
                    try:
                        self.capture()
                        self.last_error = None
                        self.phase = "Scene aktiv" if self.saved is not None else "Overvåker"
                    except Exception as e:
                        msg = str(e)
                        if self.last_error != msg: self.log(f"QLC+: Tilkoblings-/statusfeil: {msg}")
                        self.last_error = msg
                        self.phase = "Kobler til igjen"
                        self.disconnect()
                    next_poll = time.monotonic()+.5 if self.ws else time.monotonic()+2
                continue
            if not future.set_running_or_notify_cancel():continue
            if action == 'close':
                try:
                    if self.saved is not None: self.restore()
                except Exception as e: self.log(f'QLC+: Gjenoppretting ved avslutning feilet: {e}')
                finally: self.disconnect(); future.set_result(None)
                return
            try:
                self.phase = {"begin":"Klargjør scene", "restore":"Gjenoppretter", "osc":"Sender OSC"}.get(action, action)
                result = {'begin':self.begin,'restore':self.restore,'osc':self.osc,'project':self.project,'refresh':self.capture}[action](*args)
                self.phase = "Scene aktiv" if self.saved is not None else "Overvåker"
                if action=="refresh":self.last_error=None
                future.set_result(result)
            except Exception as e:
                self.phase = "Feil"
                self.last_error = str(e)
                self.log(f"QLC+: {action} feilet: {e}")
                self.disconnect(); future.set_exception(e)
            next_poll = time.monotonic()+.5
