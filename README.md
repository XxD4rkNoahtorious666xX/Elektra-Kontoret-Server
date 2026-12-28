# Elektra Control Server – PySide6

Ny server og klient med felles Qt-tema. Eksisterende EKS TCP-protokoll, E-Link 0.2.0,
Spotify/lydklipp, RFID og QLC+/ELC+ er fortsatt tilgjengelig.

## Oppdatering av eksisterende prosjekt (Windows)

1. Ta backup av repoet, `%LOCALAPPDATA%\Elektra\Kontoret System\Server` og gammel `config.py`.
2. Pakk ut innholdet i denne ZIP-filen i roten av EKS-repoet. Behold eksisterende
   `.github/workflows`, egne prosjektfiler og den gamle lokale konfigurasjonen for migrering.
3. Installer Python 3.12, Git, Visual Studio Build Tools (C++ ved bygging av E-Link fra kilde)
   og Inno Setup 6/7.
4. Kjør `build.bat` fra aktivert Python-miljø. Den installerer avhengigheter og E-Link.
   Alternativt kan `ELINK_WHEEL` settes til en kompatibel lokal Windows-wheel.
5. Installasjonsprogrammet ligger i `Output\Elektra_Kontoret_System_Setup.exe`.
   Eksisterende AppId, EXE-navn og installasjonsmappe er beholdt.

## Kjør fra kildekode

I PowerShell, i repoets rot:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install "elektra-elink @ git+https://github.com/XxD4rkNoahtorious666xX/ELink-library.git@df182e4"
.\.venv\Scripts\python.exe Server.py
# I en annen terminal:
.\.venv\Scripts\python.exe Client.py
```

E-Link er valgfritt ved kjøring fra kilde, men inkludert i begge Windows-bygg.
Åpne Innstillinger, velg lysmotor og lagre. Start serveren. Åpne klienten,
sett samme serveradresse og port, lagre og koble til. Serveren kan settes til
automatisk oppstart og klienten til automatisk tilkobling.

## Felles fargepalett

Rediger `palett.json` og start serveren og klienten på nytt. Behold feltnavnene
og bruk seks heksadesimale sifre etter #. Eksempelvis styrer `ACCENT` ikonet
og rammen på aktivt menyvalg. `PANEL` styrer sidemenyen og statuslinjen.
`SUCCESS`, `WARNING` og `ERROR` styrer statusfarger. Ikonfilene for Windows
endres ikke.

Ved kjøring fra Python ligger filen ved siden av Server.py. Etter installasjon
ligger den i installasjonsmappen over Server og Client. Ingen ny kompilering
kreves for å endre farger. Oppdateringer beholder den lokale paletten.
Ved feil i den installerte paletten bruker programmet innebygde standardfarger.

## Innstillinger og data

Server: `%LOCALAPPDATA%\Elektra\Kontoret System\Server\config.json`

Klient: `%LOCALAPPDATA%\Elektra\Kontoret System\Client\config.json`

Ved første serverstart av programmet importeres støttede literal-verdier fra
`config.py` ved siden av Server.py/Server.exe hvis JSON ikke finnes. Python-koden
i gammel config blir ikke utført. Den gamle filen slettes aldri. Kontroller
valg og API-nøkkel etter migrering. Klientens adresse settes i klientens
innstillinger. Standardvalg ved ny installasjon er QLC+, TCP aktiv og E-Link av.

Lagring er atomisk, og forrige JSON kopieres til `config.backup.json`.
Endringer i nettverks- og lysoppsett tas i bruk etter omstart av servermotoren.
Klienten må koble fra/til. Endring av kortleser gjelder neste skanning.
Lydklipp og SQLite-database ligger på samme sted som før og skal ikke
kopieres til GitHub. Ingen API-nøkkel følger med i denne pakken.

## Oversikt og MP3

Start programmet med Start_Server.bat i prosjektmappen. Start serveren fra
Oversikt eller aktiver automatisk oppstart. Statuslinjen nederst viser IP-adresse og TCP-status.
Hold pekeren over IP-adressen for å se alle adressene og porten.

Under **Innstillinger → Generelt** åpner **Godta MP3-opplasting i 5 min** mottaket umiddelbart. Du kan
fornye timeren eller stenge tidlig. Etter tidsfristen avvises nye opplastinger.
En overføring som allerede er godkjent, kan fullføres innen sin egen grense
på fem minutter. Serveren starter alltid med stengt mottak, uansett eldre
innstillinger. MP3 krever aktiv TCP-server, også med E-Link som transport.

ELC+ bruker API-navn direkte. Oppdater eldre scenereferanser i kortene ved behov.

## E-Link

1. Aktiver E-Link i serverens innstillinger. Etter oppgradering fra den gamle enhetslisten må du aktivere det på nytt én gang.
2. Velg eventuelt et felles token på minst 16 tegn. Tomt felt gir åpen tilgang.
3. Lagre og start servermotoren på nytt. Velg E-Link i klienten med egen unik ID,
   serverens ID og samme discovery-port. Bruk ulike TCP-porter på samme maskin.
   Angi samme token på klienten dersom serveren krever det.
4. Koble til. Enheter vises automatisk. Ingen forhåndsregistrering eller valg
   av kommandoer kreves. Knapp- og kortvalgene under Innstillinger → Generelt gjelder alle fjernklienter på TCP og E-Link straks du lagrer. Lokale kontroller er uendret.

Alle klienter med tilgang kan bruke hele E-Link-API-et, også redigere og slette kort.
Token sendes ukryptert og lagres lokalt i JSON. Den separate TCP-serveren
krever ingen token. Bruk et avgrenset, betrodd lokalnett.
AppId, datamapper, eksisterende standard-ID-er for E-Link og filnavnet på
installasjonspakken er beholdt for kompatibilitet. De nye programfilene heter
Elektra Control Server.exe og Elektra Control Client.exe. Oppdater eventuelle
egne snarveier og startkommandoer som bruker de gamle navnene.

## GitHub Actions

Behold eksisterende workflow som kjører `build.bat` på Windows og publiserer
`Output/Elektra_Kontoret_System_Setup.exe`. `build.bat` returnerer feilkode ved
feil, stopper uten pause i Actions, og henter E-Link fra fast Git-revisjon.
E-Link trenger en tilgjengelig repo/kilde og C++-verktøykjede, eller en
lokal wheel via ELINK_WHEEL. Ingen endring i din release-tagging er gjort.
Hvis workflow har egne PyInstaller-kall eller egne referanser til config.py
eller .spec må disse erstattes med build.bat (eller oppdateres tilsvarende).
Versjonen i installer.iss og version*.txt er beholdt fra kildene; oppdater
versjonsnummer med din etablerte releaseprosess før publisering.

## Testing

`python -m unittest -v test_eks` kjører lokale regresjonstester.
GUI-smoke: `python test_qt_smoke.py`.
Disse bruker midlertidig database, dummy lysmanager og ingen reelle lydfiler.
E-Link-testen bruker native bibliotek dersom det finnes. Ved test på samme
maskin brukes loopback-broadcast 127.255.255.255; normal LAN-drift bruker
konfigurert broadcast-IP (standard 255.255.255.255).

Se KODEGJENNOMGANG.md for oversikt over filer, kjente begrensninger og funn.
