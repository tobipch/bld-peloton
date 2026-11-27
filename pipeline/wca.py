"""Download the official WCA results export (v2, TSV) and extract one event."""
import csv
import io
import json
import os
import urllib.request
import zipfile

csv.field_size_limit(10**9)

RESULT_COLS = ["id", "competition_id", "round_type_id", "format_id", "pos", "person_id",
               "best", "average", "a1", "a2", "a3", "a4", "a5", "regional_single_record"]


def export_info(api_url):
    with urllib.request.urlopen(api_url, timeout=60) as r:
        return json.load(r)


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    tmp = path + ".part"
    with urllib.request.urlopen(url, timeout=600) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    os.replace(tmp, path)
    return path


def _rows(zf, table):
    with zf.open(f"WCA_export_{table}.tsv") as raw:
        rd = csv.reader(io.TextIOWrapper(raw, encoding="utf-8", newline=""),
                        delimiter="\t", quoting=csv.QUOTE_NONE)
        header = next(rd)
        for r in rd:
            yield dict(zip(header, r))


def _null(v):
    return None if v in ("NULL", "") else v


def _date(y, m, d):
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def load(zip_path, event, start_date):
    """Return dict with metadata, competitions, persons, results (incl. a1..a5),
    countries, round_types, formats. Only competitions ending >= start_date."""
    zf = zipfile.ZipFile(zip_path)
    meta = json.loads(zf.read("metadata.json"))

    comps = {}
    for r in _rows(zf, "competitions"):
        end = _date(r["end_year"], r["end_month"], r["end_day"])
        if end < start_date:
            continue
        comps[r["id"]] = {"id": r["id"], "name": r["name"], "country_id": r["country_id"],
                          "start_date": _date(r["year"], r["month"], r["day"]), "end_date": end}

    worlds = {r["competition_id"] for r in _rows(zf, "championships")
              if r["championship_type"] == "world"}
    results, worlds_results = {}, []
    for r in _rows(zf, "results"):
        if r["event_id"] != event:
            continue
        if r["competition_id"] in worlds:
            worlds_results.append({"competition_id": r["competition_id"], "person_id": r["person_id"],
                                   "round_type_id": r["round_type_id"], "best": int(r["best"])})
        if r["competition_id"] not in comps:
            continue
        rid = int(r["id"])
        results[rid] = {"id": rid, "competition_id": r["competition_id"],
                        "round_type_id": r["round_type_id"], "format_id": r["format_id"],
                        "pos": int(r["pos"]), "person_id": r["person_id"],
                        "best": int(r["best"]), "average": int(r["average"]),
                        "a1": None, "a2": None, "a3": None, "a4": None, "a5": None,
                        "regional_single_record": _null(r["regional_single_record"])}
    for r in _rows(zf, "result_attempts"):
        res = results.get(int(r["result_id"]))
        if res is not None:
            res["a" + r["attempt_number"]] = int(r["value"])

    used_comps = {r["competition_id"] for r in results.values()}
    comps = {k: v for k, v in comps.items() if k in used_comps}

    needed = {r["person_id"] for r in results.values()}
    persons = {}
    for r in _rows(zf, "persons"):
        if r["wca_id"] in needed and r["sub_id"] == "1":
            persons[r["wca_id"]] = {"wca_id": r["wca_id"], "name": r["name"],
                                    "country_id": r["country_id"], "gender": r["gender"]}

    pb_single = {r["person_id"]: int(r["best"]) for r in _rows(zf, "ranks_single")
                 if r["event_id"] == event}

    countries = [{"id": r["id"], "name": r["name"], "continent_id": r["continent_id"],
                  "iso2": r["iso2"]} for r in _rows(zf, "countries")]
    round_types = [{"id": r["id"], "name": r["name"], "final": int(r["final"]),
                    "rank": int(r["rank"])} for r in _rows(zf, "round_types")]
    formats = [{"id": r["id"], "name": r["name"], "sort_by": r["sort_by"],
                "expected_solve_count": int(r["expected_solve_count"])}
               for r in _rows(zf, "formats")]
    return {"meta": meta, "competitions": comps, "results": list(results.values()),
            "persons": persons, "worlds_results": worlds_results, "pb_single": pb_single, "countries": countries, "round_types": round_types,
            "formats": formats}
