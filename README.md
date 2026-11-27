# BLD Peloton

Rivalen-Radar fuer 3x3 Blindfolded (`333bf`): woechentliches Form-Ranking, Auf- und Absteiger und die
Chance von `2014PETE03` auf das 3BLD-Finale an den World Championships 2027 (WC2027).

- Datenquelle: ausschliesslich der offizielle [WCA Results Export](https://www.worldcubeassociation.org/export/results), Format v2 (TSV).
- Datenbank: Cloudflare D1 `bld-peloton` (persoenlicher Account `d1ee0404...`).
- Seite: Cloudflare Pages `bld-peloton` (https://bld-peloton.pages.dev).
- Laeuft komplett in GitHub Actions. Lokal muss nichts installiert werden.

## Pipeline

`.github/workflows/weekly.yml` hat drei Ausloeser:

| Ausloeser | Was passiert |
|---|---|
| Montag 04:23 UTC | voller Lauf |
| taeglich 03:41 UTC | nur wenn der Initial-Load noch nicht fertig ist, sonst sofort beendet |
| manuell (Actions, `weekly`, Run workflow) | voller Lauf |

Ein voller Lauf (`pipeline/run.py`):

1. **Sync** (`sync.py`): Er liest Exportdatum und URL aus `api/v0/export/public` und bricht ab, wenn
   sich die Major-Version des Exports aendert. Dann laedt er das ZIP (rund 390 MB) und filtert auf
   `333bf` sowie auf Competitions ab `START_DATE`. Die Attempts aus `result_attempts` landen als
   Spalten `a1..a5` direkt in `results`.

   Jede Competition traegt einen Fingerprint. Nur neue oder geaenderte Competitions werden
   geschrieben, die aeltesten zuerst, bis `WRITE_BUDGET` (80k Zeilen) erreicht ist. Der Rest folgt
   im naechsten Lauf, weil D1 Free nur 100k geschriebene Zeilen pro Tag erlaubt. Der Initial-Load
   ab 2024 braucht deshalb etwa 2-3 Tage, danach sind es wenige tausend Zeilen pro Woche.
2. **Form-Ranking** (`model.py`): Das Ranking wird als Snapshot mit Datum in `ranking_snapshots`
   gespeichert. Beim allerersten Lauf werden zusaetzlich 8 Wochen rueckwirkend berechnet.
3. **Worlds-Simulation** (`worlds.py`): Sie liest Runden, Advancement und das Feld (akzeptierte
   333bf-Registrierungen) aus der oeffentlichen WCIF von WC2027 und simuliert 20'000 Turniere.
   Die Ergebnisse gehen nach `final_chance` und `sim_runs`.
4. **Backtest** auf WC2025 und **frueheren Worlds** (Cuts), dann `site/data/*.json`.
5. **Deploy** von `site/` auf Cloudflare Pages.

Alle Parameter stehen in `pipeline/config.py`: Fenster, Halbwertszeit, Mindest-Attempts, Zeitlimit,
`START_DATE` und Budget.

### Modell

- **Attempts:** Gezaehlt werden alle Attempts der letzten 365 Tage, Stichtag ist das Enddatum der
  Competition. DNS und "kein Resultat" (`0`) zaehlen nicht.
- **Gewichtung:** `0.5 ** (Alter / 180 Tage)`.
- **Kennzahl:** Median des simulierten besten von 5 Attempts. Pro Attempt wird aus der gewichteten
  eigenen Verteilung gezogen (DNF inklusive), mit leichter Glaettung (log-normal, sigma 0.04) und
  2:00-Zeitlimit. Den Median statt des Mittelwerts nehme ich, weil ein Bo5 auch DNF sein kann.
- **Mindestanzahl:** 15 Attempts im Fenster, sonst kommt die Person nicht ins Ranking.
- **Worlds:** Jede Runde ist ein Best of k mit dem Zeitlimit aus der WCIF. Weiter kommen die Top N,
  hoechstens 75% der Runde (Reglement 9p1) und nur mit erfolgreichem Resultat. Wer weniger als 15
  Attempts hat, bekommt eine Verteilung, die mit den 10 Personen mit dem aehnlichsten Bestwert
  gemischt ist.
- **Grenzen des Modells:**
  - Das Feld sind die Registrierten. No-shows werden nicht modelliert; an WC2025 waren 422
    registriert und 367 traten an.
  - Kumulative Zeitlimits werden wie Limits pro Attempt behandelt.
  - Die rueckwirkenden Snapshots nutzen das heutige Feld.

## Setup (einmalig)

1. Cloudflare-Token: Profil, API Tokens, Create Custom Token.
   - Permissions: `Account | D1 | Edit` und `Account | Cloudflare Pages | Edit`
   - Account Resources: nur der persoenliche Account
2. GitHub, Settings, Secrets and variables, Actions:
   - `CLOUDFLARE_API_TOKEN`: das Token aus Schritt 1
   - `CLOUDFLARE_ACCOUNT_ID`: `d1ee04046008842c5762ee2669d3b3d6`
3. Den Workflow `weekly` einmal manuell starten. Die D1-Datenbank und das Pages-Projekt werden
   dabei automatisch angelegt.

Sicherheitsnetz: Die Pipeline bricht ab, wenn `CLOUDFLARE_ACCOUNT_ID` nicht dem `ACCOUNT_ID` in
`config.py` entspricht.

## D1 direkt abfragen

- **Cloudflare-Dashboard:** Storage & Databases, D1, `bld-peloton`, Console.
- **Claude-Chat** mit Cloudflare-Connector: z.B. "Frage die D1-Datenbank bld-peloton im Account
  Pixelwizard23 ab: ...". Der Connector hat Zugriff auf zwei Accounts, deshalb den Account immer
  nennen.
- **Free-Limit:** 5 Mio gelesene Zeilen pro Tag. Ein Full Scan ueber `results` liest rund 80k Zeilen.

### Tabellen

| Tabelle | Inhalt |
|---|---|
| `results` | ein Resultat pro Person und Runde: `best`, `average`, `a1..a5` (Hundertstel, -1 = DNF, -2 = DNS, 0 / NULL = kein Attempt), `round_type_id`, `format_id` |
| `attempts` (View) | ein Attempt pro Zeile, mit `person_id` und `end_date` |
| `persons` | Personen mit 333bf-Resultaten |
| `competitions` | Competitions mit Land, `start_date` und `end_date` |
| `countries`, `round_types`, `formats` | Nachschlagetabellen |
| `ranking_snapshots` | Form-Ranking pro Snapshot-Datum |
| `final_chance` | Chance auf R2 und Finale pro Person und Snapshot |
| `sim_runs` | Feldgroesse und geschaetzte Cuts pro Snapshot |
| `meta` | Exportdatum, ausstehende Competitions |

### Beispiel-Queries

Meine letzten 10 Resultate mit allen Attempts:

```sql
SELECT c.end_date, r.competition_id, r.round_type_id, r.best, r.a1, r.a2, r.a3, r.a4, r.a5
FROM results r JOIN competitions c ON c.id = r.competition_id
WHERE r.person_id = '2014PETE03'
ORDER BY c.end_date DESC LIMIT 10;
```

Aktuelles Form-Ranking, Top 20:

```sql
SELECT s.rank, p.name, p.country_id, s.metric / 100.0 AS bo5_expected,
       s.success_rate, s.best / 100.0 AS best
FROM ranking_snapshots s JOIN persons p ON p.wca_id = s.person_id
WHERE s.snapshot_date = (SELECT MAX(snapshot_date) FROM ranking_snapshots)
ORDER BY s.rank LIMIT 20;
```

Mein Verlauf: Rang, Finalchance und geschaetzter Final-Cut:

```sql
SELECT s.snapshot_date, s.rank, s.metric, f.p_r2, f.p_final, r.cut_r2_p50
FROM ranking_snapshots s
LEFT JOIN final_chance f USING (snapshot_date, person_id)
LEFT JOIN sim_runs r USING (snapshot_date)
WHERE s.person_id = '2014PETE03'
ORDER BY s.snapshot_date;
```

Schweizer Blinde der letzten 12 Monate nach bestem Single, mit Erfolgsquote:

```sql
SELECT p.name, COUNT(*) AS attempts, ROUND(AVG(a.value > 0), 3) AS success_rate,
       MIN(CASE WHEN a.value > 0 THEN a.value END) / 100.0 AS best
FROM attempts a JOIN persons p ON p.wca_id = a.person_id
WHERE a.end_date >= date('now', '-12 months') AND a.value <> -2
  AND p.country_id = 'Switzerland'
GROUP BY p.wca_id HAVING attempts >= 10
ORDER BY best IS NULL, best LIMIT 10;
```

## Seite erweitern

Eine neue Statistik braucht zwei Schritte:

1. In `pipeline/run.py` per `dump("name.json", ...)` eine JSON-Datei schreiben.
2. In `site/app.js` einen Eintrag in `SECTIONS` ergaenzen: `{id, title, files: ["name"], render(d)}`.

## Lizenz der Daten

This information is based on competition results owned and maintained by the World Cube Association,
published at https://worldcubeassociation.org/results as of the export date shown on the page.
