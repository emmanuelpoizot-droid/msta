# MSTA — Multi-Sediment Trend Analysis (QGIS plugin)

MSTA detects sediment transport pathways from the spatial distribution of sediment parameters
measured at sampling sites. It extends the Grain-Size Trend Analysis (GSTA, Gao and Collins) to any
number of user-defined variables and trend cases.

Works with QGIS 3.16+ and QGIS 4 (Qt6). Requires numpy; the variographic analysis also needs scipy
and matplotlib (shipped with most QGIS installers).

## Workflow

1. **File > Import dataset**: point layer or text/CSV file. NULL or empty values are missing values
   (never read as 0).
2. **Variables**: alias, unit, ± tolerance and search area (circle or ellipse) of each variable.
   **Variables > Variographic analysis** fits a variogram, sets the search ellipse and can keep the
   model for the variogram weighting.
3. **Trends**: trend cases (`A < B`, GSTA cases FB-, CB+...). Two values are *equal* when their
   ± tolerance intervals overlap, otherwise one is lower than the other.
4. **Expressions > Build**: combination of the trend cases with AND, OR, XOR.
5. **Run**: barrier layers, distance weighting (1/D, 1/D², none, variogram models), significance test (number of
   permutations), then **Compute**. The computation runs in a QGIS background task.
6. Results in the temporary layer, drawn as arrows: `Angle` (azimuth of the resultant vector,
   0 = North, clockwise), `Module`, `Trends` (best trend case), `Scores`, `Neigh` and `PValue`.
   **Run > Export results to GeoPackage** saves them.

**File > Save configuration / Load configuration** keep all the settings of steps 2 to 5 in a JSON
file. The same file is used by the Processing algorithm **MSTA > Trend analysis from a
configuration** (graphical modeler, batch mode, `processing.run("msta:trendanalysis", {...})`).

### Variogram weighting

With **Run > Distance weighting > Variogram models (per variable)**, each variable is weighted
separately by its own variogram model, instead of a function of the distance alone. In the
variographic analysis, fit (or adjust by hand) the model of each variable of the expression, then
click **Use the model for the variogram weighting**.

* For a couple of points at distance h, the weight of the variable v is the spatial correlation
  `w_v = 1 - γ_v(h) / sill_v`: 1 at the origin, `1 - nugget/sill` just after it, 0 beyond the range.
* Geometric anisotropy: the model is evaluated with the range of the direction of the couple
  (ellipse of the major and minor ranges), i.e. at the reduced distance
  `h × range_major / range(direction)`. A neighbour along the major axis weighs more than one at the
  same distance along the minor axis.
* The weights then follow the expression: a simple trend case has the weight of its variable,
  `AND` keeps the smallest weight of its two sides (a GSTA case FB- is only as reliable as its least
  correlated parameter), `OR` the largest weight of the true side(s), `XOR` the weight of the true side.
* A couple whose weight is 0 (beyond the range in its direction) gives no vector. A strong
  anisotropy keeps few neighbours in the minor direction: the resultant vector then follows the
  direction of the largest continuity, which should be kept in mind when interpreting the results.

The models are saved in the configuration (`variograms`) and used by the Processing algorithm.

### Significance test

Monte Carlo permutation test of the module at each point: the values of the samples (all variables
of a sample together) are permuted between the sample locations, the neighbourhoods are unchanged.
`PValue = (1 + number of permutations with a module ≥ observed) / (1 + permutations)`.
The random seed is written in the log and can be fixed in the configuration.

## Development

Tests (QGIS Python, from the folder above the plugin):

    QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s msta/test -t .

They run on GitHub Actions with QGIS 3.40, 3.44 and 4.4. `scripts/package.sh` builds the zip for
plugins.qgis.org. Translations: `i18n/msta_fr.ts`, compiled with `lrelease` into `i18n/msta_fr.qm`.

License: GPL v2 or later.
