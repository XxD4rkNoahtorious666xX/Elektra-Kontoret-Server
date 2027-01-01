# Elektra Control Server – enklere betjening

Oppdatering basert på serverrepoet etter utskilling av klienten og E-Link 0.3.0.
ZIP inneholder endrede Python-filer og den siste E-Link broadcast-oppdateringen.
Det er ikke en komplett erstatning for repoet. Ta backup eller commit egne
endringer, og pakk ut over serverrepoet. Behold palett.json, config, database,
lydklipp, build.bat, installer.iss og GitHub-workflow.

## Bruk
- Oversikt: avspillingsfase, aktive broadcasts, fjernstart og MP3-mottak.
  Tekniske indikatorer er fortsatt nederst. Midlertidige meldinger har eget felt.
- Lydavspilling: volum i prosent. Velg lydklipp eksplisitt. Lys og ekstra
  broadcast aktiveres med avkryssing. Takeover følger fremdeles avspillingen.
  Listen oppdateres ved serverstart, sidebytte og periodisk (ca. 3 s).
- RFID-kort: automatisk kortliste, søk, Nytt kort, Rediger, Test kort og Slett.
  ID låses ved redigering; opprettelse med en eksisterende kort-ID avvises.
  Velg stopp-handling for stoppkort. Tomt lydklipp betyr stopp aktivt lydklipp;
  et bestemt lydklipp kan fortsatt angis for stoppkort. Test kort utfører selve
  handlingen lokalt etter bekreftelse. Skanning har fem sekunders tidsfrist.
- Lysstyring: diagnostikk, API-/OSC-test, adresse, status, responstid og feilmelding.
  ELC+ har ikke dynamiske lyskontroller. Test forbindelse henter API-knapper,
  og manuelle testkommandoer venter på svar. ELC+ Flash-testen har eksisterende
  tidsbegrensning på 10 sekunder. Deaktiver frigir kun testsekvens/Flash som
  ECS selv har startet. Trigger har ikke en deaktiveringskommando.
  QLC+ OSC gir ikke mottaksbekreftelse; Test forbindelse tester WebSocket.
- Innstillinger: behold samme fire faner. Vis bare valgt lysmotors innstillinger;
  velg Ingen for server uten lysstyring. ELC+ uten API-nøkkel hindrer ikke lyd-
  eller nettverksserveren fra å starte. Avanserte porter kan åpnes ved behov.
  Nettverks- og lysendringer krever omstart av servermotoren. Fjernstart og
  femminutters MP3-mottak forblir under Generelt.
- Hendelseslogg: nye hendelser skal ikke tvinge brukeren opp til toppen mens
  eldre hendelser leses; bare oversikten viser de siste fem.

## Kompatibilitet
Eksisterende TCP-/E-Link-kommandoer, svarformater, databaseformat og
konfigurasjonsfil bevares. Lokale GUI-kommandoer har tydeligere avvisningsårsaker.
UDP og E-Link set_output sendes fortsatt samtidig, til tilkoblede E-Link-enheter.
Ingen nye Python-avhengigheter. Ingen endring av palett.json, klientrepo,
installer eller workflow.

## Kjøring
Kjør Start_Server.bat fra serverrepoet. Ved behov kan følgende tester kjøres
med eksisterende Python 3.12-miljø og E-Link 0.3.0:

    .\.venv\Scripts\python.exe -m unittest -v test_intuitive test_eks test_elink_eks test_broadcast_elink
    .\.venv\Scripts\python.exe test_qt_smoke.py

Testene bruker midlertidig database og simulerte lys-/lydfunksjoner.
Fysisk RFID-leser, ESP32, ELC+, QLC+, Windows-kompilering og faktisk
lydavspilling er ikke verifisert i Linux-testmiljøet.
