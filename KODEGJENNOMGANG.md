# Kodegjennomgang – Elektra Control Server

Omfang: medfølgende server-/klientkilder, databasen, E-Link-manageren,
ELC-/QLC-managerne, seriell kortleser, konfig, PyInstaller og Inno Setup.
Gjennomgangen er basert på tilgjengelige prosjektfiler. Eksterne GitHub
Actions-workflowfiler og eventuelle andre filer i din lokale arbeidsmappe
er ikke verifisert. Ingenting er slettet eller pushet til GitHub.

## Funn og tiltak

| Prioritet | Funn i tidligere kode | Tiltak |
|---|---|---|
| Kritisk | Gammel TCP-server stoler på alle klienter på nettverket. | Beholdt for kompatibilitet; kan deaktiveres i GUI. E-Link med valgfritt felles token. Ingen TLS; bruk betrodd nett. |
| Kritisk | config.py kan inneholde API-nøkler. Den kjøres som kode og kan havne i installer/repo. | Lokal JSON, validering, maskert felt, literal-import uten kjøring, fjernet fra installer. Roter nøkler som tidligere har vært i offentlig repo. |
| Høy | TCP recv(1024) er ikke en meldingsgrense, feiler ved oppdelte JSON-pakker. | Les komplett JSON med begrenset header, tidsavbrudd, én kommando per forbindelse. |
| Høy | Nettverks- og databaseoperasjoner kunne blokkere GUI eller aksessere GUI fra bakgrunnstråd. | Arbeidertråder med Qt-signaler; serverkjerne uten GUI-import. |
| Høy | MP3-mottak kunne omgå av/på-valget, akseptere ufullstendige filer og feil filnavn. | Sjekk tillatelse, filnavn, 100 MiB-grense, midlertidig fil og atomisk flytting. |
| Høy | Avspilling/Spotify/lys hadde flere løse globale flagg og opprydding ved feil var sårbar. | En avspillingsarbeider, lås, stoppsignal, finally-opprydding, volum gjenopprettes til opprinnelig nivå. |
| Høy | Databaseforbindelser kunne bli stående åpne; klient kunne påvirke databasevalg. | Context manager, transaksjoner, fast databasesti og beholdt skjema. |
| Middels | get_database kunne sende to JSON-verdier på samme forbindelse. | Ny server sender ett svar; ny klient kan lese første svar fra gammel server. |
| Middels | Hardkodet lokalt UI-passord beskyttet ikke nettverks-API-et. | Fjernet (lokal databaseadministrasjon har ikke separat lås). E-Link støtter felles token; legacy TCP er fortsatt åpent. |
| Middels | Dupliserte gamle serverutgaver, konfigmaler og genererte bygg vanskeliggjør vedlikehold. | Aktiv modulstruktur, tydelig build.bat, .gitignore og oppryddingsoversikt. |
| Lav | Logg med nyeste først scrollet feil vei. | Nyeste først, automatisk til toppen ved nye hendelser, begrenset til 2000 linjer. |

## Aktiv filstruktur i ny versjon

| Fil | Bruk |
|---|---|
| Server.py | PySide6 server, sider og lokal betjening |
| Client.py | PySide6 klient, TCP/E-Link og MP3-overføring |
| eks_core.py | Avspilling, Spotify, TCP-server, broadcasts, API, livssyklus |
| eks_config.py | Standardverdier, validering, migrering og lagring |
| eks_protocol.py | TCP-protokoll, klienttransport, E-Link-klient |
| eks_ui.py | Felles Qt-komponenter, bakgrunnsjobber, innstillinger og kort/lyd-sider |
| theme.py | Felles Qt-stil |
| ELink_Manager.py | Native E-Link-integrasjon, tilgangskontroll, parametervalidering |
| QLC_Manager.py | QLC+ WebSocket/OSC, snapshot og restore |
| ELC_Manager.py, elc_client.py | ELC+ TCP-API og takeover |
| database.py | SQLite-kortdatabase |
| les_fra_esp.py | Seriell kortleser |
| ELC_server.ico, ELC_client.ico | Program- og installerikoner |
| Funksjoner_manual.txt, QLC_Dokumentasjon.pdf | Brukerdokumentasjon tilgjengelig fra GUI |
| requirements.txt, build.bat, installer.iss, version.txt, version_client.txt | Byggekjede, Windows-pakking og installasjon |
| test_eks.py, test_qt_smoke.py | Regresjonstester og GUI-smoketest (ikke runtime) |
| README.md, KODEGJENNOMGANG.md, .gitignore | Dokumentasjon og Git-opprydding |

## Filer som kan ryddes bort fra repoets rot

Arkiver først; ikke bruk en blind slett-kommando. Filnavn med parenteser i
tilgjengelige kopier kan være lokale navnesuffikser fra opplasting. Match mot
reelle filnavn i repoet.

| Fil eller mappe | Anbefaling |
|---|---|
| Server_gammel.py | Arkiver. Ikke brukt i ny bygging eller import. |
| Server_CTkinter.py | Arkiver. Erstattet av PySide6 Server.py. |
| Server(20261228-032758).py, Server(20261228-033038).py | Behold som backup utenfor aktiv kildekode; ikke runtime. |
| config_backup.py | Arkiver lokalt; ikke bygges. Kan inneholde hemmeligheter. |
| config_default.py | Fjernes fra aktiv build; standarder er nå i eks_config.py. |
| config_elink.example.py | Ikke nødvendig for GUI; kan arkiveres som dokumentasjon. |
| Kontoret Server.spec / Kontoret Client.spec | Genereres på nytt av build.bat; ikke nødvendig som håndvedlikeholdte filer dersom ingen andre workflows refererer til dem. |
| elink_test.py og test_elink_eks.py | Utviklingstester, ikke nødvendige for kjøring. Behold gjerne i tests/; test_eks.py dekker ny kjerne. |
| build_server_elink.bat (hvis den finnes) | Overflødig når ny build.bat bygger begge programmer, men kontroller workflow først. |
| build/, dist/, Output/, __pycache__/, .venv/ | Genererte mapper. Kan regenereres; Output kan inneholde installere du ønsker å arkivere. |
| config.py | Brukes kun til engangsmigrering. Ikke slett før innstillinger er kontrollert i JSON. Behold privat backup. |
| QLC_Main.qxw (hvis den finnes) | Valgfritt QLC+ prosjekt, ikke direkte import i Python og ikke i installer; behold hvis det driver anlegget. Velges i GUI. |
| .github/workflows/ | Behold. Bygger/publiserer prosjektet, selv om de ikke importeres av Python. |
| min_database.db, sanger_kontoret/, config.json, config.backup.json | Brukerdata; behold. Ikke legg dem i offentlig Git-repo. |

.gitignore stopper nye uønskede filer, men fjerner ikke allerede sporede filer
eller hemmeligheter fra historikken. Sjekk `git status` og `git ls-files`
før opprydding; ta backup.

## Verifisering og gjenstående

- Python-regresjonstester: konfigmigrering/validering, gammelt SQLite-skjema,
  TCP-fragmentering og API, MP3-mottak/ufullstendig fil, native E-Link på loopback
  med og uten felles token.
- PySide6: Server- og Client-vinduer opprettet og tegnet i Linux offscreen Qt.
- Ikke utført: Windows PyInstaller/Inno Setup-kompilering, GitHub Actions-kjøring,
  fysisk ESP/RFID, Spotify via Windows COM, ekte QLC+/ELC+-anlegg eller live lyd.
- Lysmanagerne beholdes i stedet for å skrive om hele maskinvareprotokollen.
  ELC+ viser knapper fra API; QLC+-manuell kontroll styres med OSC-adresse.
  QLC+ snapshot/restore er avhengig av aktiv WebSocket og at prosjektet passer.
- En ny sang avvises når avspilling allerede er reservert; dette unngår
  konkurrerende takeovers, ikke en avspillingsliste med flere samtidige jobber.
- Lokale innstillinger og E-Link-innstillinger trer i kraft ved restart av
  servermotoren, ikke automatisk under takeover.
- Det gamle visuelle databasepassordet erstattes ikke av en ny lokal
  admin-lås i dette utkastet. Begrens tilgang til PC-en og legacy TCP.
- Eksisterende API- og programversjoner er beholdt; oppdater versjoner i
  publiseringsprosessen når du er klar for release.

Anbefalt: test ny installasjon og oppgradering på en separat Windows-maskin,
med lokal kopi av database og eksisterende QLC-/ELC-oppsett, før produksjon.
