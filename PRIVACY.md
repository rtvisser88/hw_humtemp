# Privacy van Climate Bridge

De app leest via Chromium de grafieken van het geconfigureerde account op HomeWizard Energy Web. De website kan diensten van derden gebruiken. De app bevat geen eigen telemetrie of centrale opslag bij de ontwikkelaar.

Home Assistant bewaart de appinstellingen, waaronder inloggegevens. Een wachtwoordveld maskeert invoer op het scherm. Behandel appgegevens en back-ups als vertrouwelijk. De browser gebruikt een tijdelijke sessie. De app bewaart metingen en tijdstippen per meter in de lokale appopslag. Het SQLite-archief heeft geen automatische vervaldatum en geen aparte databaseversleuteling.

De webinterface is toegankelijk via Home Assistant Ingress. Wie de app mag openen kan de getoonde meters en CSV-export bekijken. De app geeft geen afzonderlijke rechten per meter. De export bevat tijdstippen en klimaatmetingen. Bewaar downloads op een vertrouwd apparaat.

Bij ingeschakelde MQTT-publicatie ontvangt de ingestelde broker apparaatnamen, identificatie, meetgegevens en de daghistorie van gisteren en vandaag. Bepaalde berichten blijven op de broker bewaard. Home Assistant kan ontvangen waarden langer opslaan. Gebruik een eigen MQTT-account met beperkte rechten en gebruik TLS voor verbindingen buiten het interne netwerk.

De standaardlogboeken gebruiken meternummers die per start kunnen veranderen. Ze vermelden onder meer scandatum, meetpuntaantallen en foutsoort. Ook oude logboeken kunnen nog namen, meetwaarden en identificatie bevatten. Controleer ze voordat je iets deelt.

Verwijdering van de app wist niet vanzelf kopieën bij HomeWizard, op de broker, in Home Assistant, in downloads of back-ups. Beheer die afzonderlijk.

Ruimte-instellingen staan in de appconfiguratie. Berekende waarden kunnen informatie over de ruimte en het gekozen vochtigheidsdoel prijsgeven via Ingress, uitgebreide CSV en MQTT. De app slaat per meter lokaal bij welke extra sensoren zijn gepubliceerd om vervallen discovery-berichten te verwijderen. De berekeningen gebruiken geen extra externe dienst.
