# Climate Bridge 0.3.11

Open **Sync** naast de verversknop. Tijdens het ophalen zie je het percentage afgehandelde taken. De aparte voortgangsbalk voor de laatste 30 dagen telt alleen dagen met zowel temperatuur als luchtvochtigheid. Ook gedeeltelijk gevulde dagen tellen mee. De teller kan onder 100% blijven als de meter later in gebruik is genomen.

Met deze app kun je de temperatuur en luchtvochtigheid van één of meer HomeWizard-meters in Home Assistant bekijken. De app leest de grafieken op HomeWizard Energy Web uit. De interne webinterface toont interactieve grafieken uit het lokale archief. Met MQTT krijgt elke meter naast temperatuur, vochtigheid en daghistorie ook berekende waarden en meetstatus.

**Heb je de lokale versie al?** Lees eerst ‘Overstappen’ onderaan. Laat de twee versies nooit tegelijk publiceren voor dezelfde meter.

## Grafieken en verversen in 0.3.1

- De einddatum en periode staan op gelijke hoogte. De middelste zoomknop toont de zichtbare duur, ook bij zoomen met twee vingers. Tik erop om de hele dag te zien.
- De tijdlijn volgt de nieuwste meting tot je zelf een tijdstip kiest. De cursor stopt bij de laatste beschikbare meting van de dag.
- Met **Ophalen** vraag je een nieuwe uitlezing aan. De app toont de voortgang, de laatste synchronisatie en de meettijd apart. Bij verbindingsverlies blijven de gegevens zichtbaar.
- Geen configuratiewijzigingen nodig.

Tik op **Vandaag** om weer de nieuwste meting te volgen. Met **+** en **−** verander je het tijdvenster tussen één en 24 uur. Bij meerdere dagen opent **24 u** de geselecteerde dag.

De ronde pijl **Ophalen** laat de app de grafieken van vandaag opnieuw uitlezen. Tijdens een uitlezing en tot 60 seconden na een handmatige aanvraag is de knop uitgeschakeld. HomeWizard bepaalt wanneer nieuwe metingen beschikbaar zijn. Een geslaagde synchronisatie kan dus dezelfde meettijd opleveren.

Als de webinterface de app niet bereikt, probeert ze na 30 seconden opnieuw verbinding te maken. Controleer bij aanhoudende problemen het logboek.

## Bijwerken

Maak vooraf een back-up inclusief appgegevens. Er zijn geen nieuwe verplichte opties. Logboeken gebruiken tijdelijke meternummers. Controleer meetwaarden en tijdstippen in de webinterface. Bij een onbevestigde login volgt een pauze van vijf minuten voordat de app afsluit. Controleer dan het account. De waarschuwing voor een externe MQTT-broker zonder TLS verandert de instellingen niet. Stem TLS en poort af met je brokerbeheerder.

Meer informatie in [Privacy](https://github.com/rtvisser88/hw_humtemp/blob/main/PRIVACY.md) en [Veilig melden](https://github.com/rtvisser88/hw_humtemp/blob/main/SECURITY.md).

## Klimaat en ruimte instellen

Na de update werken de bestaande opties en grafieken direct. De app rekent met opgeslagen meetpunten, ook van vóór deze update. Ontbrekende metingen worden niet aangevuld. Home Assistant begint de historie van nieuwe MQTT-entiteiten bij het eerste ontvangen bericht.

1. Open **Overzicht** en kies vandaag of gisteren. Veeg over de grafiek voor het tijdstip en de bijbehorende vochtcomfortklasse. De klasse gebruikt uitsluitend relatieve luchtvochtigheid. Onder 30% is zeer droog, boven 70% zeer vochtig. Standaard geldt 40 t/m 60% als comfortabel. Daartussen staat droog of vochtig. Dit is een indicatie.
2. **Klimaat** toont absolute luchtvochtigheid en dauwpunt. De app berekent de verzadigingsdampdruk met de Magnus-formule boven vloeibaar water tussen −45 en 60 °C. Hiervoor moeten beide metingen op hetzelfde tijdstip beschikbaar zijn. Bij 0% is het dauwpunt onbekend.
3. **Trends** toont de verandering per uur via lineaire regressie op maximaal 60 minuten. De app vereist per reeks minimaal drie punten over minstens 30 minuten. Na een gat groter dan 15 minuten begint de reeks opnieuw. Een verandering van 50 naar 53% is +3 procentpunt (pp).
4. **Ruimte** verschijnt zodra minstens één meter een luchtvolume of doel heeft. Open **Configuratie → Ruimtes** en voeg voor die meter een regel toe. De volledige meter-ID vind je met de instructies in stap 2 van de installatie. Je kunt ook in de YAML-weergave uitsluitend het onderdeel `rooms` aanpassen. Bewaar alle andere opties. Gebruik een punt als decimaalteken in YAML.

```yaml
rooms:
  - device_id: "a1b2c3d4e5f6"
    volume_m3: 22.75
    target_pct: 55
    comfort_min: 40
    comfort_max: 60
```

5. Vervang de voorbeeld-ID. Gebruik per meter één regel met unieke ID. Alle overige velden in een regel mogen weg. Sla op en herstart. Laat de lijst leeg als je geen ruimteberekeningen of eigen comfortgrenzen wilt. Er is geen extra meter-ID nodig voor de automatische basisfuncties.
6. Bereken het luchtvolume uit lengte × breedte × hoogte in meters (0,01 t/m 100.000 m³). Alleen het volume geeft de totale massa waterdamp in gram. Alleen het doel (1 t/m 100%) geeft de afwijking in procentpunten. Samen leveren ze ook het theoretisch te verwijderen vocht. Comfortgrenzen mogen tussen 30 en 70% liggen met de ondergrens onder de bovengrens.
7. Bij 19,9 °C en 66% geeft dit voorbeeld 11,3 g/m³, een dauwpunt van 13,4 °C en ongeveer 42,9 ml boven het doel. De schatting geldt alleen voor de lucht bij gelijkblijvende temperatuur. Vocht uit materialen en ventilatie is buiten beschouwing gelaten. Aanpassingen aan ruimte of doel veranderen ook de berekende historie in de app.

Bij 1 en 7 dagen zie je afzonderlijke metingen. Bij 30 en 365 dagen berekent de app eerst per meetpunt en daarna het gemiddelde per kalenderdag. De vochtcomfortklasse hoort dan bij de gemiddelde relatieve luchtvochtigheid. Tik op een dag en op **24 u** om in te zoomen. **CSV** behoudt de oorspronkelijke drie kolommen. **CSV uitgebreid** voegt berekeningen en de vochtcomfortklasse toe per meettijd. Ontbrekende waarden blijven leeg.

Bij actieve MQTT-publicatie komen negen entiteiten bij de drie bestaande. Met ruimte-instellingen zijn er maximaal vijftien per meter. De nieuwe waarden worden op `<basistopic>/climate` verzonden. Controleer bij eigen brokerrechten ook het discovery-prefix. Laatste meetmoment, ouderdom in minuten en meetstatus worden bij uitlezen vernieuwd. De ouderdom is een momentopname. Na de ingestelde maximale leeftijd toont de app bij een bekende vorige meting de status Verouderd. Bij uitval van de app of broker kunnen sensoren onbeschikbaar worden.

## Lokaal archief en CSV

Maak voor de update een Home Assistant-back-up inclusief Climate Bridge. Werk de bestaande GitHub-app bij. Je instellingen en MQTT-entiteiten blijven behouden. Zodra de app een meter opent, importeert ze de nog aanwezige metingen uit versie 0.1.9. Herstarten levert geen dubbele meetpunten op.

Kies in de webinterface **Einddatum** en **Periode**. De einddatum telt mee. Bij **1 dag** en **7 dagen** zie je de gevonden vijfminutenmetingen. Bij **30 of 365 dagen** toont elke stip het gemiddelde van de beschikbare metingen van die dag. Een gedeeltelijke dag telt ook mee. De statistieken onder de grafiek gaan dan over de daggemiddelden. Veeg naar een datum en tik op **24 u** om in te zoomen op die dag. Kies **Vandaag** om terug te gaan.

Tik bij een meter op **CSV ↓** voor de afzonderlijke metingen in de gekozen periode. Het bestand gebruikt UTF-8, puntkomma’s, decimale komma’s en tijdstippen met tijdzone-offset. Ontbrekende waarden blijven leeg. De export bevat de hele gekozen periode, ook als je hebt ingezoomd.

Na een geslaagde uitlezing vult de app de laatste 30 kalenderdagen inclusief vandaag aan. Vandaag en gisteren komen uit de reguliere uitlezing. Eerst volgen de vijf overige dagen van de week en direct daarna de 23 dagen ervoor. De app gebruikt een extra browsertabblad met de bestaande sessie. Tijdens de archiefscan pauzeren actuele uitlezingen en is **Ophalen** uitgeschakeld. **Sync** blijft de voortgang tonen. Vooral de eerste scan kan lang duren. Zodra de scan klaar is of pauzeert voor een langere herkansing, sluit het archieftabblad. Is het interval verstreken, dan volgt direct één actuele uitlezing.

Kies **7 dagen** om het aantal dagen met metingen te zien. Open **Sync** voor de voortgang. Een dag met enkele punten telt ook mee. De aanvraag kan meerdere synchronisatierondes duren. Ontbrekende metingen blijven leeg. De app slaat alleen herkende datums op, vult temperatuur en luchtvochtigheid apart aan en overschrijft daarbij geen bestaande waarden. Bij ontbrekende dagen of onvolledige grafieken probeert de app het op een volgende dag opnieuw. Na een onderbreking probeert de app het opnieuw na 15 seconden, 45 seconden, 5 minuten en vervolgens om de 15 minuten, zodra er ruimte is tussen de actuele uitlezingen. Bij een aanmeldfout wacht de app minimaal 5 minuten. Sync toont de stap en de vroegste tijd voor de volgende poging. Controleer het logboek op *Archiefscan* of *Archief aanvullen onderbroken*.

Oudere periodes buiten deze 30 dagen gebruiken alleen het lokale archief. De app kan alleen gegevens overnemen die zichtbaar zijn in HomeWizard Energy Web. Verwijderde lokale metingen binnen de 30 dagen kunnen daardoor opnieuw verschijnen als de bron ze nog toont.

De database per meter in `/data/climate-cache/<meter-id>/klimaat.sqlite3` blijft groeien. Er is geen automatische verwijdering na 365 dagen. Bewaar regelmatig een back-up inclusief appgegevens. Verwijdering van de app kan ook het archief wissen. De MQTT-sensor Daghistorie blijft beperkt tot gisteren en vandaag.

## Meerdere meters en update vanaf 0.1.7

1. Werk de bestaande GitHub-app bij en behoud je instellingen. **Alle meters** staat standaard uit. Met één meter hoef je niets te wijzigen.
2. Voeg voor elke meter beide daggrafieken toe aan hetzelfde woningoverzicht. Stop eventuele andere bridges die dezelfde meters publiceren. De app kan alle volledige grafiekparen op dit overzicht uitlezen, ook later toegevoegde meters.
3. Zet **Alle meters** aan, sla op en herstart. Laat een bestaande **Meter-ID** of overstapcode staan. Die wijst de hoofdmeter aan. Zonder ID kiest de app de enige eerder opgeslagen meter, of bij een nieuwe installatie de eerste ID in alfabetische volgorde. De app onthoudt die keuze. Vul bij twijfel vooraf de ID van de oorspronkelijke meter in.
4. Alleen de hoofdmeter gebruikt de ingestelde naam, het aangepaste basistopic, de historie-ID en eventuele overstapcode. Andere meters heten *Klimaat* met de laatste zes tekens van hun ID. Je kunt ze in Home Assistant hernoemen. Bij een eigen broker moet de gebruiker ook op `climate_bridge_<meter-id>/#` kunnen schrijven.
5. Controleer per meter de logregels en de drie oorspronkelijke sensoren uit stap 5. Kopieer de kaart onder de juiste meter in de webinterface. Een volledige scan duurt langer naarmate er meer grafieken zijn. De pauze begint na de ronde.

Ontbreekt een meter? Bekijk of beide daggrafieken zichtbaar zijn. Zie je alleen daghistorie? Controleer of beide grafieken een recent punt met **dezelfde meettijd** hebben. Een ontbrekend meetpaar blokkeert de andere meters niet. Als je een meter verwijdert uit het overzicht, kunnen oude MQTT-entiteiten en historie zichtbaar blijven.

## 1. Controleer eerst de bron

1. Open [HomeWizard Energy Web](https://hwenergy.app/) en log in met je eigen account. Controleer of je toegang hebt tot de juiste woning.
2. Open het overzicht en kies **Dag**. Controleer of de temperatuur én de luchtvochtigheid van dezelfde meter als grafiek in het overzicht staan. Voeg ontbrekende grafieken toe via de bediening van het overzicht.
3. Tik op de grafieken en noteer de tijd en de waarde van de laatste meting. Controleer ook de vorige dag met de pijl links van de datum. Als de webpagina geen punten toont, kan Climate Bridge die niet overnemen.
4. Gebruik een Nederlands of Engels overzicht. De app herkent Vandaag, Gisteren, Today en Yesterday. Bij meerdere woningen moet de juiste woning na inloggen automatisch openen.

## 2. Installeer de app en kies de meter

1. Gebruik Home Assistant met Supervisor en de appwinkel op amd64 of aarch64. Open **Instellingen → Apps → Appwinkel → ⋮ → Repositories**. Plak `https://github.com/rtvisser88/hw_humtemp` en kies **Toevoegen**. Sla deze stap over als de app al geïnstalleerd is.
2. Zoek **Climate Bridge**, kies **Installeren** en open **Configuratie**. De eerste installatie bouwt de container en kan enkele minuten duren.
3. Vul je HomeWizard-account en wachtwoord in. Kies een naam voor de ruimte. Laat publiceren uit. Heb je één meter met beide grafieken, laat de meter-ID dan leeg.
4. Voor automatische detectie zet je **Alle meters** aan. Wil je zelf een meter-ID kiezen, open dan hwenergy.app op een computer. Kies met de rechtermuisknop op de juiste grafiek **Inspecteren**. Zoek in **Elements** of **Inspector** naar `thermohygrometer_`. Bekijk het attribuut `src` van het bijbehorende iframe. Bij `thermohygrometer_a1b2c3d4e5f6_temperature.html` vul je alleen `a1b2c3d4e5f6` in. Controleer of dezelfde code bij de luchtvochtigheid staat. Het voorbeeld is fictief.
5. Kies **Opslaan**. Gebruik **Info → Starten** of **Herstarten** als de app al draait. Na iedere wijziging van de opties moet de app opnieuw starten.

## 3. Test zonder MQTT

Open **Logboek** en wacht de eerste ronde af. Die kan enkele minuten duren. Controleer de regels met *Dagscan*, *Meetpaar ontvangen* en *Historie-entiteit ingesteld*. Vergelijk in de webinterface de temperatuur, luchtvochtigheid en vooral het tijdstip met stap 1. De app combineert alleen metingen met dezelfde tijd. Een meetpunt van gisteren kan rond middernacht tijdelijk het laatste geldige punt zijn.

Open **Info → Webinterface openen**. Hier vind je na een geslaagde scan de interactieve grafieken van vandaag en gisteren en een dashboardvoorbeeld. De uitlezing zelf vereist geen MQTT. Ga verder voor de drie entiteiten in Home Assistant.

### Grafieken bedienen

Tik op de datumregel onder de zoomknoppen om einddatum en periode te kiezen. Bij meerdere dagen zie je daggemiddelden. De CSV-links staan onder de grafieken van elke meter.

Kies **Vandaag** of **Gisteren**. Veeg horizontaal of sleep de aanwijzer. Beide grafieken tonen hetzelfde tijdstip in de ingestelde tijdzone. Gebruik de pijltjestoetsen voor stappen van vijf minuten. Zoom met twee vingers of met **+** en **−**. Tik op **24 u** voor de hele dag en de laatste meting.

De stippellijnen markeren minimum en maximum. Het gemiddelde gebruikt alle gevonden punten van de gekozen dag. Een streepje betekent dat op dat tijdstip geen meting beschikbaar is. De app laat gaten open. De pagina controleert elke minuut de lokale gegevens. Hoe snel er nieuwe meetpunten zijn, hangt af van HomeWizard en de ingestelde intervallen. De webinterface werkt zonder HACS of MQTT.

## 4. Verbind MQTT

1. Werkt MQTT al voor andere apparaten? Gebruik dezelfde broker. Laat de bestaande gebruikers en de instellingen van andere apparaten intact.
2. Nog geen broker? Installeer via **Instellingen → Apps → Appwinkel** de officiële **Mosquitto broker**. Start deze en zet automatisch starten aan.
3. Ga naar **Instellingen → Apparaten & diensten → Integraties**. Configureer de ontdekte MQTT-integratie of voeg **MQTT** toe. Zorg dat deze met dezelfde broker is verbonden en dat MQTT Discovery actief is.
4. Bij de officiële Mosquitto-app kun je een aparte Home Assistant-gebruiker aanmaken via **Instellingen → Personen → Gebruikers**. Zet zo nodig de geavanceerde modus in je profiel aan. Kies bijvoorbeeld `climate_mqtt`, geef geen beheerdersrechten en bewaar het wachtwoord. Gebruik de inlognaam. De namen `homeassistant` en `addons` zijn gereserveerd. Bij een eigen broker maak je de gebruiker daar aan en geef je schrijfrechten op het basistopic en de discovery-topics.
5. Ga terug naar **Climate Bridge → Configuratie**. Vul de MQTT-gebruikersnaam en het bijbehorende wachtwoord in. Voor de interne Mosquitto-app laat je `core-mosquitto`, poort `1883` en TLS uit staan. Gebruik bij een externe broker de beveiligde verbinding en poort die de beheerder opgeeft.
6. Zet **Via MQTT publiceren** aan, sla op en herstart. Zoek naar *Daghistorie verzonden* en *MQTT verzonden* in het logboek.

## 5. Controleer het resultaat en voeg een dashboard toe

1. Open **Instellingen → Apparaten & diensten → MQTT → Apparaten** en zoek de ingestelde apparaatnaam. Controleer **Temperatuur**, **Luchtvochtigheid** en **Daghistorie**. Zet daarna desgewenst automatisch starten voor Climate Bridge aan.
2. De waarde van Daghistorie is het totale aantal gevonden punten van beide reeksen. Onder **Ontwikkelaarshulpmiddelen → Toestanden** vind je bij die sensor de attributen `temperature` en `humidity`. De tijdstippen zijn uitgedrukt in milliseconden sinds 1970. De gewone geschiedenis van de twee actuele sensoren begint bij ontvangst.
3. Voor de optionele grafieken op je eigen dashboard installeer je [HACS](https://www.hacs.xyz/docs/use/download/download/) als het nog ontbreekt. Zoek binnen HACS naar **ApexCharts Card**, download de kaart en vernieuw je browser of sluit de mobiele app en open hem opnieuw.
4. Open de webinterface van Climate Bridge. Tik rechtsboven op het tandwiel naast de ronde ververspijl. Klap bij de juiste meter **Dashboardkaart** open en kopieer de YAML. Kies op je eigen dashboard **Bewerken → Kaart toevoegen → Handmatig**, plak de YAML en sla op. Controleer in beide reeksen de entiteits-ID. Bij een eerder hernoemde sensor kan deze afwijken van de voorgestelde ID.
5. De tijdas begint gisteren om middernacht en beslaat 48 uur. Het resterende deel van vandaag is leeg. Rond een klokwisseling kan de tijdas een uur afwijken. Dubbelzinnige lokale tijden worden overgeslagen. De app tekent alleen gevonden punten. Een volledige dag met metingen om de vijf minuten heeft normaal 288 punten per reeks.

## Alle opties

**HomeWizard-account** (`hw_user`)  
Gebruik het e-mailadres waarmee je zelf op hwenergy.app inlogt.

**HomeWizard-wachtwoord** (`hw_password`)  
Vul het wachtwoord van hetzelfde account in. Test het eerst op hwenergy.app.

**Alle meters** (`all_meters`)

Schakel in voor alle meters met beide daggrafieken in hetzelfde overzicht. Laat uit om één meter te volgen.

**Meter-ID** (`device_id`)  
Met Alle meters aan is dit de optionele hoofdmeter. Anders kies je hier één meter als er meerdere zijn. Zie stap 2.

**Naam van de hoofdmeter** (`device_name`)
Kies zelf een herkenbare naam, bijvoorbeeld Woonkamer. Dit is de apparaatnaam in MQTT.

**Model** (`device_model`)  
Lees de modelcode van het etiket of de apparaatdetails. HWE-TMP-11 is het standaardmodel.

**Tijdzone** (`timezone`)  
Neem de tijdzone over uit Instellingen → Systeem → Algemeen. Voor Nederland is dit Europe/Amsterdam.

**Pauze tussen rondes** (`interval_seconds`)  
300 seconden is vijf minuten na afloop van elke ronde. Kies 300 tot 3600.

**Maximale leeftijd** (`max_age_minutes`)  
Na 90 minuten vervalt een oud meetpaar. Kies 10 tot 360 minuten en houd rekening met vertraagde uploads.

**Volledige scan van vandaag** (`scan_minutes`)  
De app scant standaard na minstens 30 minuten opnieuw de hele dag. Kies 5 tot 180 minuten.

**Via MQTT publiceren** (`publish`)  
Laat uit tijdens de eerste test. Zet aan zodra de broker en de gebruiker werken.

**Adres van de broker** (`mqtt_host`)  
Gebruik core-mosquitto voor de officiële Mosquitto-app. Neem anders de hostnaam uit je brokerinstellingen, zonder protocol of poort.

**MQTT-poort** (`mqtt_port`)  
De interne broker gebruikt normaal 1883. Controleer bij een externe broker welke poort er is ingesteld, vaak 8883 bij TLS.

**TLS gebruiken** (`mqtt_tls`)  
Laat uit voor de standaard interne verbinding. Zet aan als je broker TLS met een vertrouwd certificaat gebruikt.

**MQTT-gebruikersnaam** (`mqtt_user`)  
Gebruik de aanmeldnaam van een aparte brokergebruiker. Zie stap 4 voor het aanmaken.

**MQTT-wachtwoord** (`mqtt_password`)  
Vul het wachtwoord van de brokergebruiker in. Deel het nooit in een foutmelding.

**Basistopic** (`mqtt_base`)  
Laat leeg voor een automatisch topic per meter. Wijzig dit alleen als je een eigen topic nodig hebt, bijvoorbeeld woning/klimaat.

**MQTT Discovery-prefix** (`discovery_prefix`)  
Gebruik homeassistant tenzij je bij de MQTT-integratie zelf een ander prefix hebt ingesteld.

**Historie-entiteit** (`history_entity`)  
Laat leeg voor een automatische naam. Bij eerste registratie kun je zelf sensor.woonkamer_daghistorie kiezen. Controleer de werkelijke ID onder Entiteiten.

**Overstapcode** (`migration_profile`)  
Alleen voor de overstap vanaf de lokale versie. Kopieer de code uit de oude webinterface. Laat anders leeg.

## Overstappen vanaf de lokale versie

Maak eerst een Home Assistant-back-up inclusief de lokale app. Werk de lokale installatie bij naar 0.1.7 met het persoonlijke updatebestand. Open de lokale webinterface en kopieer de **Overstapcode**. De code bevat een meter-ID, MQTT-identificatie en apparaatinstellingen. Houd de code privé. Er staan geen wachtwoorden in.

Installeer daarna de GitHub-versie als tweede app. Laat deze nog uit. Neem de instellingen uit de lokale configuratie over en vul ook de overstapcode in. Neem de bestaande MQTT-basis en historie-ID over als die expliciet zijn ingesteld. Stop de lokale app, zet automatisch starten en watchdog daarvan uit en start pas daarna de nieuwe app. Vergelijk de sensor-ID’s en de laatste meettijd. Controleer of je bestaande dashboard blijft werken. Laat de oude installatie gestopt staan totdat alles is gecontroleerd.

De nieuwe installatie heeft eigen opslag en leest de twee dagen opnieuw uit. Bestanden in de oude app worden niet gekopieerd. Ga bij problemen terug door de GitHub-app te stoppen, automatisch starten en watchdog daarvan uit te zetten en de lokale app weer te starten.

## Problemen oplossen

- **Geen grafiekpaar** — Controleer de woning, beide daggrafieken en de meter-ID. De modelcode is geen meter-ID.
- **Aanmelding niet bevestigd** — Test de aanmelding op hwenergy.app en herstart daarna de app. Extra interactieve verificatiestappen worden niet ondersteund.
- **Geen recent meetpaar** — Vergelijk de tijden in beide grafieken. Vaker pollen maakt de brongegevens niet actueler.
- **Not authorized** — Controleer de MQTT-inlognaam, het wachtwoord, de broker en de rechten. Controleer het Mosquitto-logboek.
- **Archief opslaan mislukt** — Controleer de vrije opslag en het logboek. Bewaar de appgegevens en maak een back-up voordat je iets herstelt.
- **Geen sensoren** — Controleer publiceren, de MQTT-integratie en de discovery-prefix. Wacht tot de eerste uitleesronde is voltooid.
- **Geen grafiek van gisteren** — Controleer de regels *Dagscan* voor beide metingen en de datum van gisteren. De datumknoppen of grafiekopmaak kunnen bij HomeWizard veranderen.
- **Custom element doesn't exist** — Controleer of ApexCharts Card is geladen. Vernieuw de pagina. Bij een lege kaart controleer je de werkelijke historie-ID en beide attributen.

## Privacy en ondersteuning

De app bewaart metingen lokaal. MQTT bewaart de laatste configuratie en historie als retained berichten. Home Assistant kan ontvangen gegevens langer bewaren. Houd logboeken, codes en back-ups privé. Plaats bij een probleem in [GitHub Issues](https://github.com/rtvisser88/hw_humtemp/issues) alleen de versie, de foutmelding en de stappen om het probleem te reproduceren. Verwijder eerst identificerende gegevens.

Onafhankelijk project onder de MIT-licentie. Controleer voor gebruik de voorwaarden van HomeWizard. De webinterface kan veranderen en de app garandeert geen volledige uitlezing.
