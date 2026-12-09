"""KHDA Dubai private schools open data -> clean school, enrolment, rating and fee tables.

Source: https://web.khda.gov.ae/KHDA/media/KHDA/DubaiPrivateSchoolsOpenData.xlsx
One workbook: a wide 'Main information' sheet (one row per school, one column per
year) and 14 fee sheets whose headers change from year to year.
"""
import re
import time

import openpyxl
import pandas as pd
import requests

from common import (CONFIG, RAW, AS_OF, log_step, save, norm_name, similarity,
                    nearest_zone, read_json)

URL = "https://web.khda.gov.ae/KHDA/media/KHDA/DubaiPrivateSchoolsOpenData.xlsx"
XLSX = RAW / "khda" / "DubaiPrivateSchoolsOpenData.xlsx"
NORD_ANGLIA = {"Nord Anglia International School L.L.C",
               "Swiss International Scientific School FZ-LLC"}

LOCATION_FIXES = {"Muhaisanah": "Muhaisnah", "Jumeira ": "Jumeirah ", "Al Qouz": "Al Quoz",
                  "Nadd Al Shiba": "Nad Al Sheba", "Jabal Ali": "Jebel Ali",
                  "Al Khwaneej": "Al Khawaneej", "Dubai Land": "Dubailand"}
RATINGS = {"outstanding": "Outstanding", "very good": "Very good", "good": "Good",
           "acceptable": "Acceptable", "weak": "Weak", "very weak": "Very weak"}
RATING_SCORE = {"Outstanding": 6, "Very good": 5, "Good": 4, "Acceptable": 3, "Weak": 2, "Very weak": 1}


def fetch():
    """Try the live KHDA file; keep the stored snapshot if the site can't be reached."""
    t = time.time()
    try:
        r = requests.get(URL, timeout=30)
        r.raise_for_status()
        XLSX.write_bytes(r.content)
        log_step("KHDA open data", "download xlsx", 1, "live", t)
    except Exception as e:
        log_step("KHDA open data", "download xlsx", 1, "cached", t, "host not reachable from this run; used the Nov 2025 release saved on 9 Dec 2026")


def clean_location(s):
    s = str(s).strip().title()
    for a, b in LOCATION_FIXES.items():
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def curriculum_group(c):
    c = str(c)
    if any(n in c for n in ["Iranian", "Pakistani", "Philippine", "Japanese", "German", "Chinese", "Russian"]): return "Other"
    if "Indian" in c: return "Indian"
    if "Ministry" in c: return "UAE MoE"
    if "American" in c: return "US"
    if "UK" in c and ("IB" in c or "Baccalaureate" in c): return "UK + IB"
    if "UK" in c: return "UK"
    if "Baccalaureate" in c: return "IB"
    if "French" in c: return "French"
    return "Other"


def num(x):
    try:
        v = float(x)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def parse_main(wb, zones):
    ws = wb["Main information 2024-2025"]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(h).replace("\n", " ").strip() if h else "" for h in rows[1]]
    data = [r for r in rows[2:] if r[1]]
    schools, enrol, ratings = [], [], []
    for r in data:
        sid = f"S{int(r[0]):03d}"
        lat, lng = num(r[5]), num(r[6])
        schools.append({
            "school_id": sid, "school_name": str(r[1]).strip(), "location_raw": r[3],
            "location": clean_location(r[3]), "lat_raw": lat, "lng_raw": lng,
            "curriculum_raw": r[7], "curriculum_group": curriculum_group(r[7]),
            "grades": r[13], "year_established": num(re.sub(r"\D", "", str(r[14]))[:4] or None),
            "website": r[10],
        })
        for j, h in enumerate(hdr):
            if "Enrol" in h:
                enrol.append({"school_id": sid, "col": h, "students": num(r[j])})
            if "Rating" in h:
                val = RATINGS.get(str(r[j]).strip().lower())
                ratings.append({"school_id": sid, "col": h, "rating": val})
    sch = pd.DataFrame(schools)

    # Coordinates: keep points inside Dubai's bounding box, else use the median of
    # other schools in the same location (logged as a data-quality fix).
    inside = lambda la, lo: la.between(24.7, 25.4) & lo.between(54.9, 56.2)
    ok = inside(sch.lat_raw, sch.lng_raw)
    swapped = ~ok & inside(sch.lng_raw, sch.lat_raw)          # latitude and longitude typed the wrong way round
    med = sch[ok].groupby("location")[["lat_raw", "lng_raw"]].median()
    sch["coord_fix"] = "none"
    sch.loc[swapped, "coord_fix"] = "swapped lat/lng"
    sch.loc[~ok & ~swapped, "coord_fix"] = "filled from location median"
    sch["coord_fixed"] = sch.coord_fix != "none"
    sch["lat"] = sch.lat_raw.where(ok, sch.lng_raw.where(swapped, sch.location.map(med.lat_raw)))
    sch["lng"] = sch.lng_raw.where(ok, sch.lat_raw.where(swapped, sch.location.map(med.lng_raw)))
    zz = sch.apply(lambda s: nearest_zone(s.lat, s.lng, zones) if pd.notna(s.lat) else ("Z99", None), axis=1)
    sch["zone_id"] = [z[0] for z in zz]
    sch["km_to_zone_centre"] = [z[1] for z in zz]
    sch.loc[sch.km_to_zone_centre.fillna(99) > 15, "zone_id"] = "Z99"   # e.g. Hatta

    # Enrolment: one value per school-year. 2020/21 and 2021/22 have several terms;
    # the last term reported stands for the year.
    e = pd.DataFrame(enrol)
    e["academic_year"] = e.col.str.extract(r"(\d{4}/\d{2})")
    e["term_order"] = e.col.map(lambda c: 3 if "Summer" in c else 2 if "Spring" in c else 1 if "Autumn" in c else 0)
    e = (e.dropna(subset=["students"]).sort_values("term_order")
         .groupby(["school_id", "academic_year"], as_index=False).last())
    e = e[["school_id", "academic_year", "students"]]

    r = pd.DataFrame(ratings)
    r["academic_year"] = r.col.str.extract(r"(\d{4}/\d{2})")[0].fillna("latest")
    r = r.dropna(subset=["rating"])[["school_id", "academic_year", "rating"]]
    r["rating_score"] = r.rating.map(RATING_SCORE)
    latest = r[r.academic_year == "latest"].set_index("school_id").rating
    sch["latest_rating"] = sch.school_id.map(latest).fillna("Not yet rated")
    sch["nord_anglia"] = sch.school_name.isin(NORD_ANGLIA)
    return sch, e, r


def parse_fees(wb, sch):
    """Average, entry and top-grade fee per school per year, matched to school_id."""
    names = dict(zip(sch.school_id, sch.school_name))
    by_norm = {norm_name(n): i for i, n in names.items()}
    ov = pd.read_csv(CONFIG / "fee_name_overrides.csv")
    overrides = dict(zip(ov.fee_sheet_name, ov.school_id))
    out, unmatched = [], []
    for sheet in wb.sheetnames[1:]:
        year = sheet.replace("Fees ", "")
        ay = f"{year[:4]}/{year[7:9]}"
        rows = list(wb[sheet].iter_rows(values_only=True))
        hdr = [str(h or "") for h in rows[1]]
        # headers differ every year ('KG 1', ' Fees KG1/ FS2', 'Year 2\nGrade 1' ...):
        # keep any column that names a grade, drop averages and comments
        grade_cols = [j for j in range(2, len(hdr))
                      if re.search(r"KG|GRADE|G\d|YEAR|FS|PRE|Y\d", hdr[j], re.I)
                      and not re.search(r"verage|omment|Total", hdr[j])]
        for row in rows[2:]:
            name = row[1]
            if not isinstance(name, str) or not name.strip():
                continue
            fees = [num(row[j]) for j in grade_cols if j < len(row)]
            fees = [f for f in fees if f and f > 1000]
            if not fees:
                continue
            # match: exact name, then normalised name, then fuzzy (>= 0.86)
            sid, how = None, None
            if name.strip() in overrides:
                sid, how = overrides[name.strip()], "override"
            elif name.strip() in names.values():
                sid, how = next(i for i, n in names.items() if n == name.strip()), "exact"
            elif norm_name(name) in by_norm:
                sid, how = by_norm[norm_name(name)], "normalised"
            else:
                best = max(names.items(), key=lambda kv: similarity(name, kv[1]))
                if similarity(name, best[1]) >= 0.86:
                    sid, how = best[0], "fuzzy"
            if sid is None and ay == "2024/25" and isinstance(row[0], (int, float)):
                # the 2024-25 fee sheet shares row numbers with the main sheet
                cand = f"S{int(row[0]):03d}"
                if cand in names and similarity(name, names[cand]) >= 0.5:
                    sid, how = cand, "row number"
            if sid is None:
                unmatched.append({"academic_year": ay, "fee_sheet_name": name.strip()})
                continue
            out.append({"school_id": sid, "academic_year": ay, "fee_avg": round(sum(fees) / len(fees)),
                        "fee_entry": fees[0], "fee_top": max(fees), "grades_priced": len(fees), "match": how})
    f = pd.DataFrame(out).drop_duplicates(["school_id", "academic_year"])
    return f, pd.DataFrame(unmatched)


def fee_band(x):
    if pd.isna(x): return "Not published"
    if x < 30000: return "Value (<30k)"
    if x < 55000: return "Mid (30-55k)"
    if x < 80000: return "Premium (55-80k)"
    return "Top-tier (80k+)"


def run():
    fetch()
    t = time.time()
    zones = pd.read_csv(CONFIG / "zones.csv")
    wb = openpyxl.load_workbook(XLSX, read_only=True, data_only=True)
    sch, enrol, rating = parse_main(wb, zones)
    fees, unmatched = parse_fees(wb, sch)
    f25 = fees[fees.academic_year == "2024/25"].set_index("school_id")
    sch["fee_avg_2425"] = sch.school_id.map(f25.fee_avg)
    sch["fee_entry_2425"] = sch.school_id.map(f25.fee_entry)
    sch["fee_top_2425"] = sch.school_id.map(f25.fee_top)
    sch["fee_band"] = sch.fee_avg_2425.map(fee_band)
    sch["premium"] = sch.fee_avg_2425 >= 55000
    save(sch, "dim_school")
    save(enrol, "fact_enrolment")
    save(rating, "fact_rating")
    save(fees, "fact_fee")
    save(unmatched, "qc_fee_unmatched")
    log_step("KHDA open data", "parse schools", len(sch), "file", t,
             f"{int(sch.coord_fixed.sum())} coordinates repaired")
    log_step("KHDA open data", "parse enrolment (wide to long)", len(enrol), "file", t)
    log_step("KHDA open data", "parse ratings", len(rating), "file", t)
    log_step("KHDA open data", "parse 14 fee sheets", len(fees), "file", t,
             f"{len(unmatched)} fee rows unmatched to a current school")
    return sch


if __name__ == "__main__":
    run()
