# -*- coding: utf-8 -*-
"""
/***************************************************************************
 msta
                                 A QGIS plugin
 Mutli-Sediment Trend Analysis
                              -------------------
        copyright            : (C) 2019 by Emmanuel Poizot
        email                : emmanuel.poizot@lecnam.net
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/

Variographic analysis (computation part, no Qt / QGIS dependency).

Only numpy and scipy are used so the module can be tested outside QGIS.

Conventions
-----------
* Directions are geographic azimuths in degrees: 0 = North, 90 = East,
  measured clockwise. A pair of points has no orientation, so directions
  are taken modulo 180 (an azimuth of 30 and one of 210 are the same).
* Coordinates must be projected (metres or any metric unit): distances are
  Euclidean.
* Models are written with the *practical* range ``a``: the model reaches
  (about) 95 % of the sill at ``h = a`` for the exponential and gaussian
  models, and exactly the sill for the spherical model. The range is then
  directly comparable between models and with a search radius.
* ``sill`` is the total sill (nugget + partial sill).
"""

import json
import numpy as np


def least_squares(*args, **kwargs):
    """scipy.optimize.least_squares, imported when a model is fitted: the models themselves
    (used by the variogram weighting of the trend computation) only need numpy."""
    from scipy.optimize import least_squares as ls
    return ls(*args, **kwargs)


MODELS = ("spherical", "exponential", "gaussian")


#############################################################################
# Theoretical models
#############################################################################
def model_values(model, h, nugget, sill, a):
    """Value of the model ``model`` at distances ``h``.

    :param model: one of MODELS
    :param h: distances (array like)
    :param nugget: nugget effect (>= 0)
    :param sill: total sill (nugget + partial sill)
    :param a: practical range (> 0)
    """
    h = np.abs(np.asarray(h, dtype=float))
    c = sill - nugget
    a = max(float(a), 1e-12)
    r = h / a
    if model == "spherical":
        s = np.where(r < 1.0, 1.5 * r - 0.5 * r ** 3, 1.0)
    elif model == "exponential":
        s = 1.0 - np.exp(-3.0 * r)
    elif model == "gaussian":
        s = 1.0 - np.exp(-3.0 * r ** 2)
    else:
        raise ValueError(f"Unknown variogram model: {model}")
    g = nugget + c * s
    # gamma(0) = 0 by definition, the nugget is a discontinuity at the origin
    return np.where(h == 0.0, 0.0, g)


def anisotropic_range(azimuth, major, minor, major_azimuth):
    """Range in direction ``azimuth`` for a geometric anisotropy (ellipse).

    The ellipse has semi-axes ``major`` (along ``major_azimuth``) and
    ``minor`` (perpendicular). Angles in degrees, geographic convention.
    """
    t = np.deg2rad(np.asarray(azimuth, dtype=float) - major_azimuth)
    return major * minor / np.sqrt((minor * np.cos(t)) ** 2 + (major * np.sin(t)) ** 2)


#############################################################################
# Data preparation
#############################################################################
def clean_data(x, y, z):
    """Return x, y, z as float arrays without NaN / inf values."""
    x = np.asarray(x, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    z = np.asarray(z, dtype=float).ravel()
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    return x[ok], y[ok], z[ok]


def pairs(x, y, z):
    """All the pairs (i < j): east and north separations, distance,
    azimuth in [0, 180[ and semi-variance 0.5 * (z_i - z_j)**2."""
    i, j = np.triu_indices(len(x), k=1)
    dx = x[j] - x[i]
    dy = y[j] - y[i]
    d = np.hypot(dx, dy)
    az = np.rad2deg(np.arctan2(dx, dy)) % 180.0
    sv = 0.5 * (z[j] - z[i]) ** 2
    return dx, dy, d, az, sv


def default_parameters(x, y):
    """Reasonable default lag and maximum distance.

    max distance = half of the largest distance between two points,
    lag = max distance / 10 rounded, but not lower than the median distance
    to the nearest neighbour.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    d = np.hypot(x[:, None] - x[None, :], y[:, None] - y[None, :])
    dmax = d.max() / 2.0
    np.fill_diagonal(d, np.inf)
    nn = np.median(d.min(axis=1))
    lag = max(dmax / 10.0, nn)
    return _nice(lag), _nice(dmax)


def _nice(v):
    """Round v to two significant digits."""
    if v <= 0 or not np.isfinite(v):
        return float(v)
    p = 10 ** (np.floor(np.log10(v)) - 1)
    return float(np.round(v / p) * p)


def angle_difference(a, b):
    """Smallest difference between two axial directions (modulo 180), in [0, 90]."""
    d = np.abs((np.asarray(a) - b) % 180.0)
    return np.minimum(d, 180.0 - d)


#############################################################################
# Experimental variograms
#############################################################################
class ExperimentalVariogram:
    """Result of an experimental variogram computation."""

    def __init__(self, lags, gamma, npairs, mean_dist, azimuth=None, tolerance=None,
                 bandwidth=None, lag=None, max_dist=None, variance=None):
        self.lags = lags            # centre of each lag class
        self.gamma = gamma          # semi-variance (NaN if no pair)
        self.npairs = npairs        # number of pairs
        self.mean_dist = mean_dist  # mean distance of the pairs in each class (NaN if no pair)
        self.azimuth = azimuth      # None = omnidirectional
        self.tolerance = tolerance
        self.bandwidth = bandwidth
        self.lag = lag
        self.max_dist = max_dist
        self.variance = variance    # sample variance of the data

    def is_directional(self):
        return self.azimuth is not None

    def label(self):
        if self.azimuth is None:
            return "Omnidirectional"
        return f"Azimuth {self.azimuth:g}° ± {self.tolerance:g}°"

    def valid(self, min_pairs=1):
        """Mask of the classes holding at least ``min_pairs`` pairs."""
        return (self.npairs >= max(min_pairs, 1)) & np.isfinite(self.gamma)

    def to_csv(self):
        lines = ["# " + self.label(),
                 "lag_centre;mean_distance;gamma;n_pairs"]
        for l, md, g, n in zip(self.lags, self.mean_dist, self.gamma, self.npairs):
            lines.append(f"{l:.6g};{md:.6g};{g:.6g};{int(n)}")
        return "\n".join(lines)


def experimental_variogram(x, y, z, lag, max_dist, azimuth=None, tolerance=22.5,
                           bandwidth=None, _pairs=None):
    """Experimental (Matheron) semi-variogram.

    :param lag: width of the distance classes
    :param max_dist: maximum distance taken into account
    :param azimuth: None for an omnidirectional variogram, otherwise the
        direction (geographic azimuth, degrees)
    :param tolerance: half angular tolerance around ``azimuth`` (degrees)
    :param bandwidth: optional maximum distance of a pair to the direction
        axis (same unit as the coordinates); None = no limit
    """
    x, y, z = clean_data(x, y, z)
    if lag <= 0 or max_dist <= 0:
        raise ValueError("Lag and maximum distance must be positive")
    if len(z) < 3:
        raise ValueError("At least 3 points are needed")
    dx, dy, d, az, sv = _pairs if _pairs is not None else pairs(x, y, z)
    nlags = int(np.ceil(max_dist / lag - 1e-9))
    keep = (d > 0) & (d <= max_dist)
    if azimuth is not None:
        diff = angle_difference(az, azimuth % 180.0)
        keep &= diff <= tolerance + 1e-9
        if bandwidth is not None and bandwidth > 0:
            keep &= d * np.sin(np.deg2rad(diff)) <= bandwidth
    k = np.minimum((d[keep] / lag).astype(int), nlags - 1)
    npairs = np.bincount(k, minlength=nlags).astype(int)
    sum_sv = np.bincount(k, weights=sv[keep], minlength=nlags)
    sum_d = np.bincount(k, weights=d[keep], minlength=nlags)
    with np.errstate(invalid="ignore", divide="ignore"):
        gamma = np.where(npairs > 0, sum_sv / npairs, np.nan)
        mean_dist = np.where(npairs > 0, sum_d / npairs, np.nan)
    lags = (np.arange(nlags) + 0.5) * lag
    return ExperimentalVariogram(lags, gamma, npairs, mean_dist, azimuth=azimuth,
                                 tolerance=tolerance if azimuth is not None else None,
                                 bandwidth=bandwidth, lag=lag, max_dist=max_dist,
                                 variance=float(np.var(z, ddof=1)))


def directional_variograms(x, y, z, lag, max_dist, directions, tolerance, bandwidth=None):
    """List of experimental variograms, one per direction."""
    x, y, z = clean_data(x, y, z)
    p = pairs(x, y, z)
    return [experimental_variogram(x, y, z, lag, max_dist, azimuth=a, tolerance=tolerance,
                                   bandwidth=bandwidth, _pairs=p) for a in directions]


def variogram_map(x, y, z, lag, max_dist):
    """Variogram map (variogram surface).

    Pairs are binned on a square grid of cell size ``lag`` according to
    their separation vector (east, north); each pair is used with both
    orientations, so the map is centro-symmetric.

    :returns: (east cell centres, north cell centres, gamma[north, east], npairs[north, east])
    """
    x, y, z = clean_data(x, y, z)
    dx, dy, d, az, sv = pairs(x, y, z)
    n = int(np.ceil(max_dist / lag - 1e-9))
    edges = (np.arange(-n, n + 1)) * lag
    # cells are centred on 0: shift the edges by half a lag
    edges = np.concatenate([edges - lag / 2.0, [edges[-1] + lag / 2.0]])
    ex = np.concatenate([dx, -dx])
    ny = np.concatenate([dy, -dy])
    s = np.concatenate([sv, sv])
    cnt, _, _ = np.histogram2d(ny, ex, bins=[edges, edges])
    tot, _, _ = np.histogram2d(ny, ex, bins=[edges, edges], weights=s)
    with np.errstate(invalid="ignore", divide="ignore"):
        g = np.where(cnt > 0, tot / cnt, np.nan)
    centres = (edges[:-1] + edges[1:]) / 2.0
    return centres, centres, g, cnt.astype(int)


#############################################################################
# Model fitting
#############################################################################
class VariogramModel:
    """A fitted (or manually set) variogram model, possibly anisotropic."""

    def __init__(self, model="spherical", nugget=0.0, sill=1.0, range_major=1.0,
                 range_minor=None, azimuth=0.0, use_nugget=True):
        self.model = model
        self.nugget = float(nugget) if use_nugget else 0.0
        self.sill = float(sill)
        self.range_major = float(range_major)
        self.range_minor = float(range_major if range_minor is None else range_minor)
        self.azimuth = float(azimuth) % 180.0
        self.use_nugget = use_nugget
        self.cost = None   # residual of the fit, if fitted

    def is_isotropic(self):
        return np.isclose(self.range_major, self.range_minor)

    def anisotropy_ratio(self):
        return self.range_minor / self.range_major if self.range_major > 0 else np.nan

    def range_in(self, azimuth):
        """Range in a direction (None = omnidirectional → major range if isotropic,
        otherwise the geometric mean of the two ranges)."""
        if azimuth is None:
            if self.is_isotropic():
                return self.range_major
            return float(np.sqrt(self.range_major * self.range_minor))
        return float(anisotropic_range(azimuth, self.range_major, self.range_minor, self.azimuth))

    def __call__(self, h, azimuth=None):
        return model_values(self.model, h, self.nugget, self.sill, self.range_in(azimuth))

    def correlation(self, h, azimuth=None):
        """Spatial correlation 1 - gamma(h) / sill, in [0, 1], used to weight the trend vectors.

        With a geometric anisotropy, ``azimuth`` (geographic, degrees) is the direction of the
        pair: the model is evaluated with the range of that direction, which is the same as the
        isotropic model at the reduced distance h * range_major / range(azimuth).
        It is 1 at h = 0, 1 - nugget / sill just after the origin and (about) 0 beyond the range.
        """
        if self.sill <= 0:
            return np.zeros_like(np.asarray(h, dtype=float))
        return np.clip(1.0 - self(h, azimuth) / self.sill, 0.0, 1.0)

    @classmethod
    def from_dict(cls, d):
        """Model from the dictionary of as_dict() (configuration file)."""
        if d.get("model") not in MODELS:
            raise ValueError(f"Unknown variogram model: {d.get('model')}")
        nugget = float(d.get("nugget", 0.0))
        m = cls(d["model"], nugget, float(d["sill"]), float(d["range_major"]),
                float(d.get("range_minor", d["range_major"])), float(d.get("azimuth_major", 0.0)),
                bool(d.get("use_nugget", nugget > 0.0)))
        if m.sill <= 0 or m.range_major <= 0 or m.range_minor <= 0 or m.nugget < 0 or m.nugget > m.sill:
            raise ValueError(f"Invalid variogram model: {d}")
        return m

    def is_pure_nugget(self, threshold=0.05):
        """True when the structured part is negligible (no spatial structure):
        the range is then meaningless."""
        return self.sill <= 0 or (self.sill - self.nugget) <= threshold * self.sill

    def warnings(self, max_dist=None):
        """List of messages about the reliability of the model."""
        w = []
        if self.is_pure_nugget():
            w.append("Pure nugget effect: no spatial structure detected, the range is not meaningful.")
        if max_dist and self.range_major > max_dist:
            w.append(f"The range ({self.range_major:.4g}) exceeds the maximum distance of the "
                     f"variogram ({max_dist:g}): it is extrapolated (possible drift / trend).")
        return w

    def as_dict(self):
        return {"model": self.model,
                "nugget": self.nugget,
                "sill": self.sill,
                "partial_sill": self.sill - self.nugget,
                "range_major": self.range_major,
                "range_minor": self.range_minor,
                "azimuth_major": self.azimuth,
                "anisotropy_ratio": self.anisotropy_ratio(),
                "use_nugget": bool(self.use_nugget)}

    def __repr__(self):
        txt = (f"{self.model} model: nugget = {self.nugget:.4g}, sill = {self.sill:.4g}, ")
        if self.is_isotropic():
            return txt + f"range = {self.range_major:.4g}"
        return txt + (f"major range = {self.range_major:.4g} (azimuth {self.azimuth:.1f}°), "
                      f"minor range = {self.range_minor:.4g}, ratio = {self.anisotropy_ratio():.2f}")


def _weights(ev, mask, weighting):
    n = ev.npairs[mask].astype(float)
    h = ev.mean_dist[mask]
    if weighting == "npairs":
        return np.sqrt(n)
    if weighting == "npairs/h2":
        return np.sqrt(n) / np.maximum(h, 1e-12)
    return np.ones_like(n)   # "equal"


def fit_model(ev, model="spherical", use_nugget=True, min_pairs=5, weighting="cressie",
              fixed_nugget=None, fixed_sill=None):
    """Fit a model on an experimental variogram by weighted least squares.

    :param weighting: "cressie" (Cressie 1985, sqrt(N) * (gamma_exp/gamma_mod - 1)),
        "npairs", "npairs/h2" or "equal"
    :param fixed_nugget / fixed_sill: when given, these parameters are not fitted
        (used to fit the range only, e.g. for directional variograms)
    :returns: VariogramModel (cost attribute set) or None if not enough classes
    """
    mask = ev.valid(min_pairs)
    h = ev.mean_dist[mask]
    g = ev.gamma[mask]
    if mask.sum() < 3:
        return None
    n = ev.npairs[mask].astype(float)
    gmax = float(np.nanmax(g))
    var = ev.variance if ev.variance and np.isfinite(ev.variance) else gmax
    top = max(gmax, var)

    fit_nugget = use_nugget and fixed_nugget is None
    fit_sill = fixed_sill is None

    def unpack(p):
        k = 0
        if fit_nugget:
            c0 = p[k]; k += 1
        else:
            c0 = fixed_nugget if (use_nugget and fixed_nugget is not None) else 0.0
        if fit_sill:
            c = p[k]; k += 1
        else:
            c = max(fixed_sill - c0, 0.0)
        a = p[k]
        return c0, c, a

    def residuals(p):
        c0, c, a = unpack(p)
        gm = model_values(model, h, c0, c0 + c, a)
        if weighting == "cressie":
            return np.sqrt(n) * (g / np.maximum(gm, 1e-12 * top) - 1.0)
        return _weights(ev, mask, weighting) * (gm - g)

    lo, hi = [], []
    if fit_nugget:
        lo.append(0.0); hi.append(top)
    if fit_sill:
        lo.append(0.0); hi.append(3.0 * top)
    hmax = ev.max_dist if ev.max_dist else float(np.max(h))
    lo.append(min(h) * 0.1); hi.append(3.0 * hmax)

    best = None
    for a0 in (0.25, 0.5, 0.75, 1.0):
        for n0 in ((0.0, 0.5 * g[0]) if fit_nugget else (None,)):
            p0 = []
            if fit_nugget:
                p0.append(min(n0, top * 0.99))
            if fit_sill:
                p0.append(max(var - (n0 or 0.0), top * 0.05))
            p0.append(a0 * hmax)
            p0 = np.clip(p0, np.array(lo) + 1e-12, np.array(hi) - 1e-12)
            try:
                r = least_squares(residuals, p0, bounds=(lo, hi))
            except (ValueError, FloatingPointError):
                continue
            if best is None or r.cost < best.cost:
                best = r
    if best is None:
        return None
    c0, c, a = unpack(best.x)
    m = VariogramModel(model, nugget=c0, sill=c0 + c, range_major=a, use_nugget=use_nugget)
    m.cost = float(best.cost)
    return m


def fit_best_model(ev, use_nugget=True, min_pairs=5, weighting="cressie", models=MODELS):
    """Fit every model and return (best model, {model name: fitted model}).

    Models are compared with the same (unweighted) sum of squares so that
    the cost does not depend on the weighting scheme.
    """
    results = {}
    best, best_sse = None, np.inf
    mask = ev.valid(min_pairs)
    for name in models:
        m = fit_model(ev, name, use_nugget, min_pairs, weighting)
        if m is None:
            continue
        results[name] = m
        sse = float(np.sum((m(ev.mean_dist[mask]) - ev.gamma[mask]) ** 2))
        if sse < best_sse:
            best, best_sse = m, sse
    return best, results


def fit_anisotropy(directional, base_model, min_pairs=5, weighting="cressie"):
    """Geometric anisotropy from directional variograms.

    The nugget and the sill are kept from ``base_model`` (usually the model
    fitted on the omnidirectional variogram); only the range is fitted in
    each direction. An ellipse is then fitted to the directional ranges.

    :returns: (VariogramModel with major/minor ranges and azimuth,
               list of (azimuth, fitted range or NaN))
    """
    ranges = []
    for ev in directional:
        m = fit_model(ev, base_model.model, base_model.use_nugget, min_pairs, weighting,
                      fixed_nugget=base_model.nugget, fixed_sill=base_model.sill)
        ranges.append((ev.azimuth % 180.0, m.range_major if m is not None else np.nan))
    az = np.array([r[0] for r in ranges])
    rg = np.array([r[1] for r in ranges])
    ok = np.isfinite(rg)
    aniso = VariogramModel(base_model.model, base_model.nugget, base_model.sill,
                           base_model.range_major, base_model.range_major, 0.0,
                           base_model.use_nugget)
    if ok.sum() < 3:
        return aniso, ranges
    az, rg = az[ok], rg[ok]
    i = int(np.argmax(rg))
    j = int(np.argmin(rg))

    def residuals(p):
        return anisotropic_range(az, p[0], p[1], p[2]) - rg

    # The axes of the ellipse cannot exceed the largest directional range
    p0 = [rg[i], max(rg[j], 1e-6 * rg[i]), az[i]]
    lo = [1e-12, 1e-12, az[i] - 90.0]
    hi = [rg.max() * (1 + 1e-9), rg.max() * (1 + 1e-9), az[i] + 90.0]
    p0 = np.clip(p0, np.array(lo) + 1e-12, np.array(hi) - 1e-12)
    r = least_squares(residuals, p0, bounds=(lo, hi))
    major, minor, azimuth = r.x
    if minor > major:     # the optimiser may swap the axes
        major, minor, azimuth = minor, major, azimuth + 90.0
    aniso.range_major = float(major)
    aniso.range_minor = float(minor)
    aniso.azimuth = float(azimuth) % 180.0
    return aniso, ranges


#############################################################################
# Export
#############################################################################
def report(variable, ev, model, directional=None, directional_ranges=None, factor=1.0):
    """Human readable report of the analysis (plain text)."""
    lines =[f"MSTA - variographic analysis of variable: {variable}", ""]
    lines.append(f"Sample variance: {ev.variance:.6g}")
    lines.append(f"Lag: {ev.lag:g}   Maximum distance: {ev.max_dist:g}")
    lines.append(f"Experimental variogram: {ev.label()}")
    if ev.bandwidth:
        lines.append(f"Bandwidth: {ev.bandwidth:g}")
    lines.append("")
    if model is not None:
        lines.append("Model (geographic azimuth, 0 = North, clockwise):")
        for k, v in model.as_dict().items():
            lines.append(f"  {k}: {v:.6g}" if isinstance(v, float) else f"  {k}: {v}")
        lines.append("")
        lines.append("Search ellipse derived from the model"
                     + (f" (ranges x {factor:g})" if factor != 1.0 else "") + ":")
        if model.is_isotropic():
            lines.append(f"  circle, Dg = {model.range_major * factor:.6g}")
        else:
            lines.append(f"  semi-major axis: {model.range_major * factor:.6g}")
            lines.append(f"  semi-minor axis: {model.range_minor * factor:.6g}")
            lines.append(f"  direction: {int(round(model.azimuth)) % 180}")
        lines.append("")
    if directional_ranges:
        lines.append("Directional ranges (range fitted with nugget and sill fixed):")
        for a, r in directional_ranges:
            lines.append(f"  azimuth {a:6.1f}: " + (f"{r:.6g}" if np.isfinite(r) else "not fitted"))
        lines.append("")
    lines.append("Experimental values")
    lines.append(ev.to_csv())
    for d in directional or []:
        lines.append("")
        lines.append(d.to_csv())
    return "\n".join(lines)


def parameters_json(variable, ev, model, directional_ranges=None, factor=1.0):
    """Machine readable parameters (JSON string)."""
    out = {"variable": variable,
           "variance": ev.variance,
           "lag": ev.lag,
           "max_distance": ev.max_dist,
           "experimental": {"direction": ev.label(),
                            "lags": ev.lags.tolist(),
                            "mean_distance": [None if not np.isfinite(v) else v for v in ev.mean_dist],
                            "gamma": [None if not np.isfinite(v) else v for v in ev.gamma],
                            "npairs": ev.npairs.tolist()},
             "model": model.as_dict() if model is not None else None,
             "search_ellipse": None if model is None else
                 {"major": model.range_major * factor, "minor": model.range_minor * factor,
                  "direction": 0 if model.is_isotropic() else int(round(model.azimuth)) % 180,
                  "factor": factor},
             "directional_ranges": None if not directional_ranges else
                 [{"azimuth": a, "range": (r if np.isfinite(r) else None)} for a, r in directional_ranges]}
    return json.dumps(out, indent=2)
