# Climate Bridge 0.3.11

![Climate Bridge](climate_bridge/icon.png)

Onafhankelijke Home Assistant-app voor één of meer HomeWizard-meters voor temperatuur en luchtvochtigheid. Chromium leest de zichtbare daggrafieken op hwenergy.app. De app kan actuele waarden en de gevonden meetpunten van gisteren en vandaag via MQTT aanbieden.

> **Disclaimer** — Climate Bridge is een onafhankelijk hobbyproject voor privégebruik. Voor commerciële exploitatie van HomeWizard-producten of -diensten is [schriftelijke toestemming van HomeWizard](https://www.homewizard.com/nl/gebruikersovereenkomst/) vereist. Gebruik is op eigen risico. De maker sluit aansprakelijkheid uit voor zover de wet dat toestaat.

## Beveiliging en privacy

Lees [privacy](PRIVACY.md), [veilig melden](SECURITY.md) en [beveiligingsgrenzen](THREAT_MODEL.md). Deel geen inloggegevens, back-ups of overstapcodes in issues.

## Nieuw in 0.3.11

- Climate Bridge blijft op Debian 13 en gebruikt Chromium Headless Shell voor het uitlezen van grafieken. De build controleert de browser en Python-afhankelijkheden.
- De controle op gelekte sleutels maakt één extra uitzondering voor een fictief meter-ID in een specifieke historische testregel. De containerscan blijft alle hoge en kritieke bevindingen melden.
- De update vereist geen nieuwe instellingen. De opgeslagen historie blijft behouden.

## Nieuw in 0.3.10

- De archiefscan herkent Engelse weekdagen met twee letters in de grafieken voor temperatuur en luchtvochtigheid. De weekdag moet overeenkomen met de gevraagde datum.
- Na de update controleert de app de afgelopen 30 dagen opnieuw en vult ontbrekende metingen aan. Je instellingen en bestaande meetwaarden blijven behouden.

## Nieuw in 0.3.9

- De historiescan krijgt voorrang. Automatische en handmatige uitlezingen wachten tot de scan klaar is of pauzeert.
- **Sync** toont de pauze. Tijdens de scan is **Ophalen** uitgeschakeld. De laatst bekende waarden blijven zichtbaar.

## Nieuw in 0.3.8

- Een onderbroken archiefscan kan opnieuw starten tussen twee reguliere uitlezingen. Handmatig verversen houdt voorrang.
- Sync toont de mislukte stap, de vroegste nieuwe poging en een waarschuwing bij een meting van minstens een uur oud.

## Nieuw in 0.3.7

- Open **Sync** naast de verversknop voor de status per meter, de laatste meting en de dekking over 7 en 30 dagen.
- De app activeert het juiste tabblad, controleert de meetdatum en probeert lege archiefscans één keer opnieuw. Bij een mislukte actuele uitlezing krijgt de dagscan voorrang.

## Nieuw in 0.3.6

- De archiefscan kan een tweede tabblad openen binnen dezelfde browsersessie om oudere dagen op te halen.
- Na afloop verdwijnt het voortgangspercentage. Waarschuwingen over ontbrekende metingen blijven zichtbaar.

## Nieuw in 0.3.5

- De weekgrafiek toont afzonderlijke vijfminutenmetingen met datum en tijd. De weergaven voor 30 en 365 dagen houden daggemiddelden.
- Climate Bridge vult op de achtergrond ontbrekende meetpunten aan voor de laatste 30 dagen, eerst de afgelopen week. De voortgang is te zien bij de meerdaagse grafieken. De bestaande MQTT-instellingen blijven gelijk.

## Nieuw in 0.3.1

- De einddatum en periode staan op gelijke hoogte. De middelste zoomknop toont de zichtbare duur, ook bij zoomen met twee vingers. Tik erop om de hele dag te zien.
- De tijdlijn volgt de nieuwste meting tot je zelf een tijdstip kiest. De cursor stopt bij de laatste beschikbare meting van de dag.
- Met **Ophalen** vraag je een nieuwe uitlezing aan. De app toont de voortgang, de laatste synchronisatie en de meettijd apart. Bij verbindingsverlies blijven de gegevens zichtbaar.
- Geen configuratiewijzigingen nodig.

## Nieuw in 0.3.0

Bekijk dauwpunt, absolute luchtvochtigheid, trends en vochtcomfort in de webinterface. Bestaande meetpunten worden lokaal omgerekend. MQTT voegt negen sensoren per meter toe. Geef optioneel een volume en doelvochtigheid op voor maximaal drie ruimteberekeningen. De [handleiding](climate_bridge/DOCS.md) bevat een voorbeeld. De oorspronkelijke CSV blijft beschikbaar naast de uitgebreide export.

## Interactieve grafieken

Open de webinterface en kies een datum of een periode van 7, 30 of 365 dagen. Veeg over een grafiek om temperatuur en luchtvochtigheid tegelijk af te lezen. Zoom met twee vingers of de knoppen. De grafieken gebruiken de lokale metingen en werken zonder MQTT en HACS.

**Nieuw in 0.2.0** · Elke meter heeft een eigen lokaal SQLite-archief. De app importeert de resterende meetpunten uit 0.1.9 en bouwt vanaf daar historie op. Exporteer de losse metingen per periode als CSV. Zie [gebruik en back-ups](climate_bridge/DOCS.md).

## Meerdere meters

Zet in **Configuratie** de optie **Alle meters** aan, sla op en herstart. Zorg dat voor iedere meter beide daggrafieken op hetzelfde overzicht van hwenergy.app staan. Elke meter krijgt een eigen MQTT-apparaat met temperatuur, luchtvochtigheid en daghistorie. In de webinterface vind je per meter een dashboardkaart.

Gebruik je al een meter? Behoud de bestaande meter-ID en MQTT-instellingen. Zie [updaten en instellen](climate_bridge/DOCS.md) voor de keuze van de hoofdmeter.

## Installatie

[![Voeg Climate Bridge toe aan Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Frtvisser88%2Fhw_humtemp)

Klik op de knop om deze repository toe te voegen. Voor handmatige installatie gebruik je `https://github.com/rtvisser88/hw_humtemp`. Home Assistant moet de repository kunnen lezen.

1. Voeg bij handmatige installatie de GitHub-URL van deze repository toe onder Instellingen → Apps → Appwinkel → ⋮ → Repositories.
2. Installeer Climate Bridge en vul de HomeWizard-gegevens in op het tabblad Configuratie.
3. Start met publiceren uit. Controleer in het logboek of de juiste meter wordt uitgelezen.
4. Configureer MQTT en schakel publiceren in. Zie [instellingen en dashboard](climate_bridge/DOCS.md).

HomeWizard ontwikkelt of ondersteunt deze app niet. De uitlezing via de webinterface is experimenteel. Wijzigingen bij HomeWizard kunnen de uitlezing onderbreken. Er is geen garantie dat ieder meetpunt wordt gevonden.

## Ontwikkeling

De repository bevat één app. De container wordt lokaal gebouwd. De workflow in .github bouwt de container en draait de tests zonder externe accounts. Publiceer nooit een kopie van een geïnstalleerde lokale app of de map /data.
