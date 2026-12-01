"""Step 1: profile the three sources: PSA's 2024 census table (the CSV and the PX file), GeoNames' Philippines extract and the IBTrACS
Western North Pacific track file.

Print: every file in data/raw/ with its size in bytes.
For PSA: whether the CSV's bytes decode as UTF-8 (they do not: show the byte that fails and read the file as Latin-1); rows, columns
and column names; each row's level from its leading dots (0 the country, 2 a region, 4 a province or city) and the count of each; the
footnote markers at the end of the labels (MARKER) and their counts; the national total, the sum of the regions and the difference, and
the sum of the four-dot entries; the three smallest and three largest entries; from the PX file, SOURCE and LAST-UPDATED.
For GeoNames: the files inside the zip with sizes and dates; the rows and columns of PH.txt (no header row: COLS are the names in
GeoNames' readme); the counts of ADM1, ADM2 and ADM3 rows; the latest modification date.
For IBTrACS: the number of columns and the units row (the file's second line) for SEASON, LAT, LON, USA_WIND and TOKYO_WIND; rows,
storms (SID) and the first and last season; the track types (rows); storms by season and track type for 2024 to 2026; for seasons 1980
to 2024 and main tracks, rows and storms, then inside the box 0 to 30N and 105 to 145E; the share of those points with a USA_WIND and
with a TOKYO_WIND; the points at 34 kt or more on USA_WIND, their storms and how many are interpolated (IFLAG's first character P);
those points by month (UTC); the first rows of the box.

Answer the data quality notes in data/README.md from what you see.

Functions to look up: os.listdir, os.path.getsize, bytes.decode, UnicodeDecodeError (err.start), pd.read_csv(encoding="latin-1"),
Series.str.len, Series.str.lstrip, Series.str.extract, re.search, zipfile.ZipFile(...).infolist and .open,
pd.read_csv(sep="\t", header=None, names=COLS, dtype=str, keep_default_na=False, quoting=3), pd.read_csv(nrows=1),
pd.read_csv(skiprows=[1], usecols=..., keep_default_na=False, na_values=[" ", ""], low_memory=False), Series.between,
Series.nunique, groupby(...)["SID"].nunique, Series.notna().mean, Series.str[5:7].
"""
import os
import re
import zipfile

import pandas as pd

RAW = "data/raw"
CSV = "population_0191A6DTHP8.csv"
PX = "population_0191A6DTHP8.px"
ZIP = "PH.zip"
TRACKS = "data/raw/ibtracs.WP.list.v04r01.csv.gz"
COLS = ["geonameid", "name", "asciiname", "alternatenames", "latitude", "longitude", "feature_class", "feature_code", "country_code", "cc2",
        "admin1_code", "admin2_code", "admin3_code", "admin4_code", "population", "elevation", "dem", "timezone", "modification_date"]
TRACK_COLS = ["SID", "SEASON", "BASIN", "NAME", "ISO_TIME", "LAT", "LON", "TRACK_TYPE", "IFLAG", "USA_WIND", "TOKYO_WIND"]
MARKER = r"\s+(\d+/?\*{0,2}|\*{1,2}|a)$"   # PSA's footnote markers at the end of a label: "1/", "4/*", "8**", "*", "**", "a"


def main():
    # Build guide, Step 1: print each profile item listed above.
    # Files
    print("FILES")
    for name in sorted(os.listdir(RAW)):
        path = os.path.join(RAW, name)
        print(f"{name}: {os.path.getsize(path):,} bytes")

    # PSA
    print("\nPSA")
    with open(os.path.join(RAW, CSV), "rb") as csv_file:
        csv_bytes = csv_file.read()
    try:
        csv_bytes.decode("utf-8")
        print(f"{CSV} decodes as UTF-8")
    except UnicodeDecodeError as err:
        print(f"{CSV} is not UTF-8: fails at position {err.start} near {csv_bytes[err.start-10:err.start+10]!r}")
    psa = pd.read_csv(os.path.join(RAW, CSV), encoding="latin-1")
    print(f"Rows: {psa.shape[0]:,}, columns: {psa.shape[1]}")
    print(f"Column names: {psa.columns.tolist()}")

    # Levels from the leading dots in the label column
    psa.columns = ["label", "population"]
    psa["dots"] = psa["label"].str.len() - psa["label"].str.lstrip(".").str.len()
    print(f"Levels (leading dots): {psa['dots'].value_counts().sort_index().to_dict()}")

    # Footnote markers at the end of the labels
    psa["text"] = psa["label"].str.lstrip(".")
    psa["marker"] = psa["text"].str.extract(MARKER)[0]
    print(f"Footnote markers: {psa['marker'].value_counts().sort_index().to_dict()}")

    # Totals, then the smallest and largest four-dot entries
    national_total = psa.loc[psa["dots"] == 0, "population"].iloc[0]
    regional_total = psa.loc[psa["dots"] == 2, "population"].sum()
    difference = national_total - regional_total
    entry_total = psa.loc[psa["dots"] == 4, "population"].sum()
    entries = psa.loc[psa["dots"] == 4, ["text", "population"]].sort_values("population")
    smallest = entries.head(3)
    largest = entries.tail(3).iloc[::-1]  # reverse the last three rows to show the largest first
    print(f"National total: {national_total:,}")
    print(f"Regional total: {regional_total:,}")
    print(f"Difference: {difference:,}")
    print(f"Entry total (four dots): {entry_total:,}")
    print(f"Smallest entries:\n{smallest.to_string(index=False)}")
    print(f"Largest entries:\n{largest.to_string(index=False)}")

    # PX file: source and last update
    with open(os.path.join(RAW, PX), "r", encoding="latin-1") as px_file:
        px_text = px_file.read()
    px_source = re.search(r'SOURCE="([^"]*)"', px_text).group(1)
    px_updated = re.search(r'LAST-UPDATED="([^"]*)"', px_text).group(1)
    print(f"PX source: {px_source}")
    print(f"PX last updated: {px_updated}")

    # GeoNames: files inside the zip, then the place names
    print("\nGEONAMES")
    with zipfile.ZipFile(os.path.join(RAW, ZIP)) as z:
        for info in z.infolist():
            print(f"{info.filename}: {info.file_size:,} bytes, modified on {info.date_time[:3]}")
        with z.open("PH.txt") as places_file:
            places = pd.read_csv(places_file, sep="\t", header=None, names=COLS, dtype=str, keep_default_na=False, quoting=3)
    print(f"Rows: {places.shape[0]:,}, columns: {places.shape[1]}")

    # Administrative levels from feature_code
    is_adm = places["feature_code"].isin(["ADM1", "ADM2", "ADM3"])
    adm_counts = places.loc[is_adm, "feature_code"].value_counts().sort_index()
    print(f"ADM rows: {adm_counts.to_dict()}")

    # Latest modification date
    latest_modified = places["modification_date"].max()
    print(f"Latest modification date: {latest_modified}")

    # IBTrACS: column count and units row (the file's second line)
    print("\nIBTRACS")
    units = pd.read_csv(TRACKS, nrows=1)
    print(f"Columns: {len(units.columns)}")
    print(f"Units: {units.loc[0, ['SEASON', 'LAT', 'LON', 'USA_WIND', 'TOKYO_WIND']].to_dict()}")

    # Rows, storms (SID), seasons and track types
    tracks = pd.read_csv(TRACKS, skiprows=[1], usecols=TRACK_COLS, keep_default_na=False, na_values=[" ", ""], low_memory=False)
    print(f"Rows: {len(tracks):,}, storms: {tracks['SID'].nunique():,}")
    print(f"Seasons: {tracks['SEASON'].min()} to {tracks['SEASON'].max()}")
    print(f"Rows by track type: {tracks['TRACK_TYPE'].value_counts().to_dict()}")

    # Storms by season and track type, 2024 to 2026
    for season in range(2024, 2027):
        season_tracks = tracks[tracks["SEASON"] == season]
        storm_counts = season_tracks.groupby("TRACK_TYPE")["SID"].nunique()
        print(f"Storms in {season} by track type: {storm_counts.to_dict()}")

    # Study period 1980 to 2024, main tracks, then the box 0 to 30N and 105 to 145E
    main_tracks = tracks[tracks["SEASON"].between(1980, 2024) & (tracks["TRACK_TYPE"] == "main")]
    box_tracks = main_tracks[main_tracks["LAT"].between(0, 30) & main_tracks["LON"].between(105, 145)]
    print(f"Main tracks, 1980 to 2024: {len(main_tracks):,} rows, {main_tracks['SID'].nunique():,} storms")
    print(f"In the box (0 to 30N, 105 to 145E): {len(box_tracks):,} rows, {box_tracks['SID'].nunique():,} storms")
    print(f"Points with USA_WIND: {box_tracks['USA_WIND'].notna().mean() * 100:.1f}%, with TOKYO_WIND: {box_tracks['TOKYO_WIND'].notna().mean() * 100:.1f}%")

    # Points at 34 kt or more on USA_WIND, and how many are interpolated
    strong_points = box_tracks[box_tracks["USA_WIND"] >= 34]
    interpolated_points = strong_points[strong_points["IFLAG"].str[0] == "P"]
    print(f"At 34 kt or more: {len(strong_points):,} points, {strong_points['SID'].nunique():,} storms")
    print(f"Interpolated, of those: {len(interpolated_points):,} points, {interpolated_points['SID'].nunique():,} storms")
    month_counts = strong_points["ISO_TIME"].str[5:7].astype(int).value_counts().sort_index()
    print(f"Points by month (UTC): {month_counts.to_dict()}")
    first_rows = box_tracks[['SID', 'SEASON', 'NAME', 'ISO_TIME', 'LAT', 'LON', 'USA_WIND', 'TOKYO_WIND', 'IFLAG']].head(3)
    print(f"First rows of the box:\n{first_rows.to_string(index=False)}")


if __name__ == "__main__":
    main()
