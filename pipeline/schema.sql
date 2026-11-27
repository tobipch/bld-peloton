CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS countries (id TEXT PRIMARY KEY, name TEXT, continent_id TEXT, iso2 TEXT);
CREATE TABLE IF NOT EXISTS round_types (id TEXT PRIMARY KEY, name TEXT, final INTEGER, rank INTEGER);
CREATE TABLE IF NOT EXISTS formats (id TEXT PRIMARY KEY, name TEXT, sort_by TEXT, expected_solve_count INTEGER);
CREATE TABLE IF NOT EXISTS persons (wca_id TEXT PRIMARY KEY, name TEXT, country_id TEXT, gender TEXT);
CREATE TABLE IF NOT EXISTS competitions (id TEXT PRIMARY KEY, name TEXT, country_id TEXT, start_date TEXT, end_date TEXT, fp TEXT);
CREATE TABLE IF NOT EXISTS results (
  id INTEGER PRIMARY KEY,
  competition_id TEXT, round_type_id TEXT, format_id TEXT, pos INTEGER, person_id TEXT,
  best INTEGER, average INTEGER,
  a1 INTEGER, a2 INTEGER, a3 INTEGER, a4 INTEGER, a5 INTEGER,
  regional_single_record TEXT);
CREATE INDEX IF NOT EXISTS results_person ON results(person_id);
CREATE VIEW IF NOT EXISTS attempts AS
  SELECT r.id AS result_id, n.k AS attempt_number,
         CASE n.k WHEN 1 THEN r.a1 WHEN 2 THEN r.a2 WHEN 3 THEN r.a3 WHEN 4 THEN r.a4 ELSE r.a5 END AS value,
         r.person_id, r.competition_id, r.round_type_id, c.end_date
  FROM results r
  JOIN (SELECT 1 AS k UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 UNION ALL SELECT 5) n
  JOIN competitions c ON c.id = r.competition_id
  WHERE (CASE n.k WHEN 1 THEN r.a1 WHEN 2 THEN r.a2 WHEN 3 THEN r.a3 WHEN 4 THEN r.a4 ELSE r.a5 END) IS NOT NULL
    AND (CASE n.k WHEN 1 THEN r.a1 WHEN 2 THEN r.a2 WHEN 3 THEN r.a3 WHEN 4 THEN r.a4 ELSE r.a5 END) <> 0;
CREATE TABLE IF NOT EXISTS ranking_snapshots (
  snapshot_date TEXT, person_id TEXT, rank INTEGER, metric INTEGER, p_dnf REAL,
  n_attempts INTEGER, success_rate REAL, best INTEGER, mean_best5 INTEGER,
  median_success INTEGER, last_date TEXT,
  PRIMARY KEY (snapshot_date, person_id));
CREATE TABLE IF NOT EXISTS final_chance (
  snapshot_date TEXT, person_id TEXT, p_r2 REAL, p_final REAL, seed INTEGER,
  PRIMARY KEY (snapshot_date, person_id));
CREATE TABLE IF NOT EXISTS sim_runs (
  snapshot_date TEXT PRIMARY KEY, competition_id TEXT, field_size INTEGER, n_sims INTEGER,
  r1_advance INTEGER, r2_advance INTEGER,
  cut_r1_p10 INTEGER, cut_r1_p50 INTEGER, cut_r1_p90 INTEGER,
  cut_r2_p10 INTEGER, cut_r2_p50 INTEGER, cut_r2_p90 INTEGER, note TEXT)
