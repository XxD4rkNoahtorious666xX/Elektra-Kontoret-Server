"""Avgrenset skanning. Ingen hengende COM-port ved manglende kort."""
import time
import threading

_LOCK=threading.Lock()


def finn_esp_port():
    import serial.tools.list_ports
    for p in serial.tools.list_ports.comports():
        if any(s in p.description for s in ("CP210","CH340","USB Serial")):
            return p.device
    return None


def les_fra_esp(port=None,timeout=5):
    import serial
    port=port or finn_esp_port()
    if not port: raise RuntimeError("Fant ingen ESP-kortleser. Velg COM-port i Innstillinger.")
    if not _LOCK.acquire(blocking=False): raise RuntimeError("En kortskanning pågår")
    try:
        with serial.Serial(port,115200,timeout=.2) as ser:
            end=time.monotonic()+timeout
            while time.monotonic()<end:
                line=ser.readline().decode(errors="replace").strip()
                if line: return line
        raise TimeoutError("Ingen kort-ID mottatt innen tidsfristen")
    finally:
        _LOCK.release()
