# Deferred reciprocal map checks

Native artwork review against UICFB page 4 identified the following crossings and waterways for a second review. Each crossing was deferred because a previously Verified opposite endpoint lacks a matching connection. Coordinates use the canonical column, row order.

| Board | Region | Column, row | Side | Artwork observation |
| --- | --- | --- | --- | --- |
| Map 3 | FB-RH | 75, 30 | 0 and 4 | Printed Track |
| Map 5 | FB-QH | 11, 97 | 4 | Printed Track |
| Map 6 | FB-QH | 19, 1 | 4 | Printed Track |
| Map 6 | FB-RH | 18, 22 | 3 | Printed Track |
| Map 6 | FB-SH | 10, 43 | 3 | Printed Track |

Map 6 waterway reviews also encountered protected Major River records where the native width and bank shape need a second reading. Examples include FB-RG columns and rows 42, 28 on side 0 and 30, 15 on side 2, FB-RH 19, 40 on side 1, and FB-QH 3, 8 on side 4. Those original saved values remain in the map.

The route and waterway preview receipts are under `tmp/target24197/` in `parent_quiet_routes_rebased-preview.json`, `parentquiet3track_checked_rebased-preview.json`, and `supx6a_details_rebased-preview.json`. The receipts identify the native sheets and panels. A separate review of each physical crossing should check the original PNG at both endpoints before any change to a Verified record.

## Border reinspection at 24,765

The original board artwork exposed 37 ordinary grid edges that adjacent lettering, settlement ink, or other artwork had made look like political borders in the wide-strip measurements. Two correction batches restored the exact prior values at both endpoints. Each direction had its explicit `None` value restored or its later-added border field removed, according to the introducing receipt. The correction preserved the playable-hex verification count and the transport document.

The correction receipts are `campaign-review-20261202-target24197-native_border_restorations.json` and `campaign-review-20261202-target24197-native_border_full_reinspection.json` under `map_batches/`. The broad reinspection signoff and original-art evidence are under `tmp/target24197/` in `parent-reviewed-border-corrections.json` and the context sheets it names. Subsequent positive border signoffs require the matching native pigment and, where applicable, the pattern of repeated segments from UICFB page 4 as well as the reciprocal review checks.
