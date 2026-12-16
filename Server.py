import time
import math
import pyautogui
import pygame
from pycaw.pycaw import AudioUtilities
from socket import *
import threading
import socket
import queue
import json
import pythoncom
from datetime import datetime
import os
import ctypes
import glob
from pathlib import Path
import subprocess
import shutil

import les_fra_esp as esp
import database as db
import sys
import importlib.util
from ELC_Manager import ELCManager

#henter config
if getattr(sys, "frozen", False):
    CONFIG_DIR = os.path.dirname(sys.executable)
else:
    CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
config_path = os.path.join(CONFIG_DIR, "config.py")
spec = importlib.util.spec_from_file_location("config", config_path)
con = importlib.util.module_from_spec(spec)
spec.loader.exec_module(con)

# Grunnmappe for serveren
BASE_DIR = Path(os.environ["LOCALAPPDATA"]) / "Elektra" / "Kontoret System" / "Server"
# Path til mappen som inneholder lydklippene
path_til_lydklipp = str(BASE_DIR / "sanger_kontoret") + os.sep
# Path til database
database_path = str(BASE_DIR / "min_database.db")

# Opprett mappe til lydklipp dersom den ikke finnes
os.makedirs(path_til_lydklipp, exist_ok=True)

# Filsti til konfigurasjonsfilen
config_path = Path(con.__file__).resolve()
# Åpne konfigurasjonsfilen
def open_config():
    subprocess.Popen(["notepad.exe", str(config_path)])
# Åpne konfigurasjonsmappen
def open_folder():
    os.startfile(str(config_path.parent))

# Filnavn til appikon
Icon = "ELC_server.ico"

#lag database
db.Make_a_table(database_path)

pygame.init()
pygame.mixer.init()

#serverporten
serverPort = con.serverPort

#komunikasjon med QLC+
QLC_IP = getattr(con, "QLC_IP", "127.0.0.1")
QLC_port = int(getattr(con, "QLC_OSC_input_port", 7700))
QLC_web_port = int(getattr(con, "QLC_web_port", 9999))

# Valg av lysmotor (kan overstyres i oppstartsvinduet).
LIGHT_SYSTEM = str(getattr(con, "LIGHT_SYSTEM", "QLC+")).strip().upper()
if LIGHT_SYSTEM in ("QLC", "ELC"): LIGHT_SYSTEM += "+"
if LIGHT_SYSTEM not in ("QLC+", "ELC+"): LIGHT_SYSTEM = "QLC+"
ELC_IP = str(getattr(con, "ELC_IP", "127.0.0.1"))
ELC_PORT = int(getattr(con, "ELC_PORT", 8765))
ELC_API_KEY = str(getattr(con, "ELC_API_KEY", ""))
# Frivillig mapping: gamle QLC+-scenenavn / kanalnavn -> ELC+-API-navn.
ELC_NAME_MAP = {str(k): str(v) for k,v in getattr(con, "ELC_NAME_MAP", {}).items()}

def elc_name(name):
    name = str(name or "").strip()
    return ELC_NAME_MAP.get(name, name)

#broadcast port
broadcastPort = con.broadcast_port















#liste med sanger som brukes i server UI, blir fylt inn automatisk
sanger_liste = []

ESP_liste = ["Tak"]

stopp_musikk = False
Musikk_Spilles = False
gjeldende_sang = None
sang_ferdig_qlc_input = "custom"

godta_kort = True
godta_knapp = True
godta_MP3 = False
custom_qlc_input = True

sang_queue = queue.Queue()

logg_lock = threading.Lock()

# Hent mappen der dette skriptet ligger
RESOURCE_DIR = getattr(sys, "_MEIPASS", CONFIG_DIR)


import customtkinter as ctk
from tkinter import messagebox, simpledialog, ttk, Canvas, filedialog


def main(window):

    global stopp_musikk
    global Musikk_Spilles
    global gjeldende_sang
    global sang_ferdig_qlc_input

    global godta_kort
    global godta_knapp
    global godta_MP3
    global custom_qlc_input

    global serverSocket

    global sang_queue
    global socket_queue

    serverSocket = socket.socket(AF_INET,SOCK_STREAM)
    serverSocket.bind(('',serverPort))
    serverSocket.listen(1)

    # Lag full sti til funksjoner-filen
    Funksjoner_beskrivelse = os.path.join(RESOURCE_DIR, "Funksjoner_manual.txt")

    def open_qlc():
        if Musikk_Spilles:
            messagebox.showwarning("QLC+", "Vent til sangen er ferdig.", parent=window)
            return
        exe = shutil.which("qlcplus.exe")
        if not exe:
            for folder in [
                r"C:\QLC+",
                r"C:\Program Files\QLC+",
                r"C:\Program Files (x86)\QLC+"
            ]:
                candidate = os.path.join(folder, "qlcplus.exe")
                if os.path.isfile(candidate):
                    exe = candidate
                    break
        if exe:
            try:
                prosjektfil = filedialog.askopenfilename(
                    parent=window,
                    title="Velg QLC+ prosjekt",
                    filetypes=[("QLC+ prosjekt", "*.qxw")]
                )
                if not prosjektfil:
                    return
                subprocess.Popen([exe, "-k", "-w", "-o", prosjektfil])
                manager.submit("project", prosjektfil)
                logg(f"QLC+ startet i Kiosk Mode og Web Mode: {prosjektfil}")

            except Exception as e:
                logg(f"Kunne ikke starte QLC+: {e}")
                messagebox.showerror("QLC+", str(e))
        else:
            logg("Fant ikke QLC+")
            messagebox.showerror("QLC+", "Fant ikke QLC+.")

    def open_qlc_documentation():
        path = os.path.join(RESOURCE_DIR, "QLC_Dokumentasjon.pdf")
        os.startfile(path)

    def reset_config():
        if not messagebox.askyesno(
            "Gjenopprett konfigurasjon",
            "Vil du gjenopprette standardinnstillingene?\n\n"
            "Serveren må startes på nytt etterpå.",
            parent=window
        ):
            return

        default_path = Path(RESOURCE_DIR) / "config_default.py"
        config_file = Path(CONFIG_DIR) / "config.py"
        backup_path = Path(CONFIG_DIR) / "config_backup.py"

        if not default_path.is_file():
            raise FileNotFoundError("Fant ikke standardkonfigurasjonen.")

        if config_file.exists():
            shutil.copy2(config_file, backup_path)

        shutil.copy2(default_path, config_file)

        logg("Standardkonfigurasjon gjenopprettet.")

        messagebox.showinfo(
            "Konfigurasjon gjenopprettet",
            "Standardinnstillingene er gjenopprettet.\n"
            "Start serveren på nytt.",
            parent=window
        )

    def oppdater_sanger():
        global sanger_liste
        sanger_liste = []
        mp3_filer = glob.glob(os.path.join(path_til_lydklipp, "*.mp3"))
        for fil in mp3_filer:
            filnavn = os.path.splitext(os.path.basename(fil))[0]
            sanger_liste.append(filnavn)

    oppdater_sanger()
    def get_spotify_volume():
        sessions = AudioUtilities.GetAllSessions()
        for session in sessions:
            process = session.Process
            if process and "spotify" in process.name().lower():
                volume_interface = session.SimpleAudioVolume
                volume = volume_interface.GetMasterVolume()  # Henter volumet
                return volume
        logg(f"Spotify Volum ble ikke funnet.", ULG)
        return None

    def set_all_spotify_volumes(level):  # nivå fra 0.0 til 1.0
        sessions = AudioUtilities.GetAllSessions()
        funnet = False
        for session in sessions:
            process = session.Process
            display_name = session.DisplayName

            if process and "spotify" in process.name().lower():
                session.SimpleAudioVolume.SetMasterVolume(level, None)
        
                logg(f"Volum satt til {int(level * 100)}% for: {display_name or process.name()}", ULG)
                funnet = True

        if not funnet:
            logg(f"Fant ingen Spotify-sesjoner.", ULG)

    def spotify_is_running():
        sessions = AudioUtilities.GetAllSessions()
        for session in sessions:
            process = session.Process
            if process and process.name().lower().startswith("spotify"):
                if session.State == 1:  # 1 = Audio is playing
                    return True
        return False

    spotify_paused = threading.Event()
    spotify_muted = threading.Event()

    def pause_spotify():
        """Pauser Spotify ved å sende Play/Pause tastetrykk"""
        if spotify_is_running() == True:
            pyautogui.press('playpause')
            time.sleep(1)
            if not spotify_is_running():
                spotify_paused.set()

    def start_spotify():
        """Gjenopptar Spotify ved å sende Play/Pause tastetrykk"""
        if (spotify_is_running() == False):
            pyautogui.press('playpause')

    def SongToPath(name):
        global path_til_lydklipp
        path = path_til_lydklipp
        return path + name + ".mp3"
    
    active_broadcasts = set()
    song_duration = 0.0

    def broadcast_message(message, value):
        # Status følger siste vellykkede lokale UDP-utsending.
        payload = [message, value]
        if message:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.sendto(json.dumps(payload).encode(), ('<broadcast>', broadcastPort))
            events.put(("broadcast", (message, value)))
        if message == "Takeover":
            events.put(("takeover", value))
        logg(f"Sendte broadcast melding: {payload}", ULG)

    def finnes_sang(sangnavn):
        #Sjekker om sangfilen finnes i mappen
        full_path = SongToPath(sangnavn)
        if os.path.isfile(full_path):
            return True
        else:
            logg(f"Sangfilen '{sangnavn}.mp3' finnes ikke i path: {full_path}", ULG)
            return False
        
    if LIGHT_SYSTEM == "QLC+":
        from QLC_Manager import QLCManager
        manager = QLCManager(QLC_IP, QLC_port, QLC_web_port, lambda msg: logg(msg))
    else:
        manager = ELCManager(ELC_IP, ELC_PORT, ELC_API_KEY, lambda msg: logg(msg))

    def send_light_input(navn, value):
        if closing.is_set(): return False
        action = "osc" if LIGHT_SYSTEM == "QLC+" else "input"
        future = manager.submit(action, elc_name(navn) if LIGHT_SYSTEM == "ELC+" else navn, value)
        def report(f):
            if not f.cancelled() and f.exception():
                logg(f"{LIGHT_SYSTEM}: Lyskommando feilet: {f.exception()}")
        future.add_done_callback(report)
        return not (future.done() and (future.cancelled() or future.exception() is not None))

    # Behold eldre funksjonsnavn/klientprotokoll; send kun til valgt motor.
    send_osc_til_qlc = send_light_input

    def play_clip(data):
        nonlocal song_duration
        global stopp_musikk
        global Musikk_Spilles
        global gjeldende_sang
        global custom_qlc_input
        global sang_ferdig_qlc_input

        pythoncom.CoInitialize()
        volume = None
        was_spotify_running = False
        takeover = False
        saved_light = False
        scene = str(data[4] or "").strip()
        try:
            if closing.is_set():
                return
            gjeldende_sang = data[0]
            Musikk_Spilles = True
            if scene and (LIGHT_SYSTEM == "ELC+" or manager.ws is not None):
                try:
                    # Sett flagget før submit: ved tidsavbrudd kan kommandoen
                    # allerede være under utførelse. Restore køes etterpå.
                    saved_light = True
                    timeout = 4.5 if LIGHT_SYSTEM == "ELC+" else 3.0
                    deadline = time.monotonic() + timeout
                    manager.submit('begin', elc_name(scene) if LIGHT_SYSTEM == 'ELC+' else scene, deadline).result(timeout=timeout)
                except Exception as e:
                    logg(f"{LIGHT_SYSTEM}: Lys kunne ikke klargjøres ({e or 'tidsavbrudd'}). Spiller sang videre.", ULG)
            elif scene:
                logg(f"{LIGHT_SYSTEM}: Frakoblet. Spiller sang uten lysstyring.", ULG)
            if stopp_musikk or closing.is_set():
                return
            broadcast_message("Takeover", 1)
            takeover = True
            broadcast_message(data[5], 1)
            if data[3]:
                volume = get_spotify_volume()
                was_spotify_running = spotify_is_running()
                if volume is not None:
                    set_all_spotify_volumes(0.0)
                    spotify_muted.set()
            gjeldende_sang = data[0]
            song_duration = pygame.mixer.Sound(SongToPath(data[0])).get_length()
            pygame.mixer.music.load(SongToPath(data[0]))
            pygame.mixer.music.set_volume(data[2])
            pygame.mixer.music.play()
            Musikk_Spilles = True
            while pygame.mixer.music.get_busy():
                if stopp_musikk or closing.is_set():
                    break
                if data[3] and spotify_is_running():
                    spotify_paused.clear()
                    pause_spotify()
                time.sleep(0.1)
        finally:
            pygame.mixer.music.stop()
            try:
                if data[3]:
                    if volume is not None:
                        set_all_spotify_volumes(volume)
                    if was_spotify_running and spotify_paused.is_set():
                        start_spotify()
            finally:
                spotify_paused.clear()
                spotify_muted.clear()
                pythoncom.CoUninitialize()
                try:
                    if takeover:
                        broadcast_message("Takeover", 0)
                        broadcast_message(data[5], 0)
                finally:
                    try:
                        if saved_light:
                            future = manager.submit('restore')
                            # QLC+ beholdes som før. ELC+ venter kort på
                            # bekreftet frigivelse før neste sang kan starte.
                            if LIGHT_SYSTEM == "ELC+":
                                future.result(timeout=5)
                    except Exception as e:
                        logg(f"{LIGHT_SYSTEM}: Gjenoppretting mislyktes: {e}", ULG)
                    finally:
                        Musikk_Spilles = False
                        gjeldende_sang = None
                        song_duration = 0.0
                        stopp_musikk = False

    def queue_song(sentence):
        global stopp_musikk
        global Musikk_Spilles
        global gjeldende_sang

        if sentence[0] is not None and not finnes_sang(sentence[0]):
            return 2
        
        if Musikk_Spilles == False:
            if sentence[1] == True:
                sang_queue.put(sentence)
                return 1
                    
        elif Musikk_Spilles == True and (sentence[0] == gjeldende_sang or sentence[0] == None):
            if sentence[1] == False:
                logg(f"Sang Stoppes", ULG)
                stopp_musikk = True
                return 3
            
        if sentence[0] != gjeldende_sang and sentence[1] == False:
            return 4
        
        if sentence[0] == None:
            return 2

        logg(f"Sang: {sentence[0]} kunne ikke spilles", ULG)
        return 2

    def spill_sang_fra_kort(parametre):
        if(db.Sjekk_KortID_database(parametre[0], parametre[1])[0] == True):
            sang_para = db.hent_sang_fra_kortid(parametre[0], parametre[1])
            print(sang_para)
            return [True, queue_song([
                    sang_para[0],
                    sang_para[1],
                    sang_para[2],
                    sang_para[3],
                    sang_para[4],
                    sang_para[5]
                ])]
    
        return [False, None]

    def motta_mp3(connectionSocket, filnavn, lengde):
        global path_til_lydklipp
        filnavn = os.path.basename(filnavn)
        full_sti = os.path.join(path_til_lydklipp, f"M_{filnavn}")
        
        with open(full_sti, "wb") as f:
            mottatt = 0
            while mottatt < lengde:
                chunk = connectionSocket.recv(min(4096, lengde - mottatt))
                if not chunk:
                    break
                f.write(chunk)
                mottatt += len(chunk)
        oppdater_sanger()
        events.put(("songs", list(sanger_liste)))
        logg(f"Mottok MP3-fil: {filnavn}, lagrer som: {full_sti}", ULG)
        
        return f"MP3-fil mottatt og lagret"

    def send_tabell(connectionSocket, database):
        rader = db.Hent_tabell(database)
        melding = ["OK", rader]
        connectionSocket.sendall(json.dumps(melding).encode())
        return f"Database: {database} sendt"

    #--------------------------------------------------------------------------------------------------------------------

    def kjør_funksjon(funksjon_navn, parametre, connectionSocket):
        if funksjon_navn in ("save_card", "delete_card", "spill_sang_fra_kort", "get_database"):
            parametre = list(parametre)
            parametre[0] = database_path

        #funksjon 1
        if(funksjon_navn == "spill_sang"):
            if godta_knapp:
                return queue_song(parametre)
        
            elif(not godta_knapp):
                if parametre[1] == True:
                    return 2
                elif parametre[1] == False:
                    return 4
                
        #funksjon 2
        elif(funksjon_navn == "save_card"):
            return db.save_card(database_path, parametre[1], parametre[2], parametre[3], parametre[4], parametre[5], parametre[6], parametre[7], parametre[8])

        #funksjon 3
        elif(funksjon_navn == "delete_card"):
            return db.delete_card(database_path, parametre[1], parametre[2])

        #funksjon 4
        elif(funksjon_navn == "spill_sang_fra_kort" and godta_kort):
            return spill_sang_fra_kort([database_path, parametre[1]])
        
        #funksjon 5
        elif(funksjon_navn == "get_database"):
            return send_tabell(connectionSocket, database_path)

        #funksjon 6
        elif(funksjon_navn == "save_mp3"):
            if not godta_MP3:
                return "MP3-mottak er deaktivert"
            return motta_mp3(connectionSocket, parametre[0], parametre[1])
        
        #funksjon 7
        elif(funksjon_navn == "get_lydklipp"):
            oppdater_sanger()
            return sanger_liste
        
        #funksjon 8
        elif funksjon_navn in ("qlc_input", "light_input"):
            return send_light_input(parametre[0], parametre[1])
        elif funksjon_navn == "elc_input":
            if LIGHT_SYSTEM != "ELC+": return False
            return send_light_input(parametre[0], parametre[1])
            
    def Server():
        while True:
            logg(f"Ready to receive", ULG)

            try:
                connectionSocket, addr = serverSocket.accept()

            except OSError as e:
                if closing.is_set() or getattr(e, "winerror", None) == 10038:
                    break
                raise

            with connectionSocket:
                try:
                    connectionSocket.settimeout(15)
                    sentence = json.loads(connectionSocket.recv(1024).decode().strip())
                    logg(f"Fikk melding: {sentence}", ULG)
                    response = kjør_funksjon(sentence[0], sentence[1], connectionSocket)
                    connectionSocket.sendall(json.dumps(response).encode())
                except Exception as e:
                    logg(f"Serverfeil: {e}", ULG)

    def musikkspiller():
        while True:
            melding = sang_queue.get()  # Venter til noe legges i køa
            logg(f"Spiller sang med parametre: {melding}", ULG)
            
            if closing.is_set():
                break
            if melding[1] == True:
                logg(f"Spiller Lydklipp: {SongToPath(melding[0])}", ULG)

                try:
                    play_clip(melding)
                except Exception as e:
                    logg(f"Feil ved avspilling: {e}", ULG)

    def hent_ip_adresse():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # Kobler til en "dummy" ekstern IP for å finne lokal IP
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
        except Exception:
            ip = "Ukjent"
        finally:
            s.close()
        return ip

    def network_monitor():
        while not closing.is_set():
            ip = hent_ip_adresse()
            online = False
            for host in ("1.1.1.1", "8.8.8.8"):
                try:
                    with socket.create_connection((host, 443), timeout=2):
                        online = True
                    break
                except OSError:
                    pass
            events.put(("network", (ip, online)))
            if closing.wait(5):
                break

    events = queue.Queue()
    ULG = None
    def logg(melding, _=None):
        thread_navn = threading.current_thread().name
        events.put(("log", f"{datetime.now():%H:%M:%S}; [{thread_navn}] {melding}"))

    def safe(fn):
        try:
            return fn()
        except Exception as e:
            logg(str(e))
            messagebox.showerror("Feil", str(e), parent=window)

    def button(parent, label, fn):
        b = ctk.CTkButton(parent, text=label, command=lambda: safe(fn), height=36)
        b.pack(fill="x", padx=12, pady=5)
        return b

    def entry(parent, value=""):
        e = ctk.CTkEntry(parent)
        e.insert(0, str(value))
        return e

    def combo(parent, items, default=""):
        c = ctk.CTkComboBox(parent, values=[str(i) for i in items])
        c.set(default)
        return c

    def field(parent, label, widget):
        row = parent.grid_size()[1]
        ctk.CTkLabel(parent, text=label).grid(row=row, column=0, sticky="w", padx=12, pady=8)
        widget.grid(row=row, column=1, sticky="ew", padx=12, pady=8)
        parent.grid_columnconfigure(1, weight=1)
        return widget

    def form(parent):
        f = ctk.CTkFrame(parent)
        f.pack(fill="x", padx=16, pady=12)
        return f

    def scan(callback):
        if scan_busy[0]:
            raise RuntimeError("En kortskanning pågår allerede.")
        scan_busy[0] = True
        token = {"active": True}
        def worker():
            try:
                value = esp.les_fra_esp(esp.finn_esp_port())
                events.put(("scan", (token, callback, value, None)))
            except Exception as e:
                events.put(("scan", (token, callback, None, str(e))))
        def timeout():
            if token["active"]:
                token["active"] = False
                messagebox.showwarning("Tidsavbrudd", "Ingen kort ble skannet innen tiden.", parent=window)
        threading.Thread(target=worker, daemon=True).start()
        window.after(5000, timeout)

    scan_busy = [False]
    central = ctk.CTkFrame(window, fg_color="transparent")
    body = ctk.CTkFrame(central, fg_color="transparent")
    body.pack(fill="both", expand=True)
    nav = ctk.CTkFrame(body, width=190, fg_color="#20334B")
    nav.pack(side="left", fill="y", padx=(0, 12))
    ctk.CTkLabel(nav, text="ELEKTRA", font=("Segoe UI", 24, "bold")).pack(pady=22)
    stack = ctk.CTkFrame(body, fg_color="transparent")
    stack.pack(side="left", fill="both", expand=True)
    def page(title):
        w = ctk.CTkScrollableFrame(stack, fg_color="#182536")
        ctk.CTkLabel(w, text=title, font=("Segoe UI", 26, "bold")).pack(anchor="w", padx=16, pady=16)
        return w
    def show(w):
        for child in stack.winfo_children(): child.pack_forget()
        w.pack(fill="both", expand=True)
    home = page("Kontoret Server")
    status_panel = ctk.CTkFrame(home, fg_color="transparent")
    status_panel.pack(fill="x", padx=16, pady=(0, 4))
    def status_card(column, title, initial, color):
        status_panel.grid_columnconfigure(column, weight=1, uniform="status")
        frame = ctk.CTkFrame(status_panel, fg_color="#20334B", corner_radius=12)
        frame.grid(row=0, column=column, sticky="nsew", padx=4)
        ctk.CTkLabel(frame, text=title, font=("Segoe UI", 14, "bold")).pack(pady=(10, 2))
        label = ctk.CTkLabel(frame, text=initial, text_color=color, wraplength=180)
        label.pack(padx=6, pady=(0, 10))
        return label
    server_status = status_card(0, "Server", "● Aktiv", "#80d6a0")
    network_status = status_card(1, "Internett", "● Sjekker …", "#aabbd0")
    light_status = status_card(2, "Lysstyring", LIGHT_SYSTEM + " · Kobler til …", "#aabbd0")
    player = ctk.CTkFrame(home, fg_color="#20334B", corner_radius=16)
    player.pack(fill="x", padx=16, pady=16)
    ctk.CTkLabel(player, text="LYDAVSPILLING", text_color="#9aafc7", font=("Segoe UI", 13, "bold")).pack(pady=(18, 4))
    status = ctk.CTkLabel(player, text="Ingen lydklipp spilles", font=("Segoe UI", 21, "bold"), wraplength=500)
    status.pack(pady=8)
    equalizer = Canvas(player, width=320, height=112, bg="#20334B", highlightthickness=0)
    equalizer.pack(pady=12)
    bars = [equalizer.create_rectangle(12+i*25, 52, 26+i*25, 60, fill="#425773", outline="") for i in range(12)]
    progress = ctk.CTkProgressBar(player, progress_color="#55b5ff")
    progress.pack(fill="x", padx=24, pady=(4, 4))
    progress.set(0)
    timing = ctk.CTkLabel(player, text="00:00  /  00:00     |     00:00 igjen")
    timing.pack(pady=(0, 8))
    spotify_row = ctk.CTkFrame(player, fg_color="#182536", corner_radius=12)
    spotify_row.pack(fill="x", padx=18, pady=(8,4))
    spotify_icon = Canvas(spotify_row, width=44, height=44, bg="#182536", highlightthickness=0)
    spotify_icon.pack(side="left", padx=12, pady=8)
    circle = spotify_icon.create_oval(5,5,39,39,fill="#425773",outline="")
    pause_left = spotify_icon.create_rectangle(15,13,20,31,fill="#182536",outline="",state="hidden")
    pause_right = spotify_icon.create_rectangle(24,13,29,31,fill="#182536",outline="",state="hidden")
    note = spotify_icon.create_text(22,22,text="♫",fill="#d0dbea",font=("Segoe UI",20,"bold"))
    spotify_status = ctk.CTkLabel(spotify_row,text="Spotify – ingen aktiv pause",font=("Segoe UI",15,"bold"))
    spotify_status.pack(side="left", padx=4, pady=12)

    mixer_row = ctk.CTkFrame(player, fg_color="#182536", corner_radius=12)
    mixer_row.pack(fill="x", padx=18, pady=(4,18))
    mixer_icon = Canvas(mixer_row, width=44, height=44, bg="#182536", highlightthickness=0)
    mixer_icon.pack(side="left", padx=12, pady=8)
    mixer_circle = mixer_icon.create_oval(5,5,39,39,fill="#80d6a0",outline="")
    mixer_controls = []
    for x, y in ((15,17), (22,26), (29,19)):
        mixer_controls.append(mixer_icon.create_line(x,12,x,32,fill="#182536",width=2))
        mixer_controls.append(mixer_icon.create_rectangle(x-3,y-2,x+3,y+2,fill="#182536",outline=""))
    mixer_speaker = mixer_icon.create_polygon(12,19,17,19,23,13,23,31,17,25,12,25,fill="#182536",state="hidden")
    mixer_cross = [mixer_icon.create_line(26,18,33,26,fill="#182536",width=2,state="hidden"),
                   mixer_icon.create_line(33,18,26,26,fill="#182536",width=2,state="hidden")]
    mixer_status = ctk.CTkLabel(mixer_row, text="Miksebord – lyd aktiv", text_color="#80d6a0", font=("Segoe UI",15,"bold"))
    mixer_status.pack(side="left", padx=4, pady=12)

    broadcast_panel = ctk.CTkFrame(home, fg_color="#20334B", corner_radius=12)
    broadcast_panel.pack(fill="x", padx=16, pady=(0, 16))
    broadcast_title = ctk.CTkLabel(broadcast_panel, text="Aktive broadcasts (0)", font=("Segoe UI", 16, "bold"))
    broadcast_title.pack(anchor="w", padx=16, pady=8)
    broadcast_list = ctk.CTkLabel(broadcast_panel, text="Ingen aktive broadcasts", justify="left", anchor="w", text_color="#aabbd0")
    broadcast_list.pack(fill="x", padx=16, pady=(0, 12))

    def format_time(seconds):
        seconds = max(0, int(seconds))
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def animate_player():
        if closing.is_set():
            return
        playing = Musikk_Spilles
        duration = song_duration
        elapsed = min(duration, max(0, pygame.mixer.music.get_pos() / 1000)) if playing else 0
        progress.set(elapsed / duration if playing and duration > 0 else 0)
        timing.configure(text=f"{format_time(elapsed)}  /  {format_time(duration if playing else 0)}     |     {format_time(math.ceil(max(0, duration - elapsed)) if playing else 0)} igjen")
        t = time.monotonic()
        for i, bar in enumerate(bars):
            h = 8 + 78 * (0.5 + 0.5 * math.sin(t*7 + i*0.85)) * (0.65 + 0.35*math.sin(t*3.1-i*0.6)**2) if playing else 8
            equalizer.coords(bar,12+i*25,56-h/2,26+i*25,56+h/2)
            equalizer.itemconfigure(bar,fill="#55b5ff" if playing else "#425773")
        paused = spotify_paused.is_set()
        muted = spotify_muted.is_set()
        spotify_icon.itemconfigure(circle,fill="#f5c451" if paused else "#425773")
        for item in (pause_left,pause_right):
            spotify_icon.itemconfigure(item,state="normal" if paused else "hidden")
        spotify_icon.itemconfigure(note,state="hidden" if paused else "normal")
        spotify_status.configure(text="Spotify – pauset" if paused else "Spotify – dempet" if muted else "Spotify – ingen aktiv pause",text_color="#f5c451" if paused or muted else "#aabbd0")
        window.after(50, animate_player)

    def scene_input(parent):
        return combo(parent, [""], "") if LIGHT_SYSTEM == "ELC+" else entry(parent)
    scene_label = "Lysknapp (API-navn)" if LIGHT_SYSTEM == "ELC+" else "Scene"
    audio = page("Lydkontroller"); af = form(audio)
    song = field(af,"Sang",combo(af,sanger_liste)); vol = field(af,"Volum",combo(af,[i/10 for i in range(1,11)],"1.0"))
    spotify = field(af,"Spotify",combo(af,["Stopp","Ikke Stopp"],"Stopp")); scene = field(af,scene_label,scene_input(af)); broadcast = field(af,"Broadcast",entry(af))
    button(audio,"Start sang",lambda: queue_song([song.get().strip(),True,float(vol.get()),spotify.get()=="Stopp",scene.get(),broadcast.get()]))
    button(audio,"Stopp sang",lambda: queue_song([None,False,1.0]))
    button(audio,"Scan og spill sang",lambda: scan(lambda value: logg(str(spill_sang_fra_kort([database_path,value])))))
    cards = page("Behandle database"); cf = form(cards)
    cid=field(cf,"ID",entry(cf)); name=field(cf,"Navn",entry(cf)); csong=field(cf,"Sang",combo(cf,sanger_liste)); action=field(cf,"Funksjon",combo(cf,["Start","Stopp"],"Start")); cv=field(cf,"Volum",combo(cf,[i/10 for i in range(1,11)],"1.0")); sp=field(cf,"Spotify",combo(cf,["Stopp","Ikke Stopp"],"Stopp")); sc=field(cf,scene_label,scene_input(cf)); bc=field(cf,"Broadcast",entry(cf))
    def save():
        if not all(x.get().strip() for x in (cid,name,csong,sc,bc)):
            raise ValueError("Fyll ut alle kortfeltene.")
        logg(str(db.save_card(database_path,cid.get().strip(),name.get().strip(),csong.get().strip(),int(action.get()=="Start"),float(cv.get()),int(sp.get()=="Stopp"),sc.get().strip(),bc.get().strip())))
    def show_db():
        rows=db.Hent_tabell(database_path); dialog=ctk.CTkToplevel(window); dialog.title("Databasetabell"); dialog.geometry("950x450")
        headers=["ID","KortID","KortNavn","Sang","Start","Volum","Stopp_spotify","Scene","Broadcast"]
        table=ttk.Treeview(dialog,columns=headers,show="headings")
        for h in headers: table.heading(h,text=h); table.column(h,width=110)
        for row in rows: table.insert("","end",values=row)
        scroll=ttk.Scrollbar(dialog,orient="horizontal",command=table.xview); table.configure(xscrollcommand=scroll.set); scroll.pack(side="bottom",fill="x")
        vertical=ttk.Scrollbar(dialog,orient="vertical",command=table.yview); table.configure(yscrollcommand=vertical.set); vertical.pack(side="right",fill="y"); table.pack(fill="both",expand=True)
    def set_id(value):
        cid.delete(0,"end"); cid.insert(0,str(value))
    button(cards,"Scan kort",lambda: scan(set_id)); button(cards,"Legg til kort",save)
    button(cards,"Slett kort",lambda: logg(str(db.delete_card(database_path,cid.get().strip(),name.get().strip())))); button(cards,"Se database",show_db)
    qlc = page("Lysstyring – " + LIGHT_SYSTEM)
    qlc_cards = ctk.CTkFrame(qlc, fg_color="transparent")
    qlc_cards.pack(fill="x", padx=16, pady=8)
    def qlc_card(index, heading, initial, detail):
        qlc_cards.grid_columnconfigure(index, weight=1, uniform="qlc")
        frame = ctk.CTkFrame(qlc_cards, fg_color="#20334B", corner_radius=12)
        frame.grid(row=0, column=index, sticky="nsew", padx=4)
        ctk.CTkLabel(frame, text=heading, font=("Segoe UI", 14, "bold")).pack(pady=(12,4))
        value = ctk.CTkLabel(frame, text=initial, font=("Segoe UI", 19, "bold"), wraplength=180)
        value.pack(padx=8, pady=4)
        ctk.CTkLabel(frame, text=detail, text_color="#aabbd0", wraplength=180).pack(padx=8,pady=(0,12))
        return value
    elc_button_signature = None
    if LIGHT_SYSTEM == "QLC+":
        qlc_connection = qlc_card(0, "Tilkobling", "Kobler til …", f"{manager.host}:{manager.web_port}")
        qlc_latency = qlc_card(1, "Responstid", "—", "Statusrunde via WebSocket")
        button(qlc, "Åpne QLC+ prosjekt (Kiosk + Web)", open_qlc)
        qlc_phase = qlc_card(2, "QLC Manager", "Starter", "Dedikert tråd")
        qf = form(qlc)
        ctk.CTkLabel(qf, text="Manuell OSC-kontroll", font=("Segoe UI",18,"bold")).grid(row=0,column=0,columnspan=2,sticky="w",padx=12,pady=12)
        field(qf,"IP-adresse",ctk.CTkLabel(qf,text=manager.host,anchor="w"))
        field(qf,"OSC-port (UDP)",ctk.CTkLabel(qf,text=str(manager.osc_port),anchor="w"))
        channel = field(qf,"Kanalnavn",entry(qf))
        val = field(qf,"Verdi (0–255)",entry(qf,"255"))
        def send():
            v = int(val.get())
            if not 0 <= v <= 255: raise ValueError("Verdien må være mellom 0 og 255")
            name = channel.get().strip()
            if not name: raise ValueError("Oppgi kanalnavn")
            send_osc_til_qlc(name,v)
        ctk.CTkButton(qf,text="Send OSC-signal",command=lambda: safe(send)).grid(row=qf.grid_size()[1],column=0,columnspan=2,sticky="ew",padx=12,pady=12)
    else:
        qlc_connection = qlc_card(0, "Tilkobling", "Kobler til …", f"{manager.host}:{manager.port}")
        qlc_latency = qlc_card(1, "Responstid", "—", "TCP / JSON API")
        qlc_phase = qlc_card(2, "ELC Manager", "Starter", "Dedikert tråd")
        qf = form(qlc)
        ctk.CTkLabel(qf, text="API-godkjente lysknapper", font=("Segoe UI",18,"bold")).grid(row=0,column=0,columnspan=2,sticky="w",padx=12,pady=12)
        selected_button = field(qf,"API-navn",combo(qf,[""],""))
        button_detail = field(qf,"Knappetype",ctk.CTkLabel(qf,text="—",anchor="w",wraplength=350))
        def send_elc_input(value):
            name=selected_button.get().strip()
            if not name: raise ValueError("Velg en API-godkjent knapp")
            send_light_input(name,value)
        controls=ctk.CTkFrame(qf,fg_color="transparent")
        controls.grid(row=qf.grid_size()[1],column=0,columnspan=2,sticky="ew",padx=12,pady=8)
        ctk.CTkButton(controls,text="Aktiver / forny",command=lambda:safe(lambda:send_elc_input(255)),height=40).pack(side="left",fill="x",expand=True,padx=3)
        ctk.CTkButton(controls,text="Stopp / frigi",command=lambda:safe(lambda:send_elc_input(0)),height=40,fg_color="#a83232").pack(side="left",fill="x",expand=True,padx=3)
        ctk.CTkLabel(qf,text="Trigger: aktiver. Sekvens: start/stopp. Flash: frigi, eller forny innen 10 s.",wraplength=540,text_color="#aabbd0").grid(row=qf.grid_size()[1],column=0,columnspan=2,sticky="w",padx=12,pady=(0,10))

    qlog_frame = ctk.CTkFrame(qlc, fg_color="#20334B", corner_radius=12)
    qlog_frame.pack(fill="both", expand=True, padx=16, pady=12)
    ctk.CTkLabel(qlog_frame,text=LIGHT_SYSTEM+" hendelseslogg",font=("Segoe UI",18,"bold")).pack(anchor="w",padx=12,pady=12)
    qlc_log = ctk.CTkTextbox(qlog_frame,height=220,fg_color="#182536")
    qlc_log.pack(fill="both",expand=True,padx=12,pady=(0,12))
    qlc_log.configure(state="disabled")
    qlc_history = []
    def update_qlc_status():
        nonlocal elc_button_signature
        if closing.is_set(): return
        if LIGHT_SYSTEM == "QLC+":
            latency = manager.latency_ms
            connected = manager.ws is not None
            phase = manager.phase if manager.thread.is_alive() else "Stoppet"
        else:
            snapshot=manager.snapshot()
            latency=snapshot["latency_ms"]; connected=snapshot["connected"]
            phase=snapshot["phase"]
            buttons=snapshot["buttons"]
            names=[b["name"] for b in buttons]
            song_names=[b["name"] for b in buttons if b["type"] in ("sequence","flash")]
            signature=(tuple(names),tuple(song_names))
            if signature!=elc_button_signature:
                elc_button_signature=signature
                selected_button.configure(values=names or [""])
                scene.configure(values=song_names or [""])
                sc.configure(values=song_names or [""])
            selected=next((b for b in buttons if b["name"]==selected_button.get()),None)
            detail=(selected.get("label",selected["name"])+" · "+selected["type"]+(" · Takeover" if selected.get("takeover") else "")) if selected else "—"
            if button_detail.cget("text")!=detail: button_detail.configure(text=detail)
        qlc_connection.configure(text="● Tilkoblet" if connected else "● Frakoblet",text_color="#80d6a0" if connected else "#f08080")
        qlc_latency.configure(text=f"{latency:.1f} ms" if connected and latency is not None else "—")
        qlc_phase.configure(text=phase,text_color="#80d6a0" if connected else "#f08080")
        light_status.configure(text=LIGHT_SYSTEM+(" · Tilkoblet" if connected else " · Frakoblet"),text_color="#80d6a0" if connected else "#f08080")
        window.after(200,update_qlc_status)
    window.after(200,update_qlc_status)
    settings=page("Innstillinger"); sf=form(settings)
    for label,value in [("Server IP",hent_ip_adresse()),("Server port",serverPort),("Broadcast port",broadcastPort),("Lydklipp-mappe",path_til_lydklipp),("Lysstyring", LIGHT_SYSTEM+" (endre ved neste oppstart)")]:
        field(sf,label,ctk.CTkLabel(sf,text=str(value),wraplength=380,justify="left"))
    def change(key,value):
        globals()[key]=value; logg(f"{key} er nå: {value}")
    for label,key in [("Godta sang fra knapp","godta_knapp"),("Godta sang fra kort","godta_kort"),("Godta MP3-fil","godta_MP3")]:
        cb=ctk.CTkCheckBox(settings,text=label); cb.select() if globals()[key] else cb.deselect(); cb.configure(command=lambda c=cb,k=key: change(k,bool(c.get()))); cb.pack(anchor="w",padx=20,pady=8)
    
    def manual():
        content=Path(Funksjoner_beskrivelse).read_text(encoding="utf-8"); dialog=ctk.CTkToplevel(window); dialog.title("Client manual"); dialog.geometry("700x500"); t=ctk.CTkTextbox(dialog); t.pack(fill="both",expand=True); t.insert("end",content); t.configure(state="disabled")
    button(settings,"Client manual",manual)
    if LIGHT_SYSTEM == "QLC+": button(settings, "QLC+ dokumentasjon", open_qlc_documentation)
    button(settings,"Rediger config",open_config)
    button(settings,"Åpne lydklippmappe",lambda: os.startfile(path_til_lydklipp)) 
    reset_btn = button(settings, "Gjenopprett standardkonfigurasjon", reset_config)
    reset_btn.configure(fg_color="#B83232", hover_color="#922828")


    
    logs=page("Logg"); logview=ctk.CTkTextbox(logs,height=440); logview.pack(fill="both",expand=True,padx=12,pady=8); logview.configure(state="disabled")
    ctk.CTkLabel(central,text="Siste hendelser").pack(anchor="w",padx=12); recent=ctk.CTkTextbox(central,height=100); recent.pack(fill="x",padx=12,pady=8); recent.configure(state="disabled")
    history=[]
    def unlock():
        password=simpledialog.askstring("Passord","Skriv inn passord:",show="*",parent=window)
        if password=="elektra": show(cards)
        elif password is not None: messagebox.showwarning("Feil passord","Passordet er feil!",parent=window)
    for label,w in [("Oversikt",home),("Lydkontroller",audio),("Database",cards),("Lysstyring",qlc),("Innstillinger",settings),("Logg",logs)]:
        button(nav,label,unlock if w is cards else lambda w=w: show(w))
    
    def drain():
        for _ in range(200):
            try: kind,value=events.get_nowait()
            except queue.Empty: break
            if kind=="log":
                if LIGHT_SYSTEM in value:
                    qlc_history.append(value)
                    qlc_log.configure(state="normal")
                    qlc_log.insert("end",value+"\n")
                    if len(qlc_history)>500:
                        qlc_history.pop(0)
                        qlc_log.delete("1.0","2.0")
                    qlc_log.see("end")
                    qlc_log.configure(state="disabled")
                logview.configure(state="normal"); logview.insert("end",value+"\n"); logview.see("end"); logview.configure(state="disabled")
                history.append(value); del history[:-5]; recent.configure(state="normal"); recent.delete("1.0","end"); recent.insert("end","\n".join(reversed(history))); recent.configure(state="disabled")
            elif kind == "broadcast":
                message, state = value
                if state == 1:
                    active_broadcasts.add(str(message))
                elif state == 0:
                    active_broadcasts.discard(str(message))
                broadcast_title.configure(text=f"Aktive broadcasts ({len(active_broadcasts)})")
                broadcast_list.configure(text="\n".join(f"● {name} — Aktiv (1)" for name in sorted(active_broadcasts)) or "Ingen aktive broadcasts", text_color="#80d6a0" if active_broadcasts else "#aabbd0")
            elif kind == "takeover":
                active = value == 1
                mixer_icon.itemconfigure(mixer_circle, fill="#f5c451" if active else "#80d6a0")
                for item in mixer_controls:
                    mixer_icon.itemconfigure(item, state="hidden" if active else "normal")
                for item in [mixer_speaker, *mixer_cross]:
                    mixer_icon.itemconfigure(item, state="normal" if active else "hidden")
                mixer_status.configure(text="Miksebord – lyd kuttet" if active else "Miksebord – lyd aktiv", text_color="#f5c451" if active else "#80d6a0")
            elif kind == "network":
                ip, online = value
                server_status.configure(text=f"● Aktiv\n{ip}:{serverPort}")
                network_status.configure(text="● Tilkoblet" if online else "● Ingen kontakt", text_color="#80d6a0" if online else "#f08080")
            elif kind=="songs":
                for c in (song,csong): c.configure(values=value)
            elif kind=="scan":
                scan_busy[0]=False; token,callback,result,error=value
                if token["active"]:
                    token["active"]=False
                    if error or not result: messagebox.showwarning("Skanning",error or "Ingen ID funnet",parent=window)
                    else: safe(lambda: callback(result))
        status.configure(text=f"Spiller: {gjeldende_sang}" if Musikk_Spilles else "Ingen lydklipp spilles")
        if not closing.is_set(): window.after(100,drain)
    for child in window.winfo_children():
        if child is not central: child.destroy()
    central.pack(fill="both",expand=True,padx=16,pady=16); show(home); window.after(100,drain); window.after(50,animate_player)
    global music_thread, lighting_manager
    lighting_manager = manager
    manager.start()
    for target,label in [(network_monitor,"Nettverk"),(Server,"Server"),(musikkspiller,"Musikkspiller")]:
        worker = threading.Thread(target=target,name=label,daemon=(target != musikkspiller))
        if target == musikkspiller:
            music_thread = worker
        worker.start()

closing=threading.Event()
serverSocket=None
music_thread=None
lighting_manager=None
if __name__ == "__main__":
    ctk.set_appearance_mode("dark"); ctk.set_default_color_theme("blue")
    window = ctk.CTk()
    window.title("Kontoret Server")
    window.configure(fg_color="#101c2a")
    window.after(200, lambda: window.state("zoomed"))
    window.bind("<Escape>", lambda e: window.attributes("-fullscreen", False))
    try: window.iconbitmap(os.path.join(RESOURCE_DIR,Icon))
    except Exception: pass
    def close():
        global stopp_musikk
        closing.set(); stopp_musikk=True
        if serverSocket is not None: serverSocket.close()
        sang_queue.put([None, False])
        def wait_for_music():
            if music_thread is not None and music_thread.is_alive():
                window.after(100, wait_for_music)
            else:
                if lighting_manager is not None:
                    lighting_manager.submit('close')
                    if LIGHT_SYSTEM == "ELC+":
                        # Wait without blocking Tk while ELC+ releases its
                        # own sequences and closes both TCP sessions.
                        def finish_light_close():
                            if lighting_manager.thread.is_alive():
                                window.after(100,finish_light_close)
                            else: window.destroy()
                        finish_light_close()
                        return
                window.destroy()
        wait_for_music()
    window.protocol("WM_DELETE_WINDOW",close)
    startup=ctk.CTkFrame(window,fg_color="#20334B"); startup.pack(padx=40,pady=60,fill="x")
    ctk.CTkLabel(startup,text="Kontoret Server",font=("Segoe UI",30,"bold")).pack(pady=20)
    def startup_field(parent,label,value,secret=False):
        row=ctk.CTkFrame(parent,fg_color="transparent")
        row.pack(fill="x",padx=30,pady=6)
        ctk.CTkLabel(row,text=label,width=190,anchor="w").pack(side="left")
        e=ctk.CTkEntry(row,show="*" if secret else "")
        e.insert(0,str(value)); e.pack(side="left",fill="x",expand=True)
        return e

    server_port_entry=startup_field(startup,"Server port",serverPort)
    broadcast_entry=startup_field(startup,"Broadcast port",broadcastPort)
    backend_row=ctk.CTkFrame(startup,fg_color="transparent")
    backend_row.pack(fill="x",padx=30,pady=10)
    ctk.CTkLabel(backend_row,text="Lysstyring",width=190,anchor="w").pack(side="left")
    backend_select=ctk.CTkSegmentedButton(backend_row,values=["QLC+","ELC+"])
    backend_select.pack(side="left",fill="x",expand=True)
    qlc_fields=ctk.CTkFrame(startup,fg_color="transparent")
    elc_fields=ctk.CTkFrame(startup,fg_color="transparent")
    qlc_ip_entry=startup_field(qlc_fields,"QLC+ Server IP",QLC_IP)
    qlc_osc_entry=startup_field(qlc_fields,"QLC+ OSC-port",QLC_port)
    qlc_web_entry=startup_field(qlc_fields,"QLC+ Web-port",QLC_web_port)
    elc_ip_entry=startup_field(elc_fields,"ELC+ Server IP",ELC_IP)
    elc_port_entry=startup_field(elc_fields,"ELC+ TCP-port",ELC_PORT)
    elc_key_entry=startup_field(elc_fields,"ELC+ API-nøkkel",ELC_API_KEY,secret=True)
    ctk.CTkLabel(elc_fields,text="Bruk TCP-API-nøkkelen fra ELC+ – ikke webkoden.",text_color="#aabbd0",wraplength=500).pack(padx=30,pady=8)
    def select_backend(value):
        qlc_fields.pack_forget(); elc_fields.pack_forget()
        (qlc_fields if value=="QLC+" else elc_fields).pack(fill="x",after=backend_row)
    backend_select.configure(command=select_backend)
    backend_select.set(LIGHT_SYSTEM)
    select_backend(LIGHT_SYSTEM)
    def start():
        global serverPort,QLC_IP,QLC_port,QLC_web_port,broadcastPort,LIGHT_SYSTEM,ELC_IP,ELC_PORT,ELC_API_KEY
        try:
            port=int(server_port_entry.get()); broadcast=int(broadcast_entry.get())
            if not all(1<=p<=65535 for p in (port,broadcast)): raise ValueError("Ugyldig port")
            selected=backend_select.get()
            if selected=="QLC+":
                host=qlc_ip_entry.get().strip(); osc=int(qlc_osc_entry.get()); web=int(qlc_web_entry.get())
                if not host or not all(1<=p<=65535 for p in (osc,web)): raise ValueError("Ugyldig QLC+-adresse eller port")
                QLC_IP,QLC_port,QLC_web_port=host,osc,web
            else:
                host=elc_ip_entry.get().strip(); tcp=int(elc_port_entry.get()); key=elc_key_entry.get().strip()
                if not host or not 1024<=tcp<=65535: raise ValueError("Ugyldig ELC+-adresse eller port")
                if not (24<=len(key)<=128 and key.isascii() and key.isalnum()): raise ValueError("Oppgi gyldig ELC+ TCP-API-nøkkel")
                ELC_IP,ELC_PORT,ELC_API_KEY=host,tcp,key
            serverPort,broadcastPort,LIGHT_SYSTEM=port,broadcast,selected
            main(window)
        except Exception as e:
            if serverSocket is not None: serverSocket.close()
            messagebox.showerror("Oppstartsfeil",str(e),parent=window)
    ctk.CTkButton(startup,text="Start server",command=start,height=40).pack(pady=25)
    window.mainloop()
