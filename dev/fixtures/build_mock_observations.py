"""Build synthetic subject-group observations for mock-IO test runs.

With ``mock_io: true``, ``dev/pytest-cli.sh`` serves the parquet written here in place of
``get_subjectgroup_observations``, so CI never calls EarthRanger. The tracks are made up
(seeded, so a rebuild writes the same data): four collars near 36.8 E, 1.3 S with a fix
every 30 minutes from 1 to 8 March 2026 UTC.

- Alpha moves three times faster at night than by day (ratio well above 1).
- Bravo moves three times faster by day (ratio well below 1).
- Charlie moves at the same speed day and night (ratio near 1).
- Delta only reports between 07:00 and 17:00 local time, so none of its nights can be
  scored: its table (grouped by subject) is empty instead of failing the run.

"Night" here is 19:00-05:00 local mean solar time (UTC + 2 h 27 m at 36.8 E), close to
the -6 deg twilight the workflow uses near the equator. The test cases in
``test-cases.yaml`` cover these dates; change both together.

From the repo root, after compiling:

    pixi run --manifest-path ecoscope-workflows-subject-night-day-table-workflow/pixi.toml \\
        python dev/fixtures/build_mock_observations.py
"""

from __future__ import annotations

import uuid
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

OUT = (
    Path(__file__).parent.parent
    / "mock-io"
    / "get-subjectgroup-observations.example-return.parquet"
)
NAMESPACE = uuid.UUID("6f1c9a52-7d3e-4c1b-9a51-1f2f8d0c4e77")
LON, LAT = 36.8, -1.3
START, END = "2026-03-01 00:00", "2026-03-08 00:00"
METERS_PER_DEGREE = 111_320.0

# name: (night speed m/h, day speed m/h, sex, hex colour)
SUBJECTS = {
    "Alpha": (900.0, 300.0, "female", "#1f77b4"),
    "Bravo": (300.0, 900.0, "male", "#ff7f0e"),
    "Charlie": (600.0, 600.0, "female", "#2ca02c"),
    "Delta": (600.0, 600.0, "male", "#d62728"),
}
DAYTIME_ONLY = {"Delta"}


def _track(name: str, rng: np.random.Generator) -> gpd.GeoDataFrame:
    night_speed, day_speed, sex, hex_colour = SUBJECTS[name]
    fixtime = pd.date_range(START, END, freq="30min", tz="UTC", inclusive="left")
    local_hour = np.asarray((fixtime + pd.Timedelta(hours=LON / 15)).hour)
    is_night = (local_hour >= 19) | (local_hour < 5)
    speed = np.where(is_night, night_speed, day_speed)

    # A correlated random walk: each 30-minute step is speed * 0.5 h long.
    heading = np.cumsum(rng.normal(0, 0.6, len(fixtime)))
    step = speed * 0.5 * rng.uniform(0.8, 1.2, len(fixtime))
    dx = np.concatenate([[0.0], (step * np.cos(heading))[:-1]])
    dy = np.concatenate([[0.0], (step * np.sin(heading))[:-1]])
    start_lon, start_lat = LON + rng.uniform(-0.05, 0.05), LAT + rng.uniform(-0.05, 0.05)
    lon = start_lon + np.cumsum(dx) / (METERS_PER_DEGREE * np.cos(np.radians(LAT)))
    lat = start_lat + np.cumsum(dy) / METERS_PER_DEGREE

    if name in DAYTIME_ONLY:
        keep = (local_hour >= 7) & (local_hour < 17)
        fixtime, lon, lat = fixtime[keep], lon[keep], lat[keep]

    subject_id = str(uuid.uuid5(NAMESPACE, name))
    ids = [str(uuid.uuid5(NAMESPACE, f"{name}-{t.isoformat()}")) for t in fixtime]
    return gpd.GeoDataFrame(
        {
            "id": ids,
            "extra__id": ids,
            "extra__created_at": fixtime + pd.Timedelta(minutes=2),
            "extra__recorded_at": fixtime,
            "extra__source": str(uuid.uuid5(NAMESPACE, f"{name}-source")),
            "extra__exclusion_flags": 0,
            "extra__subject_id": subject_id,
            "extra__subject__id": subject_id,
            "extra__subject__name": name,
            "extra__subject__subject_type": "wildlife",
            "extra__subject__subject_subtype": "elephant",
            "extra__subject__sex": sex,
            "extra__subject__hex": hex_colour,
            "groupby_col": subject_id,
            "fixtime": fixtime,
            "junk_status": False,
        },
        geometry=gpd.points_from_xy(lon.round(6), lat.round(6)),
        crs=4326,
    ).set_index("id")


def main() -> None:
    rng = np.random.default_rng(20260301)
    gdf = pd.concat([_track(name, rng) for name in SUBJECTS])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(OUT)
    counts = gdf.groupby("extra__subject__name").size().to_dict()
    print(f"Wrote {len(gdf)} fixes for {counts} to {OUT} ({OUT.stat().st_size / 1e3:.0f} kB)")


if __name__ == "__main__":
    main()
