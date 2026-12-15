# PVDsyst - Weather input
# Turns an NSRDB file (PSM v4 "SAM CSV" format, as returned by the NSRDB API or the NSRDB Viewer download)
# into the standard weather dictionary that every simulation backend receives:
#
#   weather = {
#     "latitude", "longitude", "elevation" (m), "utc_offset" (h, local standard time),
#     "source" (text), "is_tmy" (bool),
#     "time_local": numpy datetime64[m] array (local standard time, no daylight saving),
#     "ghi", "dni", "dhi" (W/m^2), "t_air" (C), "wind_speed" (m/s): numpy arrays
#   }

import csv
import numpy as np

TMY_YEAR = 2023          # TMY months come from different real years; they are relabelled to this (non-leap) year

# Column names differ slightly between NSRDB versions; compare them after removing spaces/underscores
COLUMN_ALIASES = {
  "year": ["year"], "month": ["month"], "day": ["day"], "hour": ["hour"], "minute": ["minute"],
  "ghi": ["ghi", "globalhorizontalirradiance"],
  "dni": ["dni", "directnormalirradiance"],
  "dhi": ["dhi", "diffusehorizontalirradiance"],
  "t_air": ["temperature", "airtemperature", "tempair", "drybulbtemperature"],
  "wind_speed": ["windspeed"],
}

def _simplify(name):
  return name.strip().lower().replace(" ", "").replace("_", "")


def parse_nsrdb_csv(text, source="NSRDB PSM v4"):

  lines = [line for line in text.splitlines() if line.strip()]

  # Lines 1-2: metadata names and values
  meta_names = [m.strip() for m in next(csv.reader([lines[0]]))]
  meta_values = [m.strip() for m in next(csv.reader([lines[1]]))]
  meta = {_simplify(k): v for k, v in zip(meta_names, meta_values)}

  # Line 3: column headers, then the data rows
  header = [_simplify(h) for h in next(csv.reader([lines[2]]))]
  data = np.array([[float(x) for x in row[:len(header)]] for row in csv.reader(lines[3:]) if row],
                  dtype=float)

  def column(key):
    for alias in COLUMN_ALIASES[key]:
      if alias in header:
        return data[:, header.index(alias)]
    raise KeyError(f"NSRDB file has no '{key}' column (columns: {header})")

  year = column("year").astype(int)
  month = column("month").astype(int)
  day = column("day").astype(int)
  hour = column("hour").astype(int)
  minute = column("minute").astype(int)

  # A TMY mixes years month by month: relabel to one year so time runs continuously
  is_tmy = len(np.unique(year)) > 1 or "tmy" in text[:400].lower()
  if is_tmy:
    keep = ~((month == 2) & (day == 29))
    year, month, day, hour, minute = [a[keep] for a in (year, month, day, hour, minute)]
    data = data[keep]
    year = np.full_like(year, TMY_YEAR)

  dates = np.array([f"{y:04d}-{m:02d}-{d:02d}T{h:02d}:{mi:02d}" for y, m, d, h, mi in zip(year, month, day, hour, minute)],
                   dtype="datetime64[m]")

  # Timestamps are in the file's "Time Zone" (0 when the file was requested in UTC); convert them to the
  # site's local standard time ("Local Time Zone") so dates and hours mean what the user expects
  tz_stamps = float(meta.get("timezone", "0") or 0)
  tz_local = float(meta.get("localtimezone", meta.get("timezone", "0")) or 0)
  dates = dates + np.timedelta64(int(round((tz_local - tz_stamps)*60)), "m")
  first_year = int(year.min())
  year_start = np.datetime64(f"{first_year:04d}-01-01T00:00")
  year_end = np.datetime64(f"{first_year + 1:04d}-01-01T00:00")
  year_length = year_end - year_start
  dates = np.where(dates < year_start, dates + year_length, dates)      # hours shifted across New Year wrap round
  dates = np.where(dates >= year_end, dates - year_length, dates)
  order = np.argsort(dates)

  weather = {
    "latitude": float(meta.get("latitude", "nan")),
    "longitude": float(meta.get("longitude", "nan")),
    "elevation": float(meta.get("elevation", "0") or 0),
    "utc_offset": tz_local,
    "source": source + (" TMY" if is_tmy else f" {int(year[0])}"),
    "is_tmy": bool(is_tmy),
    "time_local": dates[order],
  }
  for key in ("ghi", "dni", "dhi", "t_air", "wind_speed"):
    weather[key] = column(key)[order]
  return weather
