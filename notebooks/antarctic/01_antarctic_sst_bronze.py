# Databricks notebook source
# MAGIC %md
# MAGIC # ATLAS · Antarctic SST — Bronze Layer
# MAGIC
# MAGIC **Purpose:** Ingest NOAA ERDDAP sea surface temperature data for the Southern Ocean
# MAGIC and Antarctic Peninsula region. Raw data stored without transformation.
# MAGIC
# MAGIC **Coverage:** 60°S–80°S latitude · 180°W–180°E longitude · 1993–2026
# MAGIC
# MAGIC **Source:** NOAA ERDDAP — `ncdcOisst21Agg_LonPM180` (OISST v2.1, monthly mean)
# MAGIC
# MAGIC **Why Antarctic?**
# MAGIC The Antarctic Circumpolar Current (ACC) is the largest ocean current on Earth
# MAGIC and the primary driver of global plastic and pollutant distribution. Antarctic
# MAGIC SST records are also among the most sensitive indicators of climate change —
# MAGIC the Peninsula has warmed ~3°C since the 1950s, three times the global average.

# COMMAND ----------

# MAGIC %md ## 1. Configuration

# COMMAND ----------

CATALOG = "mcphersonsharyn"
BRONZE_SCHEMA = "bronze"
TABLE_NAME = "antarctic_sst_raw"

# Antarctic bounding box — Southern Ocean + Peninsula
LAT_MIN = -80.0
LAT_MAX = -55.0
LON_MIN = -180.0
LON_MAX = 180.0

# NOAA ERDDAP base URL — same source as existing SST data
ERDDAP_BASE = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180.csv"

# Years to ingest — matches existing SST coverage
YEARS = list(range(1993, 2027))

print(f"Target table: {CATALOG}.{BRONZE_SCHEMA}.{TABLE_NAME}")
print(f"Bounding box: {LAT_MIN}°S to {LAT_MAX}°S, full longitude")
print(f"Years to ingest: {YEARS[0]}–{YEARS[-1]} ({len(YEARS)} years)")

# COMMAND ----------

# MAGIC %md ## 2. Create Bronze Schema (if not exists)

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{BRONZE_SCHEMA}")

# COMMAND ----------

# MAGIC %md ## 3. Download Antarctic SST from NOAA ERDDAP
# MAGIC
# MAGIC NOAA ERDDAP returns monthly mean SST at 0.25° resolution.
# MAGIC We request one year at a time to stay within ERDDAP's response size limits.
# MAGIC
# MAGIC **Note:** The Southern Ocean has seasonal ice cover. NOAA OISST fills
# MAGIC ice-covered cells with the freezing point (~-1.8°C) — these are valid
# MAGIC data points representing sea ice extent, not missing values.

# COMMAND ----------

import requests
import pandas as pd
import io
from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, StringType, DoubleType, IntegerType, TimestampType
from datetime import datetime

def fetch_antarctic_sst_year(year: int) -> pd.DataFrame:
    """
    Fetch monthly mean SST for the Antarctic bounding box for a given year.
    Returns a pandas DataFrame with columns: time, latitude, longitude, sst
    """
    # ERDDAP time format: YYYY-01-01T00:00:00Z to YYYY-12-01T00:00:00Z
    time_start = f"{year}-01-01T00:00:00Z"
    time_end   = f"{year}-12-01T00:00:00Z"

    url = (
        f"{ERDDAP_BASE}"
        f"?sst"
        f"[({time_start}):1:({time_end})]"
        f"[({LAT_MIN}):1:({LAT_MAX})]"
        f"[({LON_MIN}):1:({LON_MAX})]"
    )

    response = requests.get(url, timeout=120)
    response.raise_for_status()

    # Skip ERDDAP header row (units row)
    lines = response.text.splitlines()
    # Row 0 = column names, Row 1 = units, Row 2+ = data
    header = lines[0]
    data_lines = [header] + lines[2:]
    csv_text = "\n".join(data_lines)

    df = pd.read_csv(io.StringIO(csv_text))
    df.columns = ["time", "latitude", "longitude", "sst"]
    df["year"] = year
    df["region"] = "Antarctic"
    return df


# COMMAND ----------

# MAGIC %md ### Download all years and union into one DataFrame

# COMMAND ----------

all_dfs = []

for year in YEARS:
    print(f"  Fetching {year}...", end=" ")
    try:
        df_year = fetch_antarctic_sst_year(year)
        all_dfs.append(df_year)
        print(f"✓ {len(df_year):,} rows")
    except Exception as e:
        print(f"✗ FAILED: {e}")

df_all = pd.concat(all_dfs, ignore_index=True)
print(f"\nTotal rows fetched: {len(df_all):,}")

# COMMAND ----------

# MAGIC %md ## 4. Convert to Spark DataFrame and write Bronze table

# COMMAND ----------

sdf = spark.createDataFrame(df_all)

# Add ingestion metadata — Bronze principle: never modify source, only add metadata
sdf = (
    sdf
    .withColumn("ingested_at", F.current_timestamp())
    .withColumn("source", F.lit("NOAA ERDDAP — OISST v2.1 ncdcOisst21Agg_LonPM180"))
    .withColumn("lat_min", F.lit(LAT_MIN))
    .withColumn("lat_max", F.lit(LAT_MAX))
    .withColumn("note", F.lit(
        "SST values near -1.8°C indicate sea ice cover (freezing point). "
        "These are valid NOAA fill values, not missing data."
    ))
)

# COMMAND ----------

# MAGIC %md ### Write to Bronze — CREATE TABLE IF NOT EXISTS then INSERT INTO
# MAGIC
# MAGIC **Important:** Never use CREATE OR REPLACE TABLE — it wipes existing data.
# MAGIC Always use the two-step pattern: create first, then insert.

# COMMAND ----------

spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {CATALOG}.{BRONZE_SCHEMA}.{TABLE_NAME} (
        time        STRING,
        latitude    DOUBLE,
        longitude   DOUBLE,
        sst         DOUBLE,
        year        INT,
        region      STRING,
        ingested_at TIMESTAMP,
        source      STRING,
        lat_min     DOUBLE,
        lat_max     DOUBLE,
        note        STRING
    )
    USING DELTA
    PARTITIONED BY (year)
    COMMENT 'Raw Antarctic SST from NOAA ERDDAP OISST v2.1 — 60S to 80S — 1993 to 2026'
""")

sdf.write.mode("append").saveAsTable(f"{CATALOG}.{BRONZE_SCHEMA}.{TABLE_NAME}")

# COMMAND ----------

# MAGIC %md ## 5. Validate

# COMMAND ----------

validation = spark.sql(f"""
    SELECT
        year,
        COUNT(*)                                    AS row_count,
        ROUND(MIN(sst), 2)                         AS sst_min,
        ROUND(MAX(sst), 2)                         AS sst_max,
        ROUND(AVG(sst), 2)                         AS sst_avg,
        COUNT(CASE WHEN sst <= -1.75 THEN 1 END)   AS ice_cover_cells
    FROM {CATALOG}.{BRONZE_SCHEMA}.{TABLE_NAME}
    GROUP BY year
    ORDER BY year
""")

validation.show(50, truncate=False)

# COMMAND ----------

total = spark.sql(f"SELECT COUNT(*) AS total FROM {CATALOG}.{BRONZE_SCHEMA}.{TABLE_NAME}").collect()[0]["total"]
print(f"✓ Bronze table {CATALOG}.{BRONZE_SCHEMA}.{TABLE_NAME}")
print(f"  Total rows: {total:,}")
print(f"  Coverage: 60°S–80°S · 1993–2026 · 0.25° resolution")
print(f"  Ice cover cells counted separately (SST ≤ -1.75°C)")
