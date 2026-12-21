# coding=utf-8
"""Tests of the variographic computations (mstaVariogram.py).

They need numpy and scipy only. Outside QGIS, run them with:
    python test/test_variogram.py
"""
import importlib.util
import os
import unittest

import numpy as np

_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mstaVariogram.py")
_spec = importlib.util.spec_from_file_location("mstaVariogram", _path)
mv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mv)


def simulate(n=500, major=600.0, minor=200.0, azimuth=60.0, nugget=0.1, sill=1.0, seed=1):
    """Gaussian field with a spherical covariance and geometric anisotropy."""
    rng = np.random.default_rng(seed)
    x = rng.uniform(0, 3000, n)
    y = rng.uniform(0, 3000, n)
    dx = x[:, None] - x[None, :]
    dy = y[:, None] - y[None, :]
    # rotate into the ellipse frame (u along the major axis, azimuth convention)
    t = np.deg2rad(azimuth)
    u = dx * np.sin(t) + dy * np.cos(t)
    v = dx * np.cos(t) - dy * np.sin(t)
    hr = np.hypot(u / major, v / minor)
    c = sill - nugget
    cov = np.where(hr < 1, c * (1 - 1.5 * hr + 0.5 * hr ** 3), 0.0)
    cov[np.diag_indices(n)] += nugget
    L = np.linalg.cholesky(cov + 1e-9 * np.eye(n))
    z = L @ rng.standard_normal(n)
    return x, y, z


class TestVariogram(unittest.TestCase):

    def test_models(self):
        h = np.array([0.0, 50.0, 100.0, 200.0])
        g = mv.model_values("spherical", h, 0.2, 1.0, 100.0)
        self.assertEqual(g[0], 0.0)
        self.assertAlmostEqual(g[1], 0.2 + 0.8 * (0.75 - 0.0625))
        self.assertAlmostEqual(g[2], 1.0)
        self.assertAlmostEqual(g[3], 1.0)
        # practical range: 95 % of the partial sill at h = a
        self.assertAlmostEqual(mv.model_values("exponential", [100.0], 0, 1, 100.0)[0], 1 - np.exp(-3))
        self.assertAlmostEqual(mv.model_values("gaussian", [100.0], 0, 1, 100.0)[0], 1 - np.exp(-3))

    def test_anisotropic_range(self):
        self.assertAlmostEqual(float(mv.anisotropic_range(30.0, 500, 100, 30.0)), 500)
        self.assertAlmostEqual(float(mv.anisotropic_range(120.0, 500, 100, 30.0)), 100)
        self.assertAlmostEqual(float(mv.anisotropic_range(210.0, 500, 100, 30.0)), 500)

    def test_correlation_weight(self):
        m = mv.VariogramModel("spherical", 0.2, 1.0, 100.0)
        w = m.correlation(np.array([0.0, 50.0, 100.0, 200.0]))
        np.testing.assert_allclose(w, [1.0, 1.0 - (0.2 + 0.8 * 0.6875), 0.0, 0.0])
        # geometric anisotropy: same weight at the same reduced distance
        a = mv.VariogramModel("exponential", 0.0, 2.0, 500.0, 100.0, 30.0)
        self.assertAlmostEqual(float(a.correlation(250.0, 30.0)), float(a.correlation(50.0, 120.0)))
        self.assertAlmostEqual(float(a.correlation(250.0, 210.0)), np.exp(-1.5))
        self.assertGreater(float(a.correlation(100.0, 30.0)), float(a.correlation(100.0, 120.0)))
        # round trip through the configuration dictionary
        b = mv.VariogramModel.from_dict(a.as_dict())
        self.assertEqual((b.model, b.nugget, b.sill, b.range_major, b.range_minor, b.azimuth),
                         (a.model, a.nugget, a.sill, a.range_major, a.range_minor, a.azimuth))
        with self.assertRaises(ValueError):
            mv.VariogramModel.from_dict({"model": "cubic", "sill": 1.0, "range_major": 1.0})
        with self.assertRaises(ValueError):
            mv.VariogramModel.from_dict({"model": "spherical", "nugget": 2.0, "sill": 1.0, "range_major": 1.0})

    def test_experimental_by_hand(self):
        # 3 points on a north-south line, 10 m apart
        x = np.array([0.0, 0.0, 0.0])
        y = np.array([0.0, 10.0, 20.0])
        z = np.array([1.0, 3.0, 2.0])
        ev = mv.experimental_variogram(x, y, z, lag=10.0, max_dist=30.0)
        # class [10, 20[ is empty: pair distances are exactly 10, 10 and 20
        np.testing.assert_array_equal(ev.npairs, [0, 2, 1])
        self.assertAlmostEqual(ev.gamma[1], (0.5 * 4 + 0.5 * 1) / 2)
        self.assertAlmostEqual(ev.gamma[2], 0.5 * 1)
        # the pairs are oriented N-S: none along E-W, all along N (and S = 180)
        self.assertEqual(mv.experimental_variogram(x, y, z, 10, 30, azimuth=90, tolerance=10).npairs.sum(), 0)
        self.assertEqual(mv.experimental_variogram(x, y, z, 10, 30, azimuth=180, tolerance=10).npairs.sum(), 3)

    def test_variogram_map_symmetry(self):
        x, y, z = simulate(n=120)
        ex, ny, g, n = mv.variogram_map(x, y, z, 100.0, 1000.0)
        np.testing.assert_array_equal(n, n[::-1, ::-1])
        self.assertEqual(g.shape, (len(ny), len(ex)))

    def test_fit_isotropic(self):
        x, y, z = simulate(major=500, minor=500, azimuth=0)
        ev = mv.experimental_variogram(x, y, z, 50.0, 1500.0)
        m = mv.fit_model(ev, "spherical")
        self.assertLess(abs(m.range_major - 500) / 500, 0.3)
        self.assertLess(abs(m.sill - 1.0), 0.4)

    def test_fit_anisotropy(self):
        x, y, z = simulate(major=800, minor=250, azimuth=60)
        ev = mv.experimental_variogram(x, y, z, 50.0, 1500.0)
        base, _ = mv.fit_best_model(ev)
        dirs = mv.directional_variograms(x, y, z, 50.0, 1500.0, np.arange(0, 180, 22.5), 22.5)
        an, ranges = mv.fit_anisotropy(dirs, base)
        self.assertLess(mv.angle_difference(an.azimuth, 60.0), 20.0)
        self.assertLess(an.anisotropy_ratio(), 0.6)

    def test_pure_nugget(self):
        rng = np.random.default_rng(3)
        x, y = rng.uniform(0, 1000, (2, 200))
        z = rng.standard_normal(200)
        ev = mv.experimental_variogram(x, y, z, 50.0, 500.0)
        m = mv.fit_model(ev, "spherical")
        self.assertTrue(m.is_pure_nugget() or m.range_major < 60.0)


if __name__ == "__main__":
    unittest.main()
