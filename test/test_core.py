# coding=utf-8
"""Tests of the trend computation core (mstaCoreClass.py).

They need QGIS (qgis.core) and numpy. From the folder above the plugin, run:
    python -m unittest msta.test.test_core
or, from the plugin folder:
    python test/test_core.py
"""
import importlib
import os
import sys
import unittest

_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_pkg = os.path.basename(_root)
if os.path.dirname(_root) not in sys.path:
    sys.path.insert(0, os.path.dirname(_root))

from qgis.core import QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY  # noqa: E402

core = importlib.import_module(f"{_pkg}.mstaCoreClass")
cfg = importlib.import_module(f"{_pkg}.config")


def variable(name, value, rng=0.0, unit=None):
    v = core.mstaVariable()
    v.setName(name)
    v.setAlias(name)
    if unit:
        v.setUnit(unit)
    v.setValue(value)
    v.setRange(float(rng))
    return v


def point(pid, x, y, **values):
    p = core.mstaPoint(x, y)
    p.setID(pid)
    p.setVariables([variable(n, v) for n, v in values.items()])
    return p


class TestVariableComparisons(unittest.TestCase):

    def test_no_range_is_strict(self):
        a, b = variable("M", 2.0), variable("M", 1.0)
        self.assertTrue(a > b)
        self.assertFalse(a < b)
        self.assertFalse(a == b)
        self.assertTrue(a != b)
        self.assertTrue(variable("M", 1.0) == variable("M", 1.0))

    def test_range_overlap_is_equal(self):
        # [1.9, 2.1] and [1.95, 2.15] overlap
        a, b = variable("M", 2.0, 0.1), variable("M", 2.05, 0.1)
        self.assertTrue(a == b)
        self.assertFalse(a < b)
        self.assertFalse(a > b)

    def test_exclusive_and_complete(self):
        # For any pair, exactly one of <, ==, > is true
        for d in (-1.0, -0.21, -0.2, -0.1, 0.0, 0.1, 0.2, 0.21, 1.0):
            a, b = variable("M", 1.0, 0.1), variable("M", 1.0 + d, 0.1)
            self.assertEqual(sum([a < b, a == b, a > b]), 1, d)

    def test_compare_by_name(self):
        self.assertTrue(variable("Mean", 1.0) == "Mean")

    def test_arithmetic(self):
        a, b = variable("A", 6.0, 0.1), variable("B", 2.0, 0.2)
        s = a + b
        self.assertAlmostEqual(s.getValue(), 8.0)
        self.assertAlmostEqual(s.getRange(), 0.3)
        d = a - b
        self.assertAlmostEqual(d.getValue(), 4.0)
        self.assertAlmostEqual(d.getRange(), 0.3)
        self.assertAlmostEqual(a.getRange(), 0.1)  # operands unchanged
        m = a * b
        self.assertAlmostEqual(m.getValue(), 12.0)
        self.assertAlmostEqual(m.getRange(), 2.0 * 0.1 + 6.0 * 0.2)
        q = a / b
        self.assertAlmostEqual(q.getValue(), 3.0)
        self.assertAlmostEqual(q.getRange(), (0.1 + 3.0 * 0.2) / 2.0)
        self.assertEqual(q.getName(), "A/B")
        self.assertEqual(q.getUnit(), a.getUnit())

    def test_arithmetic_units(self):
        a = variable("A", 1.0, unit=cfg.UNIT['phi'])
        b = variable("B", 1.0, unit=cfg.UNIT['percent'])
        with self.assertRaises(TypeError):
            a + b


class TestTrendCase(unittest.TestCase):

    def trend(self, comp, rng=0.0):
        v = variable("M", 0.0, rng)
        return core.mstaTrendCase([v, v], comp)

    def test_tolerance_used_in_trend(self):
        c = point(1, 0, 0, M=2.0)
        n = point(2, 1, 0, M=2.05)
        for p in (c, n):
            p.getVariableByName("M").setRange(0.1)
        self.assertFalse(self.trend('inf').compute(c, n, {})[0])
        self.assertTrue(self.trend('eq').compute(c, n, {})[0])
        for p in (c, n):
            p.getVariableByName("M").setRange(0.0)
        self.assertTrue(self.trend('inf').compute(c, n, {})[0])
        self.assertFalse(self.trend('eq').compute(c, n, {})[0])

    def test_trend_names(self):
        c = point(1, 0, 0, M=1.0)
        n = point(2, 1, 0, M=2.0)
        ok, names = self.trend('inf').compute(c, n, {})
        self.assertTrue(ok)
        self.assertEqual(len(names), 1)


class TestNeighbourhood(unittest.TestCase):

    def layer(self, coords, ids):
        vl = QgsVectorLayer("point?crs=EPSG:2154", "t", "memory")
        feats = []
        for (x, y) in coords:
            f = QgsFeature()
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
            feats.append(f)
        vl.dataProvider().addFeatures(feats)
        vl.updateExtents()
        # delete the features whose ID is not wanted, to get non contiguous IDs
        keep = set(ids)
        vl.dataProvider().deleteFeatures([f.id() for f in vl.getFeatures() if f.id() not in keep])
        return vl

    def test_circle_and_non_contiguous_ids(self):
        coords = [(0, 0), (5, 0), (50, 0), (0, 8), (3, 3)]
        vl = self.layer(coords, [1, 2, 3, 5])   # feature 4 deleted
        pts = {i + 1: point(i + 1, x, y, M=0.0) for i, (x, y) in enumerate(coords) if i + 1 != 4}
        v = variable("M", 0.0)
        v.setSearch(10.0, 10.0, 0.0)
        found = sorted(p.getID() for p in v.GetNeiborhoodPoints(vl, pts[1], pts))
        self.assertEqual(found, [2, 5])
        # A list of points is accepted too
        found = sorted(p.getID() for p in v.GetNeiborhoodPoints(vl, pts[1], list(pts.values())))
        self.assertEqual(found, [2, 5])

    def test_ellipse_direction(self):
        # Ellipse 20 x 2 oriented North (azimuth 0): only the point to the North is inside
        coords = [(0, 0), (0, 15), (15, 0)]
        vl = self.layer(coords, [1, 2, 3])
        pts = {i + 1: point(i + 1, x, y, M=0.0) for i, (x, y) in enumerate(coords)}
        v = variable("M", 0.0)
        v.setSearch(20.0, 2.0, 0.0)
        self.assertEqual([p.getID() for p in v.GetNeiborhoodPoints(vl, pts[1], pts)], [2])
        v.setSearch(20.0, 2.0, 90.0)
        self.assertEqual([p.getID() for p in v.GetNeiborhoodPoints(vl, pts[1], pts)], [3])


if __name__ == "__main__":
    unittest.main()
