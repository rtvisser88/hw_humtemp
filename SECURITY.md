# Beveiliging melden

Deel geen wachtwoorden, cookies, tokens, overstapcodes, back-ups, apparaat-ID’s of privélogboeken in een issue, pull request of schermafbeelding.

Open het tabblad **Security** in GitHub en kies **Report a vulnerability** als die optie beschikbaar is. Ontbreekt de knop, vraag de beheerder in een openbaar issue om een privékanaal. Geef daarbij alleen de appversie en een contactverzoek.

Beschrijf via het privékanaal de versie, de verwachte werking en wat er anders ging. Gebruik fictieve gegevens. Bij gedeelde inloggegevens wijzig je de betreffende wachtwoorden en trek je eventuele sessies in waar mogelijk.

## Voor vrijgave

- Controleer de tests, de upgrade en het herstel met een back-up. Test op een afgeschermde Home Assistant-installatie met dezelfde architectuur als het doelapparaat.
- Beoordeel meldingen van CodeQL, Bandit, Gitleaks en Trivy. Blokkeer vrijgave bij openstaande hoge of kritieke bevindingen totdat de oplossing of een onderbouwde risicobeoordeling is vastgelegd.
- Branchbescherming, private meldingen en eventuele verplichte controles worden in de repository-instellingen beheerd. Een geslaagde workflow is geen garantie tegen datalekken.
