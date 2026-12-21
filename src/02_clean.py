"""Step 2: build data/processed/nodes.csv (one row per demand node, with its census population, its GeoNames point and the storm passes
near that point) and data/processed/passes.csv (one row per storm and node within 200 km).

data/processed/nodes.csv   node_id, name, kind, region, island_group, population_2024, lat, lon, match_method, geonameid, geonames_name,
                           passes_100km, passes_200km, mean_annual_passes_100km, typhoon_passes_100km
                           one row per PSA four-dot entry that has a coordinate (117 rows), in the order of PSA's table, node_id from 0.
                           The first eleven columns are Project 40's nodes.csv, built by its rules: name is PSA's label without the
                           leading dots, the footnote marker and a bracket at the end; kind is ncr_city, municipality, other, huc or
                           province; region from REGIONS; island_group from ISLAND_GROUP; lat, lon, geonameid and geonames_name from the
                           GeoNames row matched; match_method rule or manual.
                           passes_100km: passes with min_km <= 100; passes_200km: all passes; mean_annual_passes_100km: passes_100km / 45,
                           3 decimals; typhoon_passes_100km: passes within 100 km with wind_kt >= 64; 0 where a node has none.
data/processed/passes.csv  sid, season, name, node_id, node, closest_time, month, min_km, wind_kt
                           one row per storm and node where the storm's closest qualifying point came within 200 km of the node's point,
                           sorted by season, sid, node_id. A qualifying point: seasons 1980 to 2024, TRACK_TYPE main, LAT 0 to 30, LON
                           105 to 145, USA_WIND >= 34. min_km: haversine km rounded to 0.1 at once; the closest point per storm and
                           node, the earliest on a tie. month: of closest_time (UTC). wind_kt: USA_WIND at that point.

The match (Project 40): a city looks among GeoNames' ADM3 rows, anything else among the ADM2 rows, in the same region (GN_REGION),
for the same core_name(); exactly one hit is a match. The entries the rule cannot match must be exactly the rows of
data/manual_matches.csv (assert it); a crosswalk row with a geonameid gives the point (match_method manual); the entry whose row has no
geonameid is printed with its population and share, and left out. The passes (Project 41): the haversine between every qualifying
point and every node point as one numpy matrix. The full rules are in the build guide, Step 2. Complete core_name(), haversine_km()
and main(), and print the counts the guide's checkpoint lists.

Functions to look up: pd.read_csv(encoding="latin-1"), Series.str.lstrip, Series.str.extract, Series.str.replace(regex=True),
Series.where(...).ffill(), Series.map(dict), DataFrame.loc[mask, column] = value, re.sub, DataFrame.iterrows, zipfile.ZipFile(...).open,
pd.read_csv(sep="\t", header=None, names=COLS, dtype=str, keep_default_na=False, quoting=3), DataFrame.merge(on=..., how="left"),
DataFrame.insert, assert, pd.read_csv(skiprows=[1], usecols=..., keep_default_na=False, na_values=[" ", ""]), Series.between,
np.radians, np.sin, np.cos, np.arcsin, broadcasting with [:, None] and [None, :], ndarray.round, np.where, DataFrame.sort_values,
DataFrame.drop_duplicates, groupby(...).size, Series.fillna.
"""
import re
import zipfile

import numpy as np
import pandas as pd

RAW = "data/raw"
OUT = "data/processed"
CSV = "population_0191A6DTHP8.csv"
ZIP = "PH.zip"
TRACKS = "data/raw/ibtracs.WP.list.v04r01.csv.gz"
MANUAL = "data/manual_matches.csv"
COLS = ["geonameid", "name", "asciiname", "alternatenames", "latitude", "longitude", "feature_class", "feature_code", "country_code", "cc2",
        "admin1_code", "admin2_code", "admin3_code", "admin4_code", "population", "elevation", "dem", "timezone", "modification_date"]
TRACK_COLS = ["SID", "SEASON", "NAME", "ISO_TIME", "LAT", "LON", "TRACK_TYPE", "IFLAG", "USA_WIND"]
MARKER = r"\s+(\d+/?\*{0,2}|\*{1,2}|a)$"   # PSA's footnote markers at the end of a label: "1/", "4/*", "8**", "*", "**", "a"
REGIONS = {"National Capital Region (NCR)": "NCR", "Cordillera Administrative Region (CAR)": "CAR", "Region I (Ilocos Region)": "Region I",
           "Region II (Cagayan Valley)": "Region II", "Region III (Central Luzon)": "Region III", "Region IV-A (CALABARZON)": "Region IV-A",
           "MIMAROPA Region": "MIMAROPA", "Region V (Bicol Region)": "Region V", "Region VI (Western Visayas)": "Region VI",
           "Negros Island Region (NIR)": "NIR", "Region VII (Central Visayas)": "Region VII", "Region VIII (Eastern Visayas)": "Region VIII",
           "Region IX (Zamboanga Peninsula)": "Region IX", "Region X (Northern Mindanao)": "Region X", "Region XI (Davao Region)": "Region XI",
           "Region XII (SOCCSKSARGEN)": "Region XII", "Region XIII (Caraga)": "Region XIII",
           "Bangsamoro Autonomous Region In Muslim Mindanao (BARMM)": "BARMM"}
ISLAND_GROUP = {"NCR": "Luzon", "CAR": "Luzon", "Region I": "Luzon", "Region II": "Luzon", "Region III": "Luzon", "Region IV-A": "Luzon",
                "MIMAROPA": "Luzon", "Region V": "Luzon", "Region VI": "Visayas", "NIR": "Visayas", "Region VII": "Visayas", "Region VIII": "Visayas",
                "Region IX": "Mindanao", "Region X": "Mindanao", "Region XI": "Mindanao", "Region XII": "Mindanao", "Region XIII": "Mindanao", "BARMM": "Mindanao"}
GN_REGION = {"NCR": "NCR", "15": "CAR", "01": "Region I", "02": "Region II", "03": "Region III", "40": "Region IV-A", "41": "MIMAROPA",   # GeoNames admin1 code
             "05": "Region V", "06": "Region VI", "07": "Region VII", "08": "Region VIII", "09": "Region IX", "10": "Region X",          # to PSA region, read off
             "11": "Region XI", "12": "Region XII", "13": "Region XIII", "14": "BARMM"}                                                 # the 17 ADM1 names
BRACKET = r"\s*\(.*\)$"                          # a bracket at the end of a PSA label
FIRST, LAST = 1980, 2024                 # analysis seasons; 45 of them
SEASONS = LAST - FIRST + 1
TS_KT, TY_KT = 34, 64                    # tropical-storm and typhoon strength on USA_WIND (JTWC, 1-minute, knots)
NEAR_KM, FAR_KM = 100, 200               # the pass radius and the wider band
EARTH_KM = 6371.0


def core_name(name):
    """The part of a name both sources share: no bracket at the end, no "Province of " or "City of " in front, no " City" at the end, lower case."""
    s = re.sub(BRACKET, "", name)
    s = re.sub(r"^(Province of|City of) ", "", s)
    s = re.sub(r" City$", "", s)
    return s.lower()


def haversine_km(lat1, lon1, lat2, lon2):
    # Formula from https://en.wikipedia.org/wiki/Haversine_formula, with the Earth's radius in km. The inputs can be scalars or numpy arrays. We need this to get straight-line distances over the Earth's surface.
    # Convert degrees to radians, compute the haversine, return km.
    lat1, lon1, lat2, lon2 = np.radians(lat1), np.radians(lon1), np.radians(lat2), np.radians(lon2)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = (np.sin(dlat / 2) ** 2) + np.cos(lat1) * np.cos(lat2) * (np.sin(dlon / 2) ** 2)
    distance = 2 * EARTH_KM * np.arcsin(np.sqrt(a))
    return distance


def build_nodes():
    # Rule 1: read PSA, then split each label into level, text and footnote marker
    psa = pd.read_csv(f"{RAW}/{CSV}", encoding="latin-1")
    psa.columns = ["label", "population"]
    psa["dots"] = psa["label"].str.len() - psa["label"].str.lstrip(".").str.len()
    psa["text"] = psa["label"].str.lstrip(".")
    psa["marker"] = psa["text"].str.extract(MARKER)[0].fillna("")
    psa["text"] = psa["text"].str.replace(MARKER, "", regex=True).str.strip()
    
    # Rule 1, continued: each row's region, from the last two-dot row above it
    psa["region"] = psa["text"].where(psa["dots"] == 2).ffill().map(REGIONS)

    # Rule 2: the 118 four-dot entries, their name and whether each is a city
    e = psa[psa["dots"] == 4].copy()
    e["name"] = e["text"].str.replace(BRACKET, "", regex=True)
    e["is_city"] = (e["name"].str.startswith("City of ") | e["name"].str.endswith(" City"))
    
    # Rule 3: kind, set in order so each line can overwrite the one before; then the island group
    e["kind"] = "province"
    e.loc[e["is_city"], "kind"] = "huc"
    e.loc[e["marker"].str.contains(r"\*\*", regex=True), "kind"] = "other"
    e.loc[((e["region"] == "NCR") & e["is_city"]), "kind"] = "ncr_city"
    e.loc[((e["region"] == "NCR") & ~e["is_city"]), "kind"] = "municipality"
    e["island_group"] = e["region"].map(ISLAND_GROUP)

    # Rule 4: the core name used to match GeoNames
    e["core"] = e["name"].map(core_name)

    # Rule 5: GeoNames' ADM2 and ADM3 rows, each with its PSA region and core name
    with zipfile.ZipFile(f"{RAW}/{ZIP}") as z:
        with z.open("PH.txt") as places_file:
            g = pd.read_csv(places_file, sep="\t", header=None, names=COLS, dtype=str, keep_default_na=False, quoting=3)
    g = g[g["feature_code"].isin(["ADM2", "ADM3"])].copy()
    g["region"] = g["admin1_code"].map(GN_REGION)
    g["core"] = g["name"].map(core_name)

    # Rule 6: a city looks among the ADM3 rows, anything else among the ADM2 rows; exactly one hit in the same region is a match
    e["geonameid"] = ""
    e["match_method"] = ""
    for i, r in e.iterrows():
        level = "ADM3" if r["is_city"] else "ADM2"
        hits = g[(g["feature_code"] == level) & (g["region"] == r["region"]) & (g["core"] == r["core"])]
        if len(hits) == 1:
            e.loc[i, "geonameid"] = hits["geonameid"].iloc[0]
            e.loc[i, "match_method"] = "rule"

    # Rule 7: the crosswalk settles exactly the entries the rule left; each manual id must name the GeoNames row it says
    m = pd.read_csv(MANUAL, keep_default_na=False, dtype=str)
    unmatched_names = e.loc[e["match_method"] == "", "name"].tolist()
    assert sorted(unmatched_names) == sorted(m["psa_name"]), f"the rule leaves {sorted(unmatched_names)}, the crosswalk has {sorted(m['psa_name'])}"
    m = m[m["geonameid"] != ""].copy()
    gn_names = dict(zip(g["geonameid"], g["name"]))
    for i, r in m.iterrows():
        same = (e["name"] == r["psa_name"])
        assert gn_names.get(r["geonameid"]) == r["geonames_name"], f"{r['psa_name']} crosswalks to {r['geonames_name']}, but GeoNames has {gn_names.get(r['geonameid'])}"
        e.loc[same, "geonameid"] = r["geonameid"]
        e.loc[same, "match_method"] = "manual"

    # Rule 8: an entry still without an id is printed with its population and share, and left out
    total = e["population"].sum()
    for _, r in e[e["geonameid"] == ""].iterrows():
        print(f"{r['name']} ({r['region']}): {r['population']:,} people, {r['population']/total:.2%} share of the {total:,} in PSA's regions")

    # Rule 9: the 117 nodes, with GeoNames' name and point, in PSA's order
    points = g[["geonameid", "name", "latitude", "longitude"]].rename(columns={"name": "geonames_name"})
    n = e[e["geonameid"] != ""].merge(points, on="geonameid", how="left")
    n = n.rename(columns={"population": "population_2024", "latitude": "lat", "longitude": "lon"})
    n["lat"] = n["lat"].astype(float)
    n["lon"] = n["lon"].astype(float)
    n["geonameid"] = n["geonameid"].astype(int)
    n.insert(0, "node_id", range(len(n)))
    return n


def build_passes(n):
    pass


def main():
    # Build guide, Step 2: build_nodes(), build_passes(), the pass counts on each node (rule 13), write nodes.csv and passes.csv,
    # print the checkpoint counts.
    n = build_nodes()
    print(f"Number of nodes: {len(n)}")
    print(f"Count per kind:\n{n['kind'].value_counts().to_dict()}")
    print(f"Count per island group:\n{n['island_group'].value_counts().to_dict()}")
    print(f"Missing regions: {n['region'].isna().sum()}")
    print(f"Benguet's row:\n{n.loc[(n['name'] == 'Benguet'), ['name', 'region', 'kind', 'island_group', 'lat', 'lon', 'geonames_name']].to_string(index=False)}")
    print(f"Match methods:\n{n['match_method'].value_counts().to_dict()}")
    print(f"Population (2024) sum: {n['population_2024'].sum():,}")
    print(n[['node_id', 'name', 'kind', 'region', 'island_group', 'population_2024', 'lat', 'lon', 'match_method', 'geonameid', 'geonames_name']].head(1))


if __name__ == "__main__":
    main()
