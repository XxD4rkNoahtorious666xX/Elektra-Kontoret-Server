# Broadcast til E-Link-utganger (ECS)

Oppdatering for serverrepoet etter at klienten ble flyttet til eget repo.
Pakk ut i roten av serverrepoet. De fire eksisterende Python-filene erstattes.
Hvis du har lokale endringer i disse filene, ta vare på dem før du erstatter.

## Bruk
- Aktiver E-Link i serveren.
- På ESP-en, bruk serverens E-Link-ID (normalt EKS-Server) som mål og samme
  search-port som serveren (normalt 25001). ESP-en må være tilkoblet.
- Opprett en utgang med samme ID som broadcast-navnet, f.eks. Takeover.
  Utgangs-ID-en er tegnfølsom. Firmware 0.7/0.8 tillater A-Z, a-z, 0-9, - og _
  (maks. 24 tegn).
- Start lydklippet: både ordinær UDP-broadcast og E-Link sendes.
- Stopp/avslutt lydklippet: de samme utgangene får false.
- Tilpassede broadcast-navn fungerer også. Enheter uten tilsvarende utgang
  kan avvise kommandoen uten at dette stopper de øvrige mottakerne.
- En ny E-Link-forbindelse under en aktiv broadcast får aktiv tilstand.
- Hvis firmware bruker utgangstoken, sett samme separate token i
  Innstillinger > E-Link > Broadcast til utganger; start serveren på nytt.
  Tokenet sendes ukryptert til alle tilkoblede E-Link-enheter. Bruk kun på
  betrodd lokalnett. Ikke gjenbruk serverens tilgangstoken.

På E-Link-strømmen sendes JSON-objekter avsluttet med linjeskift, f.eks.
`{"request_id":"ecs-output-unik-id","command":"set_output","args":["Takeover",true]}`
og tilsvarende med false. Sendekø er ikke en leveringsbekreftelse.
E-Link 0.3 sender til tilkoblede TCP-sesjoner, ikke alle oppdagede enheter.

## Test
Kjør med prosjektets eksisterende Python 3.12 og E-Link 0.3-wheel:
`.\.venv\Scripts\python.exe -m unittest -v test_broadcast_elink test_eks test_elink_eks`

Testet med E-Link 0.3.0 native og tre lokale E-Link-klienter på Linux, inkludert
UDP, sen tilkobling, av/på, respons uten svarsløyfe, UDP-feil, MP3-opplasting
og eksisterende TCP-funksjoner. Qt-smoketest passerte. Fysisk ESP og Windows
er ikke testet i dette miljøet.
