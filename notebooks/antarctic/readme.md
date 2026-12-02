# ATLAS · Antarctic SST Pipeline

Medallion pipeline adding Southern Ocean sea surface temperature coverage
to the ATLAS Lakehouse — extending the platform from tropical and temperate
oceans into polar waters.

## Why Antarctic?

The **Antarctic Circumpolar Current (ACC)** is the largest ocean current on
Earth. It connects all three ocean basins — the same basins where ATLAS already
tracks species — and is the primary driver of global plastic and pollutant
distribution. The Antarctic Peninsula has warmed ~3°C since the 1950s, three
times the global average.

Adding this layer positions ATLAS for collaboration with organisations working
on polar ocean research, particularly **microplastics in remote environments**
where field data is sparse and SST context is essential.

## Coverage

| Field | Value |
|---|---|
| Source | NOAA ERDDAP — OISST v2.1 (`ncdcOisst21Agg_LonPM180`) |
| Latitude | 60°S – 80°S |
| Longitude | 180°W – 180°E (global) |
| Temporal | 1993–2026 (monthly mean) |
| Resolution | 0.25° grid |

## Notebooks — run in order

| Step | File | Output |
|---|---|---|
| 1 | `01_antarctic_sst_bronze.py` | `bronze.antarctic_sst_raw` |
| 2 | `02_antarctic_sst_silver.py` | `silver.antarctic_sst_silver` |
| 3 | `03_antarctic_sst_gold.py` | 4 Gold tables (see below) |

## Gold tables produced

| Table | Description |
|---|---|
| `antarctic_warming_gold` | Annual open-water SST by ocean zone — Peninsula warming trend |
| `antarctic_ice_extent_gold` | Annual summer ice extent — sea ice loss proxy |
| `antarctic_seasonal_gold` | Monthly SST by zone and Southern Hemisphere season |
| `antarctic_enso_sst_gold` | Antarctic SST vs ENSO phase — ACC climate signal |

## Ocean zones

| Zone | Latitude |
|---|---|
| Sub-Antarctic | 55°S – 60°S |
| Antarctic Zone | 60°S – 70°S |
| Polar Zone / Weddell Sea | 70°S – 80°S |

## Ice cover

NOAA OISST fills sea-ice-covered cells with the ocean freezing point (~-1.8°C).
These are **valid data** tracking ice extent — not missing values. ATLAS flags
them as `is_ice_cover = TRUE` and treats them separately in warming analysis.

## Planned agent

**Drift** (currents/plastic, they/them) — Southern Ocean and ACC analysis.
Antarctic SST data will be Drift's primary environmental layer.

## eXXpedition connection

This dataset was added to support potential collaboration with
[eXXpedition](https://exxpedition.com), whose Antarctic voyages collect
microplastics field samples in ice, air, and sea across the Drake Passage and
Antarctic Peninsula — exactly the region this pipeline covers.
