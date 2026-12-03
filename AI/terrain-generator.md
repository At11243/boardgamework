# Kerch terrain generator pilot

## Standalone expansion maps

Run `.venv/Scripts/python.exe -m maps.terrain_generator --standalone --output tmp/kerch-generated` to render the pilot into a fresh local output folder. Standalone mode uses the official grid definition for positioning and skips the original board PNGs and saved campaign comparisons. It writes the generated PNG, style sheet, GeoJSON, and generation report. Unclassified land uses a neutral fill.

Before rendering, privately restore the four PNG motifs under `assets/generated_map/uic/`, or restore `reference/charts/UICFB.pdf`, install PyMuPDF in the project environment, and run `.venv/Scripts/python.exe -m audit_tools.extract_uic_terrain_art`. These approved broadleaf, conifer, steppe, and reed motifs come from PDF page 4. The style sheet uses the same drawing functions as the generated map and covers all 24 terrain types in the campaign editor. See the [asset locations](../docs/source-artwork.md) for original board art and reference files.

Texture positions are based on map coordinates. Two adjacent Woods hexes share the same pattern across their edge and adding Hills changes the base color beneath the shared trees. A change of cover and the land/water boundary clip each pattern at the appropriate edge. The style sheet includes both matching and contrasting neighbors. Its swatches are synthetic, while Kerch still uses the same generated terrain classifications as before. Shore strokes skip historical sheet frames so a source boundary does not appear as a coastline.

For an extension, make a separate regional configuration and list the new `cells` as column and row pairs on the same projected grid. Keep the grid ID, anchor, projection origin, and spacing fixed for an adjoining extension. Declare the longitude and latitude bounds of the land dataset. The generator rejects cells beyond those bounds so missing source data cannot silently become water. Select the expansion cells outside the official footprint and check the seam before importing any output. Stable GeoJSON feature IDs use the grid ID and both grid indices.

The current standalone example renders the existing 18-cell pilot. Water and land geometry, terrain styling, elevation suggestions, stable cell IDs, and transport crossing candidates are available. Rivers, settlement markers, and registering a generated board in the campaign are future work.

## Historical transport import

Start with the footprint of the proposed extension and its scenario date. Use the printed graticule to locate overlapping sheets in the [Indiana University Russian Military Topographic Map Collection](https://libraries.indiana.edu/russian-topographic-maps). Record survey and edition dates where available. Trace the dated lines in WGS84 GeoJSON as LineStrings or MultiLineStrings. Each feature needs a unique ID, a rail, road, or ferry family, a source URL, and a source date. Use the UICFB page 4 transport key and campaign sources to assign the game subtype during review. A visible line alone does not establish rail capacity, gauge, road surfacing, or ferry capacity. Use period timetables, network records, or a dated sheet legend to resolve those fields. Mark uncertain source coverage and route ends when a neighboring sheet is missing.

The pilot uses one approximate trace of the railway west of Kerch from [1941 sheet L-37-85](https://digitalcollections.iu.edu/concern/images/kd17f487d). The standalone run emits a local `transport-preview.png` and `transport-candidates.json`. The historical [transport-candidates.json](kerch-generated/transport-candidates.json) is saved in Git. The dashed overlay shows source geometry. The review JSON lists each crossing once per trace with both cell IDs, opposing sides, and source provenance. Collinear traces, near-vertex contacts, ambiguous endpoints and exits from the selected export are deferred. The two clean pilot crossings are candidates awaiting a reviewed subtype. There is no pilot historical road or ferry trace yet.

For staging, prepare two JSON objects. The first maps explicitly approved candidate IDs to exact campaign transport types. The second maps generated cell IDs to registered campaign keys. Run the following once the target grid is registered and the keys and shared sides have been checked.

```powershell
.venv/Scripts/python.exe -m maps.generated_transport --candidates AI/kerch-generated/transport-candidates.json --approvals approvals.json --key-map key-map.json --base map_transport.json --output transport-staged.json
```

The staged file uses the existing version 1 transport schema. The command preserves existing connections and unknown fields, skips an equivalent type already present on the same pair of endpoints, and refuses deferred edges and subtype mismatches. Keep the candidate file alongside the staged file for source provenance. The campaign loader still validates the mapped geometry when loading the staged file. The staging command does not register a board or activate the output.

### Isolated seam rehearsal

Map 11 already continues the official map south of Kerch. For an offscreen integration rehearsal, the test temporarily withheld a covered Kerch patch, placed 12 generated cells beside nine original cells, and registered only those two fixture boards within the test process. The 21 centers all resolved to the expected keys. One 1941 rail candidate crossed the join. The test assigned Broad Gauge Low Cap RR solely as a fixture subtype and supplied reviewed terrain and weather for movement testing. The campaign loader accepted the connection, the movement evaluator received it in both directions, and the save reopened with the same connection loaded from the staged transport file. The active terrain and transport files retained their original checksums.

The historical `rehearsal-seam.png` showed the joined hex grid and the unresolved visual differences in coastline, printed numbering, and route placement. A true extension still needs a selected missing footprint, dated references, approved transport subtypes, and a maintained board registration entry point. Reproducing this rehearsal requires the original local `tmp/rehearse-kerch-seam.py` runner and its source inputs.

## Comparison pilot

Restore the calibrated original board PNGs, then run `.venv/Scripts/python.exe -m maps.terrain_generator --output tmp/kerch-preview` from the project root. The generator reads the active campaign mapping for comparison and writes GeoJSON, a comparison report, and a side-by-side preview in the chosen folder. See the [saved comparison report](kerch-preview/comparison.json) for the historical run.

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
- The relief experiment used four Mapzen Terrarium zoom 9 elevation tiles. The pilot computes the 95th minus the 5th percentile of land elevation samples and tests a 120 m Hills cutoff. For relief comparisons, restore the local tile cache under `AI/kerch-elevation/`. The comparison reports relief as deferred if the tiles are absent. [AWS terrain tile source](https://registry.opendata.aws/terrain-tiles/)

## Comparison with the official map

The November 29 desktop comparison generated 18 hexes. Both surface masks matched all 15 comparable saved surfaces. The built-up experiment matched all eight comparable land or mixed terrain labels, and the Steppe baseline missed one Clear label. The local elevation cache was absent, so relief was deferred.

In the earlier comparison, both masks matched all 14 verified surfaces. The relief cutoff agreed with seven relief absences, and the sample had no verified Hills or Mountain examples. Cutting the threshold to 100 m flagged four of the seven as Hills. Use independent Clear and positive relief examples before generalizing either rule.

The next regional comparison should add independently chosen reference controls on the Taman side, include verified Hills or Mountain cells, and add historical vegetation and land-use observations outside the two settlement footprints. Keep the class evidence and alignment errors available separately so a coarse projection fit cannot hide a terrain classification problem.
