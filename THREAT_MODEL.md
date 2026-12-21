# Beveiligingsgrenzen

| Onderdeel | Wat kan er misgaan? | Maatregel en resterende beperking |
|---|---|---|
| HomeWizard-login | Invoer op een onverwachte pagina | Controle op HTTPS en exacte host bij het invullen. De app vertrouwt scripts van de geladen website. Een beperking van alle netwerkbestemmingen is nog niet ingevoerd. |
| Chromium | Toegang tot appgegevens | Eigen Linux-gebruiker, beperkte omgevingsvariabelen, geen hostnetwerk. Browser en app delen wel een gebruiker. De Chromium-sandbox wordt niet afgedwongen. |
| Webinterface | Onbedoelde inzage in meetgegevens | Alleen Supervisor als bron, invoercontrole, scriptbeleid per antwoord en geen browsercache. De gebruiker vertrouwt de toegangsregeling van Home Assistant. |
| Archief | Beschadiging of onbedoeld delen | Beperkte bestandsrechten, SQLite-controle bij openen en transacties. De controle ontdekt niet iedere fout. Blijf back-ups maken. |
| MQTT | Onbevoegde lezers of onderschepping | Optionele TLS met certificaatcontrole. Geen stilzwijgende terugval na TLS-fouten. Een bestaande verbinding zonder TLS blijft onversleuteld. Beperk de rechten op de broker. |
| Softwareketen | Verouderde of gewijzigde componenten | Vastgelegde Actions, automatische scans en afhankelijkheidsupdates. Een lokale rebuild kan andere systeempakketten ophalen dan de testbuild. |
