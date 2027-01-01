"""ELC+ backend for EKS. All sockets and lighting calls live in a worker."""
from concurrent.futures import Future
import queue
import re
import threading
import time
from elc_client import ELCClient


class ELCManager:
    FLASH_LEASE = 10
    SONG_RENEW = 2

    def __init__(self, host, port, token, log):
        self.host, self.port, self.log = host, port, log
        self.client = ELCClient(host, port, token, timeout=2.0)
        # A separate TCP session prevents a manual Flash release from
        # releasing the Flash that belongs to a song (or vice versa).
        self.song_client = ELCClient(host, port, token, timeout=2.0)
        self.commands = queue.Queue(maxsize=64)
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._run, name="ELC Manager", daemon=True)
        self.lock = threading.Lock()
        self._view = dict(connected=False, latency_ms=None, phase="Kobler til", buttons=[], error="")
        self._runs = {}
        self._flashes = {}
        self._song = None
        self._renew_at = 0.0
        self._restore_pending = False
        self._restore_retry_at = 0.0

    def start(self):
        self.thread.start()

    def snapshot(self):
        with self.lock:
            return self._view.copy()

    def _publish(self, **fields):
        with self.lock:
            self._view = {**self._view, **fields}

    def submit(self, action, *args):
        future = Future()
        if self.closed.is_set():
            future.set_exception(RuntimeError("ELC+ Manager er stoppet"))
            return future
        try:
            if action == "close":
                self.closed.set()
                future.set_result(True)
            else:
                self.commands.put_nowait((action, args, future))
        except queue.Full:
            future.set_exception(RuntimeError("ELC+-køen er full"))
        return future

    @staticmethod
    def _request(client, action, **fields):
        response = client.request(action, **fields)
        if not isinstance(response, dict) or response.get("success") is not True:
            raise RuntimeError((response.get("error") or "Kommando avvist") if isinstance(response, dict) else "Ugyldig API-svar")
        return response

    def _refresh(self):
        start = time.monotonic()
        r = self._request(self.client, "get_buttons")
        buttons = [x for x in r.get("buttons", []) if isinstance(x,dict) and isinstance(x.get("name"),str)
                   and x.get("type") in ("trigger","flash","sequence")]
        old = self.snapshot()["connected"]
        self._publish(connected=True, latency_ms=(time.monotonic()-start)*1000,
                      phase="Venter på gjenoppretting" if self._restore_pending else "Sangstyring aktiv" if self._song else "Overvåker", buttons=buttons, error="")
        if not old: self.log("ELC+: API tilkoblet")

    def _offline(self, exc):
        self.client.close()
        self._flashes.clear()  # released by ELC when this session closes
        if self.snapshot()["connected"] or self.snapshot()["error"] != str(exc):
            self.log("ELC+: Frakoblet: "+str(exc))
        self._publish(connected=False,latency_ms=None,phase="Frakoblet",buttons=[],error=str(exc))

    def _button(self, name, client=None):
        name = str(name).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",name):
            raise ValueError("Oppgi knappens API-navn (1–64 bokstaver, tall, _ eller -)")
        # Refresh before activating to reflect changes in ELC+ permissions.
        if client is None:
            self._refresh()
            buttons=self.snapshot()["buttons"]
        else:
            buttons=self._request(client,"get_buttons").get("buttons",[])
        found=next((x for x in buttons if x.get("name","").casefold()==name.casefold()),None)
        if not found:
            raise ValueError("Ukjent eller ikke API-godkjent knapp: "+name)
        return found

    def _activate(self, client, button):
        name=button["name"]
        kind=button["type"]
        if kind=="trigger":
            self._request(client,"trigger_preset",name=name)
            return None
        if kind=="flash":
            self._request(client,"flash_on",name=name,hold_seconds=self.FLASH_LEASE)
            return None
        if kind=="sequence":
            r=self._request(client,"start_sequence",name=name)
            if not isinstance(r.get("run_id"),str) or not r["run_id"]:
                raise RuntimeError("ELC+ returnerte ingen avspillings-ID")
            return r["run_id"]
        raise ValueError("Ukjent knappetype")

    def _input(self, name, value):
        name=str(name).strip()
        if type(value) not in (int,float,bool) or not 0<=value<=255:
            raise ValueError("Verdien må være mellom 0 og 255")
        key=name.casefold()
        if value==0:
            released=False
            # Use remembered handles even if the button has since been edited
            # or had its API permission revoked. Never stop a foreign run.
            if key in self._runs:
                run_id=self._runs[key]
                self._request(self.client,"stop_sequence",run_id=run_id)
                self._runs.pop(key,None);released=True
            if key in self._flashes:
                actual=self._flashes[key]
                self._request(self.client,"flash_off",name=actual)
                self._flashes.pop(key,None);released=True
            return released  # No API action if ECS owns no active handle.
        button=self._button(name)
        kind=button["type"]
        # An ESP re-sending a high value must not restart a running sequence.
        if kind=="sequence" and key in self._runs:
            state=self._request(self.client,"get_status")
            if any(x.get("run_id")==self._runs[key] for x in state.get("sequences",[])):
                return True
            self._runs.pop(key,None)
        run_id=self._activate(self.client,button)
        if kind=="sequence": self._runs[key]=run_id
        elif kind=="flash": self._flashes[key]=button["name"]
        self.log(f"ELC+: Aktivert {button['name']} ({kind})")
        return True

    def _begin(self, name, deadline):
        if time.monotonic()>=deadline:
            raise TimeoutError("Tidsfrist for lysstart utløpt")
        if self._song is not None:
            self._restore()
        self.song_client.close()
        try:
            button=self._button(name,self.song_client)
            if button["type"] not in ("sequence","flash"):
                raise ValueError("Til lydklipp må du velge sekvens eller Flash (Trigger kan ikke gjenopprettes)")
            if time.monotonic()>=deadline or self.closed.is_set():
                raise TimeoutError("Tidsfrist for lysstart utløpt")
            run=self._activate(self.song_client,button)
            self._song=(button["type"],button["name"],run)
            # ELC sequences belong to their run_id, not the socket; close
            # the idle song connection now rather than hitting the server's
            # 120 s idle timeout. Flash still requires its original session.
            if button["type"]=="sequence": self.song_client.close()
            self._renew_at=time.monotonic()+self.SONG_RENEW
            self._publish(phase="Sangstyring aktiv")
            self.log("ELC+: Lys til lydklipp aktivert: "+button["name"])
            return True
        except Exception:
            self.song_client.close()
            raise

    def _restore(self):
        song=self._song
        if song is None:
            self._restore_pending=False
            self.song_client.close()
            return True
        kind,name,run=song
        try:
            if kind=="sequence":
                self._request(self.song_client,"stop_sequence",run_id=run)
            else:
                # On disconnect the original session is already released.
                if self.song_client.sock is not None:
                    self._request(self.song_client,"flash_off",name=name)
            self._song=None
            self._restore_pending=False
            self.log("ELC+: Lys til lydklipp frigitt: "+name)
            self._publish(phase="Overvåker")
            return True
        except Exception:
            # A sequence stop can be retried by run_id on a new connection.
            # Flash is leased and released by closing its TCP session.
            if kind=="flash":
                self._song=None
                self._restore_pending=False
            else:
                self._restore_pending=True
                self._restore_retry_at=time.monotonic()+3
                self._publish(phase="Venter på gjenoppretting")
            raise
        finally:
            self.song_client.close()

    def _renew(self):
        if self._song and self._song[0]=="flash" and time.monotonic()>=self._renew_at:
            self._renew_at=time.monotonic()+self.SONG_RENEW
            try:
                self._request(self.song_client,"flash_on",name=self._song[1],hold_seconds=self.FLASH_LEASE)
            except Exception as exc:
                self.song_client.close()
                self._song=None
                self._publish(phase="Flash frigitt")
                self.log("ELC+: Flash til lydklipp ble frigitt: "+str(exc))

    def _run(self):
        next_poll=0
        try:
            while not self.closed.is_set():
                self._renew()
                if self._restore_pending and time.monotonic()>=self._restore_retry_at:
                    try: self._restore()
                    except Exception as exc: self.log("ELC+: Venter på å frigi sekvens: "+str(exc))
                try:
                    action,args,f=self.commands.get(timeout=.1)
                except queue.Empty:
                    action=None
                if action is not None and f.set_running_or_notify_cancel():
                    try:
                        if action=="input": result=self._input(*args)
                        elif action=="begin": result=self._begin(*args)
                        elif action=="restore": result=self._restore()
                        elif action=="refresh": self._refresh(); result=self.snapshot()["buttons"]
                        else: raise ValueError("Ukjent ELC+-kommando")
                        f.set_result(result)
                    except Exception as exc:
                        if action in ("input","refresh") and isinstance(exc,(OSError,ConnectionError)):
                            self._offline(exc)
                        f.set_exception(exc)
                        self.log("ELC+: "+str(exc))
                if time.monotonic()>=next_poll:
                    try: self._refresh()
                    except Exception as exc: self._offline(exc)
                    next_poll=time.monotonic()+2
        finally:
            # A queued restore may not have executed before program shutdown.
            try: self._restore()
            except Exception as exc: self.log("ELC+: Kunne ikke stoppe lydklippsekvens: "+str(exc))
            self.song_client.close()
            # Only stop runs whose IDs were returned to EKS. Do not issue
            # a global stop (it could interrupt a different controller).
            for run in list(self._runs.values()):
                try:self._request(self.client,"stop_sequence",run_id=run)
                except Exception as exc:
                    self.log("ELC+: Stopp av sekvens mislyktes: "+str(exc))
                    break
            self.client.close()
            while True:
                try:_,_,f=self.commands.get_nowait()
                except queue.Empty: break
                f.cancel()
            self._publish(connected=False,latency_ms=None,phase="Stoppet",buttons=[])
