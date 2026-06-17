"""
Kenya Road Flood Exposure Analysis
====================================
Pure Python version of the QGIS model.
"""

import geopandas as gpd
import rasterio
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from rasterstats import zonal_stats
from pathlib import Path
import numpy as np
import os

# ── CONFIG ──
ROADS_INPUT       = r"C:\Users\DELL\Desktop\work folder\kenya_road_flood_exposure\data\staging\roads_major.gpkg"
RAINFALL_RASTER   = r"C:\Users\DELL\Desktop\work folder\kenya_road_flood_exposure\data\processed\chirps_kenya_utm.tif"
OUTPUT_GPKG       = r"C:\Users\DELL\Desktop\work folder\kenya_road_flood_exposure\data\outputs\kenya_road_flood_exposure.gpkg"
OUTPUT_MAP        = r"C:\Users\DELL\Desktop\work folder\kenya_road_flood_exposure\data\outputs\kenya_road_flood_exposure_map.png"

ROAD_CLASSES      = ['motorway', 'trunk', 'primary', 'secondary', 'tertiary']
RAINFALL_THRESHOLD = 1000
TARGET_CRS        = "EPSG:32737"

# ── STEP 1: Load & Filter Roads ───────────────────────────────────────────────
print("Step 1/5 — Loading and filtering roads...")
gdf = gpd.read_file(ROADS_INPUT)
roads = gdf[gdf['fclass'].isin(ROAD_CLASSES)].copy()
print(f"  → {len(gdf):,} total roads → {len(roads):,} after filtering")

# ── STEP 2: Reproject to UTM ──────────────────────────────────────────────────
print("Step 2/5 — Reprojecting to UTM Zone 37S (EPSG:32737)...")
roads = roads.to_crs(TARGET_CRS)
print(f"  → CRS is now {roads.crs.to_epsg()}")

# ── STEP 2.5: Generate slope_class.tif from DEM ───────────────────────────────
# ── STEP 2.5: Create proper slope classification from existing DEM ─────────────
print("Step 2.5/5 — Creating slope classification from DEM...")

DEM_PATH = r"C:\Users\DELL\Desktop\work folder\kenya_road_flood_exposure\data\processed\dem_kenya_utm.tif"
SLOPE_OUTPUT = r"C:\Users\DELL\Desktop\work folder\kenya_road_flood_exposure\data\processed\slope_class.tif"

import os
if not os.path.exists(DEM_PATH):
    raise FileNotFoundError(f"DEM not found: {DEM_PATH}")

print(f"  Using DEM: {DEM_PATH}")

if os.path.exists(SLOPE_OUTPUT):
    print("  ✅ Using existing slope_class.tif")
else:
    print("  Computing slope from DEM (this may take a few minutes)...")
    from osgeo import gdal
    
    gdal.DEMProcessing("temp_slope.tif", DEM_PATH, 'slope', 
                       slopeFormat='degree', computeEdges=True)

    with rasterio.open("temp_slope.tif") as src:
        slope = src.read(1)
        profile = src.profile.copy()

    reclass = np.zeros_like(slope, dtype='uint8')
    reclass[(slope >= 0) & (slope < 5)]   = 1
    reclass[(slope >= 5) & (slope < 10)]  = 2
    reclass[(slope >= 10) & (slope < 20)] = 3
    reclass[(slope >= 20) & (slope < 30)] = 4
    reclass[slope >= 30]                  = 5

    profile.update(dtype=rasterio.uint8, count=1, nodata=0, compress='lzw')
    with rasterio.open(SLOPE_OUTPUT, 'w', **profile) as dst:
        dst.write(reclass, 1)

    if os.path.exists("temp_slope.tif"):
        os.remove("temp_slope.tif")
    print(f"  ✅ Created {SLOPE_OUTPUT}")

SLOPE_RASTER = SLOPE_OUTPUT

# ── STEP 3: Sample Slope ──────────────────────────────────────────────────────
print("Step 3/5 — Sampling slope values along each road...")
slope_stats = zonal_stats(
    roads, SLOPE_RASTER, stats=['majority'], prefix='slope_',
    nodata=-9999, geojson_out=False
)

roads['slope_1'] = [s['slope_majority'] if s['slope_majority'] is not None else 0 for s in slope_stats]
print(f"  → Slope values: min={roads['slope_1'].min():.0f}, max={roads['slope_1'].max():.0f}")

# ── STEP 4: Sample Rainfall ───────────────────────────────────────────────────
print("Step 4/5 — Sampling rainfall values along each road...")
rain_stats = zonal_stats(
    roads, RAINFALL_RASTER, stats=['mean'], prefix='rain_',
    nodata=-9999, geojson_out=False
)

roads['rain_1'] = [r['rain_mean'] if r['rain_mean'] is not None else 0 for r in rain_stats]
print(f"  → Rainfall values: min={roads['rain_1'].min():.0f}mm, max={roads['rain_1'].max():.0f}mm")

# ── STEP 5: Calculate Exposure Score ──────────────────────────────────────────
print("Step 5/5 — Calculating exposure score...")
roads['exposure_score'] = (
    roads['slope_1'].fillna(0).astype(int) +
    (roads['rain_1'] > RAINFALL_THRESHOLD).astype(int)
)

score_counts = roads['exposure_score'].value_counts().sort_index()
print(f"\n  Exposure Score Distribution:")
for score, count in score_counts.items():
    print(f"    Score {score}: {count:,} roads")

# ── SAVE OUTPUT ───────────────────────────────────────────────────────────────
Path(OUTPUT_GPKG).parent.mkdir(parents=True, exist_ok=True)
roads.to_file(OUTPUT_GPKG, driver="GPKG")
print(f"\n✓ Saved: {OUTPUT_GPKG}")

# ── VISUALIZE ─────────────────────────────────────────────────────────────────
print("\nGenerating map...")
fig, ax = plt.subplots(1, 1, figsize=(14, 10))
fig.patch.set_facecolor('#0d1117')
ax.set_facecolor('#0d1117')

colors = {0: '#52b788', 1: '#f4a261', 2: '#e63946'}
labels = {0: 'Low Exposure (0)', 1: 'Medium Exposure (1)', 2: 'High Exposure (2)'}
linewidths = {0: 0.5, 1: 0.8, 2: 1.2}

for score in sorted(roads['exposure_score'].unique()):
    subset = roads[roads['exposure_score'] == score]
    subset.plot(ax=ax, color=colors.get(score, '#ffffff'), linewidth=linewidths.get(score, 0.5), alpha=0.85)

patches = [mpatches.Patch(color=colors[s], label=labels[s]) for s in sorted(colors.keys()) if s in roads['exposure_score'].unique()]
ax.legend(handles=patches, loc='lower left', frameon=True, framealpha=0.85, facecolor='#1a1a2e', edgecolor='#52b788', labelcolor='white', fontsize=10, title='Flood Exposure Score', title_fontsize=11)

ax.set_title('Kenya Road Flood Exposure Analysis', fontsize=18, fontweight='bold', color='white', pad=16)
ax.text(0.01, 0.01, f'Roads analyzed: {len(roads):,}  |  Rainfall threshold: {RAINFALL_THRESHOLD}mm  |  CRS: {TARGET_CRS}', transform=ax.transAxes, fontsize=8, color='#8a8a9a', verticalalignment='bottom')
ax.set_axis_off()
plt.tight_layout()
plt.savefig(OUTPUT_MAP, dpi=300, bbox_inches='tight', facecolor='#0d1117')
plt.show()

print(f"✓ Map saved: {OUTPUT_MAP}")
print("\nDone!")