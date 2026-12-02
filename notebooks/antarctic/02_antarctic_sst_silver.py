# Databricks notebook source
# MAGIC %md
# MAGIC # ATLAS · Antarctic SST — Silver Layer
# MAGIC
# MAGIC **Purpose:** Clean and standardise the raw Antarctic SST Bronze data.
# MAGIC Flags ice-cover cells, parses timestamps, and adds derived columns
# MAGIC used in downstream Gold joins.
# MAGIC
# MAGIC **Key transformations:**
# MAGIC - Parse `time` string → proper `DATE` column
# MAGIC - Add `month` and `season_southern` (Southern Hemisphere seasons)
# MAGIC - Flag `is_ice_cover` where SST ≤ -1.75°C (NOAA OISST freezing fill)
# MAGIC - Add `ocean_zone` based on latitude band
# MAGIC - Filter out nulls and implausible values (SST > 35°C in Antarctic = error)

# COMMAND ----------

CATALOG = "mcphersonsharyn"
BRONZE_SCHEMA = "bronze"
SILVER_SCHEMA = "silver"
SOURCE_TABLE  = f"{CATALOG}.{BRONZE_SCHEMA}.antarctic_sst_raw"
TARGET_TABLE  = f"{CATALOG}.{SILVER_SCHEMA}.antarctic_sst_silver"

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SILVER_SCHEMA}")

# COMMAND ----------

from pyspark.sql import functions as F

# COMMAND ----------

# MAGIC %md ## 1. Read Bronze

# COMMAND ----------

bronze = spark.table(SOURCE_TABLE)
print(f"Bronze rows: {bronze.count():,}")

# COMMAND ----------

# MAGIC %md ## 2. Clean and enrich

# COMMAND ----------

silver = (
    bronze

    # Parse timestamp string to date
    .withColumn("obs_date", F.to_date(F.col("time")))
    .withColumn("month", F.month("obs_date"))

    # Southern Hemisphere seasons (opposite of Northern)
    # Summer: Dec–Feb | Autumn: Mar–May | Winter: Jun–Aug | Spring: Sep–Nov
    .withColumn("season_southern", F.when(F.col("month").isin(12, 1, 2), "Summer")
                                    .when(F.col("month").isin(3, 4, 5),  "Autumn")
                                    .when(F.col("month").isin(6, 7, 8),  "Winter")
                                    .otherwise("Spring"))

    # Ice cover flag — NOAA fills ice-covered cells with ~-1.8°C (freezing point)
    .withColumn("is_ice_cover", F.col("sst") <= -1.75)

    # Ocean zone by latitude band
    .withColumn("ocean_zone",
        F.when(F.col("latitude") >= -60, "Sub-Antarctic")
         .when(F.col("latitude") >= -70, "Antarctic Zone")
         .otherwise("Polar Zone / Weddell Sea"))

    # Round coordinates to 2dp — matches existing SST silver table convention
    .withColumn("latitude",  F.round("latitude",  2))
    .withColumn("longitude", F.round("longitude", 2))
    .withColumn("sst",       F.round("sst", 3))

    # Drop rows where SST is null or implausibly warm for Antarctica
    .filter(F.col("sst").isNotNull())
    .filter(F.col("sst") < 20.0)   # >20°C in Southern Ocean = ingestion error

    # Select final columns
    .select(
        "obs_date",
        "year",
        "month",
        "season_southern",
        "latitude",
        "longitude",
        "sst",
        "is_ice_cover",
        "ocean_zone",
        "region",
        "source"
    )
)

# COMMAND ----------

# MAGIC %md ## 3. Write Silver

# COMMAND ----------

spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {TARGET_TABLE} (
        obs_date         DATE,
        year             INT,
        month            INT,
        season_southern  STRING,
        latitude         DOUBLE,
        longitude        DOUBLE,
        sst              DOUBLE,
        is_ice_cover     BOOLEAN,
        ocean_zone       STRING,
        region           STRING,
        source           STRING
    )
    USING DELTA
    PARTITIONED BY (year)
    COMMENT 'Cleaned Antarctic SST — 60S to 80S — 1993 to 2026 — ice cover flagged'
""")

silver.write.mode("append").saveAsTable(TARGET_TABLE)

# COMMAND ----------

# MAGIC %md ## 4. Validate

# COMMAND ----------

spark.sql(f"""
    SELECT
        ocean_zone,
        season_southern,
        COUNT(*)                                        AS rows,
        ROUND(AVG(sst), 2)                             AS avg_sst,
        ROUND(MIN(sst), 2)                             AS min_sst,
        ROUND(MAX(sst), 2)                             AS max_sst,
        SUM(CAST(is_ice_cover AS INT))                 AS ice_cover_cells,
        ROUND(100.0 * SUM(CAST(is_ice_cover AS INT))
              / COUNT(*), 1)                           AS ice_pct
    FROM {TARGET_TABLE}
    GROUP BY ocean_zone, season_southern
    ORDER BY ocean_zone, season_southern
""").show(30, truncate=False)

# COMMAND ----------

# Ice extent trend — are Antarctic summers getting shorter?
spark.sql(f"""
    SELECT
        year,
        SUM(CAST(is_ice_cover AS INT))                 AS ice_cells,
        ROUND(AVG(CASE WHEN NOT is_ice_cover THEN sst END), 3) AS open_water_avg_sst
    FROM {TARGET_TABLE}
    WHERE month IN (12, 1, 2)   -- Southern summer
    GROUP BY year
    ORDER BY year
""").show(40, truncate=False)

print(f"✓ Silver table: {TARGET_TABLE}")
