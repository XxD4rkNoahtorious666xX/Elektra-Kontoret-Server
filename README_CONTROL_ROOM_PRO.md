# Elektra Control Server – Control Room Pro

Samlet kildekodeoppdatering fra ECS Control Room. Inkluderer tidligere serverforbedringer
og erstatter den smaragdgrønne standardpaletten med Deep Midnight: nesten svarte blå kort, mørk marineblå sidemeny og dempede knapper og hover-flater.

## Installer
1. Stopp serveren. Ta sikkerhetskopi av egne kildekodeendringer og palett.json.
2. Pakk ut hele ZIP-filen i roten av Elektra-Kontoret-Server, erstatt filene.
3. Start Start_Server.bat som før. Ingen nye biblioteker kreves.
4. Bruk eksisterende build.bat / GitHub Actions til å bygge installasjonsprogrammet.

Behold lokal config.json, database, lydklipp, .venv og byggoppsett.
En installert EXE kan ha en ekstern palett.json i installasjonsroten som overstyrer
innebygde farger. Bytt denne til den nye paletten hvis du vil ha Midnight Blue i
en slik installasjon. Start programmet på nytt etter endring.

## Visuelle endringer
* Midnight Blue: mørk marineblå, lyseblå aksenter og grønne tilkoblingsstatusmerker. Mørkere standardknapper i sidemenyen (NAV_BUTTON).
* Animated borders: en myk lysstripe går rundt aktive paneler (lydavspilling,
  E-Link, lysforbindelse og broadcast). Ingen blinkende effekter.
* Spotlight hover: lokal glød følger musepekeren over paneler og RFID-/E-Link-kort.
  Overlegget stjeler ikke museklikk.
* Staggered entrance: paneler tones inn etter hverandre ved sidebytte (180 ms,
  45 ms forskyvning), og rask navigasjon avbryter tidligere animasjoner.
* Takeover: beholdt status i statuslinjen og listen over aktive broadcasts.
  Ingen Takeover-spesifikk ramme eller banner. Vanlig blå aktivitetseffekt ved
  faktisk avspilling eller andre aktive broadcasts beholdes. Ingen endring i
  selve broadcast-signalet eller stopp av lyd.
* E-Link-nettverkskart: viser server-ID og tilkoblede peers, med opptil åtte
  enheter per kartside. Alle enheter er fortsatt tilgjengelige i enhetskortene.

## Trafikk i nettverkskartet
Blå puls fra ECS mot enhet: bytes som E-Link aksepterte i sendekø (set_output,
API-svar og MP3-bekreftelser). Ikke en leveringskvittering.
Grønn puls mot ECS: faktiske bytes mottatt fra enheten i TCP-applikasjonsstrømmen,
inkludert forespørsler, svar og MP3-data. Ikke UDP-discovery eller heartbeat.
Tall under enheten er summer av applikasjonsbytes siden tilkoblingen startet.
Pulsene bygger på faktiske hendelser og forsvinner etter ca. 1,4 sekunder.
Ingen meldingsinnhold, tokens eller trafikkhistorikk logges av kartet. Metadata
deles bare med lokalt GUI; get_status og E-Link-protokollen er uendret.
Skjulte kart/paneler stopper animasjonene.

## Kompatibilitet
PySide6 og E-Link 0.3.0 som før. Ingen endring i ELC+ diagnostikk eller
lysstyring. Tidligere broadcast set_output og MP3-støtte beholdes.
Testet med Qt offscreen og lokale E-Link-forbindelser; Windows-EXE, fysisk lyd,
RFID og ESP32 må verifiseres på egen maskin.

## Lydvisning
Oversikten viser bare én grafisk fremdriftsvisning: bølgeformen med avspillingsmarkør. Ved manglende PCM-data og kjent varighet vises en enkel reserve-fremdriftslinje i samme område. Tid og gjenstående tid beholdes.
