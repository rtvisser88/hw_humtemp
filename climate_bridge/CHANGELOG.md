# 0.3.11

- Climate Bridge blijft op Debian 13 en gebruikt Chromium Headless Shell voor het uitlezen van grafieken. De build controleert de browser en Python-afhankelijkheden.
- De controle op gelekte sleutels maakt één extra uitzondering voor een fictief meter-ID in een specifieke historische testregel. De containerscan blijft alle hoge en kritieke bevindingen melden.
- De update vereist geen nieuwe instellingen. De opgeslagen historie blijft behouden.

# 0.3.10

- De archiefscan herkent Engelse weekdagen met twee letters in de grafieken voor temperatuur en luchtvochtigheid. De weekdag moet overeenkomen met de gevraagde datum.
- Na de update controleert de app de afgelopen 30 dagen opnieuw en vult ontbrekende metingen aan. Je instellingen en bestaande meetwaarden blijven behouden.

# 0.3.9

- De historiescan krijgt voorrang. Automatische en handmatige uitlezingen wachten tot de scan klaar is of pauzeert.
- **Sync** toont de pauze. Tijdens de scan is **Ophalen** uitgeschakeld. De laatst bekende waarden blijven zichtbaar.

# 0.3.8

- Een onderbroken archiefscan kan opnieuw starten tussen twee reguliere uitlezingen. Handmatig verversen houdt voorrang.
- Sync toont de mislukte stap, de vroegste nieuwe poging en een waarschuwing bij een meting van minstens een uur oud.

# 0.3.7

- Open **Sync** naast de verversknop voor de status per meter, de laatste meting en de dekking over 7 en 30 dagen.
- De app activeert het juiste tabblad, controleert de meetdatum en probeert lege archiefscans één keer opnieuw. Bij een mislukte actuele uitlezing krijgt de dagscan voorrang.

# 0.3.6

- De archiefscan kan een tweede tabblad openen binnen dezelfde browsersessie om oudere dagen op te halen.
- Na afloop verdwijnt het voortgangspercentage. Waarschuwingen over ontbrekende metingen blijven zichtbaar.

# 0.3.5

- Bij ophalen zie je het percentage afgehandelde taken (grafieken en verwerking per meter). Bij de historie zie je apart het percentage gecontroleerde dagen van de laatste 30 dagen. Ook na controle kunnen brongegevens ontbreken.
- De weekgrafiek toont afzonderlijke vijfminutenmetingen met datum en tijd. De weergaven voor 30 en 365 dagen houden daggemiddelden.
- Climate Bridge vult op de achtergrond ontbrekende meetpunten aan voor de laatste 30 dagen, eerst de afgelopen week. De voortgang is te zien bij de meerdaagse grafieken. De bestaande MQTT-instellingen blijven gelijk.

# 0.3.4

- Tik rechtsboven op de ronde pijl om gegevens op te halen. Het tandwiel ernaast opent de installatie-informatie, dashboardkaarten per meter en de eventuele overstapcode.

# 0.3.3

- Compacte mobiele weergave zonder dubbele titel of losse veeg- en zoomuitleg. Tik op de datumregel voor de kalender en periode. CSV-export staat onder de grafieken.

# 0.3.2

- De meternaam staat boven het verkorte ID. De CSV-links passen zich aan de schermbreedte aan.
- Geen wijzigingen in configuratie, MQTT of historie.

# 0.3.1

- De einddatum en periode staan op gelijke hoogte. De middelste zoomknop toont de zichtbare duur, ook bij zoomen met twee vingers. Tik erop om de hele dag te zien.
- De tijdlijn volgt de nieuwste meting tot je zelf een tijdstip kiest. De cursor stopt bij de laatste beschikbare meting van de dag.
- Met **Ophalen** vraag je een nieuwe uitlezing aan. De app toont de voortgang, de laatste synchronisatie en de meettijd apart. Bij verbindingsverlies blijven de gegevens zichtbaar.
- Geen configuratiewijzigingen nodig.

# 0.3.0

- Overzicht, Klimaat en Trends met vochtcomfort, absolute luchtvochtigheid, dauwpunt en drie trends. De optionele weergave Ruimte gebruikt volume en/of doelvochtigheid per meter.
- Negen nieuwe MQTT-sensoren per meter inclusief meetstatus. Maximaal drie extra ruimtewaarden. Bestaande MQTT-identiteiten en het SQLite-schema blijven behouden.
- Berekende historie en uitgebreide CSV naast de oorspronkelijke export. Geen nieuwe verplichte instellingen.
- Extra regressietests voor de berekeningen, de mobiele webinterface, de MQTT-berichten en de uitvoer van meetgegevens.

# 0.2.1

- Logboeken tonen tijdelijke meternummers en laten de waarden en namen weg.
- Extra controles bij aanmelden, via Ingress en bij CSV-export. Een externe MQTT-verbinding zonder TLS geeft een waarschuwing.
- Strengere lokale bestandsrechten en een integriteitscontrole voor bestaande SQLite-archieven.
- Nieuwere Debian-basis en uitgebreidere automatische tests. Configuratie, opslagindeling en MQTT-topics blijven gelijk.

# 0.2.0

- Lokaal SQLite-archief per meter met automatische import van de beschikbare metingen uit 0.1.9.
- Kalender en grafieken met daggemiddelden over 7, 30 of 365 dagen. Tik op **24 u** voor de gekozen dag.
- CSV-export per meter met alle beschikbare metingen in de gekozen periode.
- MQTT blijft de vertrouwde twee dagen publiceren. Maak voor de update een back-up inclusief appgegevens.

# 0.1.9

- Interactieve grafieken voor vandaag en gisteren per meter. Veeg om beide waarden af te lezen en zoom met twee vingers of de knoppen.
- Lokale meetpunten vervangen de schermafbeeldingen. De pagina ververst elke minuut en laat ontbrekende metingen open.
- Bestaande instellingen, MQTT-identiteiten en daghistorie blijven bruikbaar.

# 0.1.8

- Optie **Alle meters** voor automatische detectie binnen één woningoverzicht.
- Per meter een MQTT-apparaat, twee actuele sensoren, daghistorie, grafieken en een dashboardkaart.
- De hoofdmeter behoudt zijn MQTT-identiteit. De andere meters krijgen eigen topics en lokale opslag.

# 0.1.7

- Volledige installatiegids en Nederlandse uitleg per optie.
- Dashboardvoorbeeld op maat in de webinterface.
- Overstapcode voor behoud van MQTT-identiteit bij overgang van lokaal naar een repository.

# 0.1.6

Configureerbare meter, tijdzone, naam, model, intervallen, MQTT en historie-entiteit. Eigen logo en icoon. Afzonderlijke cache per meter.
