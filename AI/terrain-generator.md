# Kerch terrain generator pilot

## Standalone expansion maps

Run `.venv/Scripts/python.exe -m maps.terrain_generator --standalone --output AI/kerch-generated` to render the original map style from the pilot data. The standalone mode writes a PNG, GeoJSON and a generation report and uses the official grid definition only to position the generated grid. It skips artwork loading and saved campaign comparisons. The illustration uses drawn coastlines, terrain fills, steppe marks, and hill contours. Unclassified land uses a neutral fill.

The [terrain style sheet](kerch-generated/terrain-style.png) uses the same drawing functions as the [generated map](kerch-generated/generated-map.png) and covers all 24 terrain types in the campaign editor. Four authorized sprites in `assets/generated_map/uic/` isolate broadleaf, conifer, steppe grass, and reeds from the local UICFB Terrain Key on PDF page 4. Tom authorized use of this artwork in the project. The raster has the grid and labels baked in, so the renderer uses transparent motifs and chart colors alongside procedural marks and fills. To rebuild the four sprites, run `.venv/Scripts/python.exe -m audit_tools.extract_uic_terrain_art`.

Texture positions are based on map coordinates. Two adjacent Woods hexes share the same pattern across their edge and adding Hills changes the base color beneath the shared trees. A change of cover and the land/water boundary clip each pattern at the appropriate edge. The style sheet includes both matching and contrasting neighbors. Its swatches are synthetic, while Kerch still uses the same generated terrain classifications as before. Shore strokes skip historical sheet frames so a source boundary does not appear as a coastline.

For an extension, make a separate regional configuration and list the new `cells` as column and row pairs on the same projected grid. Keep the grid ID, anchor, projection origin, and spacing fixed for an adjoining extension. Declare the longitude and latitude bounds of the land dataset. The generator rejects cells beyond those bounds so missing source data cannot silently become water. Select the expansion cells outside the official footprint and check the seam before importing any output. Stable GeoJSON feature IDs use the grid ID and both grid indices.

The current standalone example renders the existing 18-cell pilot. Water and land geometry, terrain styling, elevation suggestions, stable cell IDs, and transport crossing candidates are available. Rivers, settlement markers, and registering a generated board in the campaign are future work.

## Historical transport import

Start with the footprint of the proposed extension and its scenario date. Use the printed graticule to locate overlapping sheets in the [Indiana University Russian Military Topographic Map Collection](https://libraries.indiana.edu/russian-topographic-maps). Record survey and edition dates where available. Trace the dated lines in WGS84 GeoJSON as LineStrings or MultiLineStrings. Each feature needs a unique ID, a rail, road, or ferry family, a source URL, and a source date. Use the UICFB page 4 transport key and campaign sources to assign the game subtype during review. A visible line alone does not establish rail capacity, gauge, road surfacing, or ferry capacity. Use period timetables, network records, or a dated sheet legend to resolve those fields. Mark uncertain source coverage and route ends when a neighboring sheet is missing.

The pilot uses one approximate trace of the railway west of Kerch from [1941 sheet L-37-85](https://digitalcollections.iu.edu/concern/images/kd17f487d). The standalone run emits [transport-preview.png](kerch-generated/transport-preview.png) and [transport-candidates.json](kerch-generated/transport-candidates.json). The dashed overlay shows source geometry. The review JSON lists each crossing once per trace with both cell IDs, opposing sides, and source provenance. Collinear traces, near-vertex contacts, ambiguous endpoints and exits from the selected export are deferred. The two clean pilot crossings are candidates awaiting a reviewed subtype. There is no pilot historical road or ferry trace yet.

For staging, prepare two JSON objects. The first maps explicitly approved candidate IDs to exact campaign transport types. The second maps generated cell IDs to registered campaign keys. Run the following once the target grid is registered and the keys and shared sides have been checked.

```powershell
.venv/Scripts/python.exe -m maps.generated_transport --candidates AI/kerch-generated/transport-candidates.json --approvals approvals.json --key-map key-map.json --base map_transport.json --output transport-staged.json
```

The staged file uses the existing version 1 transport schema. The command preserves existing connections and unknown fields, skips an equivalent type already present on the same pair of endpoints, and refuses deferred edges and subtype mismatches. Keep the candidate file alongside the staged file for source provenance. The campaign loader still validates the mapped geometry when loading the staged file. The staging command does not register a board or activate the output.

### Isolated seam rehearsal

Map 11 already continues the official map south of Kerch. For an offscreen integration rehearsal, the test temporarily withheld a covered Kerch patch, placed 12 generated cells beside nine original cells, and registered only those two fixture boards within the test process. The 21 centers all resolved to the expected keys. One 1941 rail candidate crossed the join. The test assigned Broad Gauge Low Cap RR solely as a fixture subtype and supplied reviewed terrain and weather for movement testing. The campaign loader accepted the connection, the movement evaluator received it in both directions, and the save reopened with the same connection loaded from the staged transport file. The active terrain and transport files retained their original checksums.

The [seam preview](kerch-generated/rehearsal-seam.png) shows the joined hex grid and the unresolved visual differences in coastline, printed numbering, and route placement. This is an integration rehearsal on existing coverage. A true extension still needs a selected missing footprint, dated references, approved transport subtypes, and a maintained board registration entry point. The local rehearsal runner is under `tmp/rehearse-kerch-seam.py`. To rerun from the project root, set `PYTHONPATH` to the root and run it with the project virtual environment. Each run writes a fresh folder under `tmp`.

## Comparison pilot

Run `.venv/Scripts/python.exe -m maps.terrain_generator` from the project root. The generator writes GeoJSON, a comparison report, and a side-by-side preview under [kerch-preview](kerch-preview). It reads the active campaign mapping for comparison. It writes only to the preview directory.

## Alignment

The grid uses the publisher's 15-mile center spacing in a local spherical azimuthal equidistant projection. The five approximate artwork controls are Kerch, Lenine and Shcholkine on the west side, and Taman and Ilyich on the east side. Shcholkine serves only as an artwork alignment point. Strilkove and Strelka were held out of both fits. [TKC Games scale](https://www.tkc-games.com/about/)

| Held-out location | Original three-point fit | Five-point fit |
| --- | ---: | ---: |
| Strilkove, west | 18.7 km | 10.4 km |
| Strelka, east | 27.2 km | 24.1 km |

The artwork fit implies 23.81 km between centers, compared with 22.40 km before. The nominal generated grid remains 24.14 km. The fitted Kerch control residual grew from 5.7 to 8.1 km. Errors include approximate printed symbol placement and the local registration model. A wider board fit or independently checked local controls are needed before changing campaign projection.

## Geographic inputs

- The simplified historical coastline now covers four adjoining 1:100,000 sheets. It uses the printed graticules and hand-digitized coastal polygons. Shoreline details and sheet edges are approximate. The four sheets cover at least part of 13 pilot hexes, up from five. [Kerch L-37-85](https://digitalcollections.iu.edu/concern/images/kd17f487d) · [Kolonka L-37-86](https://digitalcollections.iu.edu/concern/images/db78vq03d) · [Marfovka L-37-97](https://digitalcollections.iu.edu/concern/images/6m312z85b) · [Taman L-37-98](https://digitalcollections.iu.edu/concern/images/4742bn36b)
- Natural Earth v5.1.1 supplies the fallback mask outside the historical sheet extents. The dated layers take precedence only inside their coverage. [Natural Earth land](https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-land/)
- The land-cover experiments use a regional Pontic Steppe baseline and manually traced built-up areas for Kerch and Taman. A 1.5% hex-area built-up threshold tests a Clear proxy. This experimental rule has only one verified Clear example and cannot establish a general equivalence between urban settlement and the game's Clear terrain. [Pontic Steppe regional description](https://documents1.worldbank.org/curated/en/099112823083511814/pdf/P1799500de8b4e0f7088460fa4a060174cb.pdf)
- Relief uses four Mapzen Terrarium zoom 9 elevation tiles. The pilot computes the 95th minus the 5th percentile across land elevation samples and tests a 120 m Hills cutoff. The elevation tiles are a modern elevation source. This experiment addresses interior relief, with escarpment hexsides handled separately in a future pilot. [AWS terrain tile source](https://registry.opendata.aws/terrain-tiles/)

## Comparison with the official map

The pilot generated 18 hexes. The historical-plus-modern surface mask and the modern-only mask each matched all 14 verified surfaces. Four lack verified surface labels. For the seven verified land or mixed hexes, the broad Steppe baseline matched six Steppe labels and missed the one Clear label. The built-up experiment matched all seven on the same sample. The relief cutoff agreed with seven relief absences. The sample contains zero verified Hills or Mountain positives. Cutting the threshold to 100 m flagged four of the seven as Hills. Use independent Clear and positive relief examples before generalizing either rule.

The next regional comparison should add independently chosen reference controls on the Taman side, include verified Hills or Mountain cells, and add historical vegetation and land-use observations outside the two settlement footprints. Keep the class evidence and alignment errors available separately so a coarse projection fit cannot hide a terrain classification problem.
