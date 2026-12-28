# EKS – E-Link for ELC+ og QLC+

Denne oppdateringen bygger på Server(20261228-033038).py, CustomTkinter-versjonen med valg mellom ELC+ og QLC+. E-Link er et eget transportlag og endrer ikke lysmotorenes snapshot/restore eller scenehåndtering.

## Oppdater prosjektet

1. Ta sikkerhetskopi av Server.py og Kontoret Server.spec i ditt lokale Elektra-Kontoret-Server-repository.
2. Pakk ut denne ZIP-en i prosjektroten. Erstatt Server.py, ELink_Manager.py og Kontoret Server.spec. Oppdatert config_default.py inneholder standard E-Link-innstillinger (brukerens config.py er ikke med).
3. Behold eksisterende config.py og legg eventuelt til blokkene fra config_elink.example.py. Ikke overskriv ELC-nøkkel eller andre eksisterende innstillinger. Ikke publiser tokens eller din private config.py på GitHub.
4. Installer riktig Windows-wheel fra ELink-library, bygget for din Python-versjon (f.eks. cp312 for Python 3.12). Hvis filen er i en GitHub Actions ZIP, pakk den ut først.
   ```powershell
   python --version
   python -m pip install "C:\sti\til\elektra_elink-0.2.0-...whl"
   python -c "import elink._native; print(elink._native.__file__)"
   ```
   Ved bruk av .venv: bruk .venv\Scripts\python.exe i stedet for python. Fjern/omdøp eventuell gammel lokal elink.py, ellers kan den overskygge pakkens native binding.
5. Kjør `python Server.py`. Under **Kommunikasjon** i oppstartsmenyen: kryss av Aktiver E-Link, velg ID og porter. Eksisterende TCP-server kan være aktiv samtidig eller slås av.
6. Etter oppstart finner du E-Link i sidemenyen og et eget statuskort på Oversikt. Enhetens ID vises når E-Link-handshake er fullført. Oppstartfeil vises i E-Link-siden og i loggen.

## Kompilering

Kjør `build_server_elink.bat` fra prosjektroten etter at wheel er installert. Scriptet bruker .venv hvis den finnes, ellers python fra PATH. Det bygger den oppdaterte Kontoret Server.spec; E-Link-pakken og C++-utvidelsen inkluderes. Eksisterende requirements.txt, Client.py, klient-spec, QLC_Manager.py, ELC_Manager.py, database.py og installer.iss beholdes. Bruk eksisterende Inno Setup installer.iss når både Server og Client ligger i dist. Stopp gammel server før du erstatter eller installerer EXE.

Hvis eksisterende build.bat bygger fra Server.py direkte, bruk denne kompileringskommandoen i stedet:
```powershell
python -m PyInstaller --noconfirm --clean "Kontoret Server.spec"
```
Ikke bygg med et annet Python-miljø enn det der E-Link er installert.

## Tilgang og API

Standard ID: EKS-Server; TCP 15000; UDP discovery 25001. Discovery-port må være identisk med klientenes port.

E-Link er deaktivert som standard. Slå på ved oppstart eller sett elink_enabled = True i config.py.
Registrer en unik ID med token og tillatte kommandoer per enhet. Lag token med:
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```
Bruk token i config.py og på den aktuelle enheten. Ikke bruk ELC+-API-nøkkelen som E-Link-token.

```python
elink_devices = {
    "ESP32-01": {
        "token": "<sett inn generert token her>",
        "commands": ["spill_sang", "get_status", "light_input"]
    }
}
```

E-Link overfører JSON-dictionaries med request_id, command, args og token. Eksempel:
```python
link.send("EKS-Server", {
    "request_id": 1,
    "command": "spill_sang",
    "args": ["Test", True, 0.8, True, "Fest", ""],
    "token": token
})
```
EKS svarer kun til avsenderens ID: {"request_id":1,"success":true,"result":1}. success betyr behandlet API-kall; result er gammel EKS-returverdi. 1=lagt i kø, 2=avvist, 3=stopp forespurt, 4=stopp avvist.

| Kommando | Args |
|---|---|
| get_status | [] |
| get_lydklipp | [] |
| spill_sang | [lydklipp, start, volum, pause Spotify, scene, broadcast] |
| spill_sang_fra_kort | [kort-ID] |
| light_input | [navn eller OSC-adresse, verdi 0–255] |
| qlc_input | Samme som light_input (eldre alias) |
| elc_input | [ELC+-knappnavn, verdi 0–255]; bare når ELC+ er valgt |
| get_database | [] |
| save_card | [kort-ID, navn, lydklipp, start, volum, pause Spotify, scene, broadcast] |
| delete_card | [kort-ID, navn] |

light_input følger valgt lysmotor: ELC+ bruker knappnavn/mapping; QLC+ bruker OSC-adresse med /. Databasekommandoer bruker eksisterende database_path under LOCALAPPDATA. MP3-overføring fungerer fortsatt bare via eksisterende TCP. Tradisjonell UDP-broadcast er beholdt.

Token over E-Link er ikke kryptert og er ikke mTLS. Bruk kun på betrodd, isolert lokalnett. Eksisterende TCP-server er fortsatt uten E-Link-tilgangskontroll; slå den av hvis den ikke trengs. Ikke eksponer portene mot internett.

## Test

Registrer EKS-Test med get_status-tillatelse og en egen token. Start EKS og kjør:
```powershell
python elink_test.py
```
Test uten fysisk utstyr:
```powershell
python -m unittest test_elink_eks test_server_dispatch
```
Testene sjekker discovery, direkte svar, tillatelser, validering, valgt lysmotor, fast databasesti og samtidige startkommandoer. Selve Windows-grensesnittet, PyInstaller-bygget, Spotify og fysisk lysutstyr må prøves på Windows.
