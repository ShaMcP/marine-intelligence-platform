# Databricks notebook source
# MAGIC %md
# MAGIC # ATLAS · Antarctic SST — Gold Layer
# MAGIC
# MAGIC **Purpose:** Build analytics-ready Gold tables for Antarctic SST.
# MAGIC These power the Antarctic dashboard and the eXXpedition/microplastics
# MAGIC context layer.
# MAGIC
# MAGIC **Tables produced:**
# MAGIC
# MAGIC | Table | Description |
# MAGIC |---|---|
# MAGIC | `antarctic_warming_gold` | Annual mean SST by ocean zone — tracks Peninsula warming trend |
# MAGIC | `antarctic_ice_extent_gold` | Annual summer ice cover cells — proxy for sea ice loss |
# MAGIC | `antarctic_seasonal_gold` | Monthly SST by zone and season — seasonal pattern analysis |
# MAGIC | `antarctic_enso_sst_gold` | Antarctic SST joined with ENSO phase — climate signal |
# MAGIC
# MAGIC **Why these matter for microplastics (eXXpedition context):**
# MAGIC SST and ice extent are primary drivers of plastic accumulation zones.
# MAGIC Warmer water = reduced ice = more open surface for plastic transport.
# MAGIC The Antarctic Circumpolar Current (ACC) concentrates plastics from all
# MAGIC three ocean basins — the same basins ATLAS already tracks species across.

# COMMAND ----------

CATALOG      = "mcphersonsharyn"
SILVER       = f"{CATALOG}.silver"
GOLD         = f"{CATALOG}.gold"
ANTARCTIC    = f"{SILVER}.antarctic_sst_silver"
ENSO         = f"{SILVER}.enso_silver"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.gold")

# COMMAND ----------

from pyspark.sql import functions as F

# COMMAND ----------

# MAGIC %md ## Table 1 — `antarctic_warming_gold`
# MAGIC Annual mean SST by ocean zone. The key number for the pitch: how much
# MAGIC has the Antarctic Peninsula warmed since 1993?

# COMMAND ----------

antarctic_warming = spark.sql(f"""
    SELECT
        year,
        ocean_zone,
        ROUND(AVG(sst), 3)                              AS mean_sst,
        ROUND(MIN(sst), 3)                              AS min_sst,
        ROUND(MAX(sst), 3)                              AS max_sst,
        COUNT(*)                                        AS observation_count,
        SUM(CAST(is_ice_cover AS INT))                  AS ice_cover_cells,
        ROUND(100.0 * SUM(CAST(is_ice_cover AS INT))
              / COUNT(*), 2)                            AS ice_cover_pct
    FROM {ANTARCTIC}
    WHERE NOT is_ice_cover           -- open-water SST only for warming trend
    GROUP BY year, ocean_zone
    ORDER BY ocean_zone, year
""")

spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {GOLD}.antarctic_warming_gold (
        year               INT,
        ocean_zone         STRING,
        mean_sst           DOUBLE,
        min_sst            DOUBLE,
        max_sst            DOUBLE,
        observation_count  BIGINT,
        ice_cover_cells    BIGINT,
        ice_cover_pct      DOUBLE
    )
    USING DELTA
    COMMENT 'Annual open-water SST by Antarctic ocean zone — warming trend 1993-2026'
""")

antarctic_warming.write.mode("append").saveAsTable(f"{GOLD}.antarctic_warming_gold")
print("✓ antarctic_warming_gold")

# COMMAND ----------

# MAGIC %md ## Table 2 — `antarctic_ice_extent_gold`
# MAGIC Annual summer (Dec–Feb) ice cover proxy. Declining ice = warming signal
# MAGIC and expanding plastic accumulation surface.

# COMMAND ----------

ice_extent = spark.sql(f"""
    SELECT
        year,
        COUNT(*)                                        AS total_summer_cells,
        SUM(CAST(is_ice_cover AS INT))                  AS ice_cells,
        COUNT(*) - SUM(CAST(is_ice_cover AS INT))       AS open_water_cells,
        ROUND(100.0 * SUM(CAST(is_ice_cover AS INT))
              / COUNT(*), 2)                            AS ice_pct,
        ROUND(AVG(CASE WHEN NOT is_ice_cover
                       THEN sst END), 3)                AS open_water_mean_sst
    FROM {ANTARCTIC}
    WHERE month IN (12, 1, 2)       -- Southern Hemisphere summer only
    GROUP BY year
    ORDER BY year
""")

spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {GOLD}.antarctic_ice_extent_gold (
        year                 INT,
        total_summer_cells   BIGINT,
        ice_cells            BIGINT,
        open_water_cells     BIGINT,
        ice_pct              DOUBLE,
        open_water_mean_sst  DOUBLE
    )
    USING DELTA
    COMMENT 'Annual summer sea ice extent proxy — Southern Hemisphere Dec-Feb — 1993-2026'
""")

ice_extent.write.mode("append").saveAsTable(f"{GOLD}.antarctic_ice_extent_gold")
print("✓ antarctic_ice_extent_gold")

# COMMAND ----------

# MAGIC %md ## Table 3 — `antarctic_seasonal_gold`
# MAGIC Monthly SST by ocean zone — reveals the seasonal swing and how it's changing.

# COMMAND ----------

seasonal = spark.sql(f"""
    SELECT
        year,
        month,
        season_southern,
        ocean_zone,
        ROUND(AVG(sst), 3)   AS mean_sst,
        ROUND(MIN(sst), 3)   AS min_sst,
        ROUND(MAX(sst), 3)   AS max_sst,
        COUNT(*)             AS cells
    FROM {ANTARCTIC}
    GROUP BY year, month, season_southern, ocean_zone
    ORDER BY ocean_zone, year, month
""")

spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {GOLD}.antarctic_seasonal_gold (
        year              INT,
        month             INT,
        season_southern   STRING,
        ocean_zone        STRING,
        mean_sst          DOUBLE,
        min_sst           DOUBLE,
        max_sst           DOUBLE,
        cells             BIGINT
    )
    USING DELTA
    COMMENT 'Monthly Antarctic SST by zone and Southern Hemisphere season — 1993-2026'
""")

seasonal.write.mode("append").saveAsTable(f"{GOLD}.antarctic_seasonal_gold")
print("✓ antarctic_seasonal_gold")

# COMMAND ----------

# MAGIC %md ## Table 4 — `antarctic_enso_sst_gold`
# MAGIC Antarctic SST joined to ENSO phase — does El Niño warm Antarctic waters?
# MAGIC (Answer: yes, but differently to tropics — this is the key insight for the
# MAGIC eXXpedition pitch. El Niño disrupts the ACC and changes plastic transport routes.)

# COMMAND ----------

antarctic_enso = spark.sql(f"""
    SELECT
        a.year,
        e.enso_phase,
        ROUND(e.oni_index, 2)                           AS oni_index,
        a.ocean_zone,
        ROUND(AVG(a.sst), 3)                            AS mean_sst,
        SUM(CAST(a.is_ice_cover AS INT))                AS ice_cells,
        COUNT(*)                                        AS total_cells,
        ROUND(100.0 * SUM(CAST(a.is_ice_cover AS INT))
              / COUNT(*), 2)                            AS ice_pct
    FROM {ANTARCTIC} a
    LEFT JOIN {ENSO} e ON a.year = e.year
    WHERE NOT a.is_ice_cover
    GROUP BY a.year, e.enso_phase, e.oni_index, a.ocean_zone
    ORDER BY a.year, a.ocean_zone
""")

spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {GOLD}.antarctic_enso_sst_gold (
        year         INT,
        enso_phase   STRING,
        oni_index    DOUBLE,
        ocean_zone   STRING,
        mean_sst     DOUBLE,
        ice_cells    BIGINT,
        total_cells  BIGINT,
        ice_pct      DOUBLE
    )
    USING DELTA
    COMMENT 'Antarctic open-water SST by ENSO phase — climate signal analysis'
""")

antarctic_enso.write.mode("append").saveAsTable(f"{GOLD}.antarctic_enso_sst_gold")
print("✓ antarctic_enso_sst_gold")

# COMMAND ----------

# MAGIC %md ## Summary — Key findings to surface

# COMMAND ----------

print("=" * 60)
print("ATLAS · Antarctic SST Gold Layer — Key Numbers")
print("=" * 60)

# Peninsula warming since 1993
spark.sql(f"""
    SELECT
        ocean_zone,
        MIN(year) AS from_year, MAX(year) AS to_year,
        ROUND(MIN(mean_sst), 2) AS coldest_annual_mean,
        ROUND(MAX(mean_sst), 2) AS warmest_annual_mean,
        ROUND(MAX(mean_sst) - MIN(mean_sst), 2) AS warming_range_c
    FROM {GOLD}.antarctic_warming_gold
    GROUP BY ocean_zone
    ORDER BY ocean_zone
""").show(truncate=False)

# Ice loss trend (compare first decade vs last decade)
spark.sql(f"""
    SELECT
        CASE WHEN year <= 2003 THEN '1993-2003'
             WHEN year >= 2016 THEN '2016-2026'
             ELSE '2004-2015' END AS decade,
        ROUND(AVG(ice_pct), 1) AS avg_summer_ice_pct,
        ROUND(AVG(open_water_mean_sst), 3) AS avg_open_water_sst
    FROM {GOLD}.antarctic_ice_extent_gold
    GROUP BY 1
    ORDER BY 1
""").show(truncate=False)

print("\n✓ All 4 Antarctic Gold tables built successfully")
