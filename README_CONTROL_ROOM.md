# Elektra Control Server – Control Room (tidligere versjon)

Se README_CONTROL_ROOM_PRO.md for nåværende palett og nye visuelle effekter.

Kumulativ kildekodeoppdatering basert på ECS_Intuitivitet_Oppdatering. Ingen klientkode,
oppsettfiler med lokale verdier, database, lydklipp eller byggartefakter er med.

## Installasjon
1. Stopp ECS. Ta en kopi av eventuelle egne endringer (særlig palett.json).
2. Pakk ut alle filene i roten av Elektra-Kontoret-Server og erstatt eksisterende filer.
3. Start med Start_Server.bat (eksisterende Python 3.12-miljø, PySide6 og E-Link 0.3.0).
4. Når du er fornøyd, bygg som før med build.bat eller push til GitHub.

Ingen nye Python-biblioteker er nødvendige. Ikke slett config.json, databasen,
sanger_kontoret eller .venv. ZIP-en inneholder ikke disse.

## Endringer
- Mørk smaragdgrønn Control Room-palett i palett.json, med subtil statisk bakgrunnsglød.
- Sidemenymarkør glir over 170 ms. Sidebytte har 145 ms fade.
- Statusindikatorene gir en kort, diskret puls ved tilkobling eller endret E-Link-antall.
- Oversikt: aktivt lydklipp, faktisk bølgeform, fremdrift, tid igjen, Spotify-status,
  aktive broadcasts, E-Link-antall, lysforbindelse, fjerntilgang og siste hendelser.
- Bølgeformen beregnes fra dekodet PCM-lyd i en eksisterende bakgrunnstråd,
  med et begrenset antall prøver. Det er en amplitudekurve med animert avspillingsmarkør,
  ikke en FFT eller en tilfeldig animasjon. Den oppdateres bare mens avspilling vises.
  Dersom lydformatet ikke kan analyseres, fortsetter avspillingen uten bølgeform.
- RFID: søkbare, kompakte kort med navn, kort-ID, lydklipp/handling. Klikk for å velge,
  dobbeltklikk for redigering; de eksisterende handlingene beholdes.
- E-Link: enhetskort for faktisk tilkoblede enheter, uten krav om manuell registrering.
  Serverens ID og felles search-port vises fortsatt.
- Hendelseslogg: ikoner og farger basert på hendelsestype, nyeste først.
  Hold musepekeren over en hendelse for full original loggtekst; Ctrl+C for kopi.
- Lysstyringssiden er fortsatt bare en kommunikasjons- og kommandotest mot lysmotoren.
  Ingen ny dynamisk lysstyring er lagt til.
- Tidligere forbedringer, inkludert broadcast som set_output over E-Link, er med.

## Palett
Fargene kan endres i palett.json. Nytt: LOG_AUDIO og LOG_LIGHT (valgfrie nøkler).
For en installert EXE kan en eksisterende ekstern palett.json overstyre de innebygde
fargene. Kopier den nye paletten til installasjonsmappens rot dersom du ønsker
Control Room-fargene der også. Start programmet på nytt.

## Tester
19 automatiserte tester og GUI smoke-test bestått i Linux med Qt offscreen.
Nye tester omfatter PCM-konvolutt, fallback, loggkategorier, kortvalg og bølgeform.
Fysisk Windows-lydavspilling, ESP32/RFID-leser og Windows-installasjonsbygg krever
lokal test. Ingen Windows-EXE er bygget her.
