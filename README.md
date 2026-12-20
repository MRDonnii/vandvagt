![Vandvagt logo](assets/logo.png)

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=for-the-badge)](https://hacs.xyz/)
[![CI](https://img.shields.io/github/actions/workflow/status/MRDonnii/vandvagt/ci.yml?branch=main&style=for-the-badge&label=CI)](https://github.com/MRDonnii/vandvagt/actions/workflows/ci.yml)
[![GitHub Release](https://img.shields.io/github/v/release/MRDonnii/vandvagt?include_prereleases&style=for-the-badge)](https://github.com/MRDonnii/vandvagt/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-Integration-18BCF2.svg?style=for-the-badge&logo=home-assistant&logoColor=white)](https://www.home-assistant.io/)

# Vandvagt

**Vandvagt** er en dansk Home Assistant-integration (HACS), der beskytter boligen mod vandskader og skjult spild ved at kombinere fysiske lækagesensorer, vandmåler/flow-analyse, natforbrug, ude-overvågning og valgfri automatisk lukning af hovedvandventilen.

---

## Hvad gør den & hvad bruges den til?

En lille skjult utæthed eller et løbende toilet kan koste tusindvis af kroner om året — og en sprunget slange mens ingen er hjemme kan ødelægge et helt hus på under en time.

- **Øjeblikkelig lækagebeskyttelse:** Reagerer med det samme på fysiske lækagesensorer — også selvom flow-overvågningen midlertidigt er sat på pause (fx ved havevanding).
- **Opdager dryp og løbende toiletter:** Analyserer dit natvindue og slår alarm, hvis vandet aldrig holder en sammenhængende pause.
- **Smart ude-beskyttelse uden falske alarmer:** Kender forskel på en tændt opvaskemaskine/vaskemaskine og uventet vandforbrug når huset er tomt — og kan lukke en motoriseret hovedvandventil automatisk.
- **Hvem er den til?** Husejere og sommerhusejere med vandmåler-aflæsning og/eller lækagesensorer, der vil have ro i maven døgnet rundt.

## Tilhørende dashboard-kort

Integrationen har sit eget skræddersyede Lovelace-kort i kortpakken **[MRDonnii/ha-smart-home-cards](https://github.com/MRDonnii/ha-smart-home-cards)** (installeres nemt via HACS):

- **Dedikeret kort:** `custom:ha-vandvagt-card` — viser live-status, nøgletal og hurtige betjeningsknapper i et gennemført, mobilvenligt design.
- **Samlet hus-overblik (`custom:ha-hus-helbred-card`):** Indgår også som en del af det samlede sundheds- og driftsoverblik i `ha-smart-home-cards`, så du kan se husets tilstand på ét kort.

---

## Funktioner

- **Fysiske lækagesensorer:** Overvåger vilkårligt antal `binary_sensor`-lækagesensorer og udløser øjeblikkelig kritisk alarm – også når flow-overvågningen er sat på pause.
- **Filtreret vandmåler & spike-beskyttelse:** Understøtter både kumulative målere (`m³` eller `L`) og direkte flow-sensorer (`L/min`, `L/h`, `m³/h`). Afviser automatisk ugyldige 0-aflæsninger, mindre målerfald og urealistiske spring.
- **Kontinuerligt vandflow:** Måler hvor længe vandet har løbet uafbrudt og alarmerer ved overskridelse af konfigureret varighed eller time-/dagsforbrug.
- **Natforbrug & dryp-detektion:** Analyserer forbruget i dit konfigurerede natvindue (fx `00:00–06:00` eller `23:00–06:00`) og opdager dryppende haner eller løbende toiletter, hvis der aldrig er en sammenhængende pause uden forbrug.
- **Forbrug mens ingen er hjemme:** Valgfri tilknytning til fx `zone.home` og effekt-sensorer på vaske-/opvaskemaskine, så hvidevarers normale forbrug ikke giver falske alarmer.
- **Automatisk lukning af hovedvandventil:** Valgfri `valve`- eller `switch`-entity som kan lukkes automatisk ved kritisk lækage (styres med en dedikeret kontakt i Home Assistant).
- **Pause / havevanding-tilstand:** Midlertidig snooze af flow- og forbrugsalarmer ved fx havevanding eller opfyldning af pool – udløber automatisk.
- **Eskalerende notifikationer:** Sender advarsler og kritiske push-notifikationer samt vedvarende beskeder i Home Assistant, med automatisk eskalering hvis alarmen ikke nulstilles, og automatisk oprydning når alt er normalt igen.

---

## Installation via HACS

1. Åbn **HACS** i Home Assistant.
2. Klik på menuen øverst til højre (`⋮`) og vælg **Tilpassede arkiver (Custom repositories)**.
3. Indtast URL'en:
   ```text
   https://github.com/MRDonnii/vandvagt
   ```
4. Vælg kategori **Integration** og klik **Tilføj**.
5. Find **Vandvagt** i HACS, klik **Download**, og genstart Home Assistant.

---

## Opsætning

1. Gå til **Indstillinger → Enheder og tjenester → Tilføj integration**.
2. Søg efter **Vandvagt** og gennemgå de 3 trin:
   - **Trin 1 – Sensorer og ventil:** Vælg mindst én vandmåler, flow-sensor eller lækagesensor. Tilføj evt. hovedvandventil (`valve`/`switch`), tilstedeværelses-entity (`zone.home`) og hvidevare-effektsensorer.
   - **Trin 2 – Grænseværdier og natvindue:** Justér natvindue, maks. liter/time, maks. sammenhængende flow-minutter, natforbrug, natpause og dagsforbrug.
   - **Trin 3 – Notifikationer og pause:** Angiv notifikationstjenester (fx `notify.mobile_app_phone`), eskaleringsinterval og standard pause-varighed.
3. Alle indstillinger kan når som helst ændres via **Konfigurér** på integrationen.

---

## Entiteter

Alle entiteter samles under enheden **Vandvagt**:

| Platform | Entity-ID | Beskrivelse |
| --- | --- | --- |
| `binary_sensor` | `binary_sensor.vandvagt_leak` | Aktiv vandlækage (lækagesensor eller kritisk stor lækage) |
| `binary_sensor` | `binary_sensor.vandvagt_abnormal_flow` | Unormalt flow, time-/dagsgrænse eller forbrug mens ingen er hjemme |
| `binary_sensor` | `binary_sensor.vandvagt_night_usage` | Unormalt natforbrug eller dryp-mistanke |
| `sensor` | `sensor.vandvagt_status` | Samlet status (`ok`, `paused`, `warning`, `leak`, `valve_closed`) med årsag i attributter |
| `sensor` | `sensor.vandvagt_continuous_flow` | Kontinuerlig flow-varighed i minutter |
| `sensor` | `sensor.vandvagt_night_usage` | Natforbrug i liter (attributter: `longest_pause_min`, `drip_suspected`, `night_window`) |
| `sensor` | `sensor.vandvagt_estimated_leak_rate` | Estimeret flow-/lækagerate i `L/h` (attributter: `liters_last_hour`, `daily_liters`, `away_liters`) |
| `switch` | `switch.vandvagt_auto_shutoff` | Slå automatisk lukning af hovedvandventil til/fra |
| `switch` | `switch.vandvagt_pause` | Sæt flow- og forbrugsalarmer midlertidigt på pause (havevanding / pool) |
| `button` | `button.vandvagt_reset_alarm` | Nulstil aktiv alarm, eskalering og notifikationer |

---

## Tjenester (Services)

- `vandvagt.reset_alarm` – Nulstiller aktiv alarm og rydder notifikationer.
- `vandvagt.pause` – Starter pause med valgfri `duration_minutes` (1–1440) og `reason`.
- `vandvagt.resume` – Afslutter aktiv pause med det samme.
- `vandvagt.close_valve` – Lukker den konfigurerede hovedvandventil manuelt.

### Eksempel på pause-kald

```yaml
action: vandvagt.pause
data:
  duration_minutes: 120
  reason: Pool-opfyldning
```

---

## Licens

Udgivet under [MIT-licensen](LICENSE).
