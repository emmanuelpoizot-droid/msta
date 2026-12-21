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

import math  # noqa: E402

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


def memoryLayer(coords, wkb="point"):
    vl = QgsVectorLayer(f"{wkb}?crs=EPSG:2154", "t", "memory")
    feats = []
    for c in coords:
        f = QgsFeature()
        if wkb == "point":
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*c)))
        elif wkb == "polygon":
            f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(*xy) for xy in c]]))
        else:
            f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*xy) for xy in c]))
        feats.append(f)
    vl.dataProvider().addFeatures(feats)
    vl.updateExtents()
    return vl


class TestPointTrend(unittest.TestCase):
    """End to end computation at one point: neighbours, expression, resultant vector."""

    def setUp(self):
        self.M = variable("M", 0.0)
        self.M.setSearch(30.0, 30.0, 0.0)

    def run_case(self, samples, expression, barriers=()):
        # samples: list of (x, y, M); the central point is the first one
        vl = memoryLayer([(x, y) for x, y, _ in samples])
        pts = {}
        for (x, y, m), f in zip(samples, vl.getFeatures()):
            pts[f.id()] = point(f.id(), x, y, M=m)
        central = pts[min(pts)]
        variables = core.getExpressionVariables(expression)
        neighbours, surrounding = core.findNeighbours(central, vl, variables, pts, barriers)
        return core.computePointTrend(central, neighbours, surrounding, expression)

    def single(self, comp):
        return core.mstaComposedTrendCase(core.mstaTrendCase(self.M, comp))

    def test_one_vector_north(self):
        # Only the northern neighbour has a larger value
        r = self.run_case([(0, 0, 1.0), (0, 10, 2.0), (10, 0, 0.5)], self.single('inf'))
        self.assertEqual(r.GetUsedNeighbor(), 1)
        self.assertAlmostEqual(r.GetAzimuth(), 0.0)
        self.assertAlmostEqual(r.GetResultantModule(), 0.1)

    def test_resultant_and_distance_weighting(self):
        # North at 10 m and East at 20 m: vectors weighted by 1/D
        r = self.run_case([(0, 0, 1.0), (0, 10, 2.0), (20, 0, 2.0)], self.single('inf'))
        self.assertEqual(r.GetUsedNeighbor(), 2)
        self.assertAlmostEqual(r.GetAzimuth(), math.degrees(math.atan2(0.05, 0.1)))
        self.assertAlmostEqual(r.GetResultantModule(), math.hypot(0.05, 0.1))

    def test_azimuth_quadrants(self):
        for (x, y), az in (((0, 10), 0.0), ((10, 0), 90.0), ((0, -10), 180.0), ((-10, 0), 270.0)):
            r = self.run_case([(0, 0, 1.0), (x, y, 2.0)], self.single('inf'))
            self.assertAlmostEqual(r.GetAzimuth(), az, msg=(x, y))

    def test_no_vector(self):
        r = self.run_case([(0, 0, 3.0), (0, 10, 2.0)], self.single('inf'))
        self.assertEqual(r.GetUsedNeighbor(), 0)
        self.assertEqual(r.GetResultantModule(), 0.0)
        self.assertEqual(r.GetAzimuth(), 0.0)
        self.assertEqual(r.GetTrendText(), "")

    def test_search_radius(self):
        # The point at 40 m is outside the 30 m search circle
        r = self.run_case([(0, 0, 1.0), (0, 10, 2.0), (40, 0, 2.0)], self.single('inf'))
        self.assertEqual(r.GetUsedNeighbor(), 1)

    def test_barrier(self):
        # A barrier line between the central point and the northern neighbour
        barrier = memoryLayer([[(-5, 5), (5, 5)]], "linestring")
        r = self.run_case([(0, 0, 1.0), (0, 10, 2.0), (10, 0, 2.0)], self.single('inf'), [barrier])
        self.assertEqual(r.GetUsedNeighbor(), 1)
        self.assertAlmostEqual(r.GetAzimuth(), 90.0)

    def test_barrier_polygon(self):
        # A polygon (an island) between the central point and the northern neighbour
        island = memoryLayer([[(-5, 4), (5, 4), (5, 6), (-5, 6), (-5, 4)]], "polygon")
        r = self.run_case([(0, 0, 1.0), (0, 10, 2.0), (10, 0, 2.0)], self.single('inf'), [island])
        self.assertEqual(r.GetUsedNeighbor(), 1)
        self.assertAlmostEqual(r.GetAzimuth(), 90.0)

    def test_or_expression_best_trend(self):
        t1 = core.mstaTrendCase(self.M, 'inf')
        t2 = core.mstaTrendCase(self.M, 'sup')
        op = core.mstaOperand(cfg.OPERAND['ou'], t1.getID(), t2.getID(), 0)
        expr = core.mstaComposedTrendCase([t1, t2], op)
        # Two larger neighbours to the North, one smaller to the East
        r = self.run_case([(0, 0, 1.0), (0, 10, 2.0), (1, 10, 2.0), (10, 0, 0.5)], expr)
        self.assertEqual(r.GetUsedNeighbor(), 3)
        self.assertEqual(r.GetTrendText(), t1.getTrendName())
        self.assertEqual(r.GetTrendCount(t2.getTrendName()), 1)


class TestSearchContext(unittest.TestCase):
    """Spatial index search (used by the background task) gives the same neighbours as the layer search."""

    def test_same_as_layer(self):
        import random
        rnd = random.Random(3)
        coords = [(rnd.uniform(0, 100), rnd.uniform(0, 100)) for _ in range(60)]
        vl = memoryLayer(coords)
        pts = {f.id(): point(f.id(), *c, M=0.0) for c, f in zip(coords, vl.getFeatures())}
        ctx = core.mstaSearchContext(list(pts.values()), vl.crs())
        v = variable("M", 0.0)
        v.setSearch(30.0, 12.0, 35.0)
        for p in pts.values():
            a = sorted(q.getID() for q in v.GetNeiborhoodPoints(vl, p, pts))
            b = sorted(q.getID() for q in v.GetNeiborhoodPoints(ctx, p, pts))
            self.assertEqual(a, b)

    def test_barrier_other_crs(self):
        # Points in EPSG:2154, barrier in EPSG:4326 around the same place: it is reprojected
        from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject
        src = QgsCoordinateReferenceSystem("EPSG:2154")
        dst = QgsCoordinateReferenceSystem("EPSG:4326")
        tr = QgsCoordinateTransform(src, dst, QgsProject.instance())
        x0, y0 = 650000.0, 6860000.0
        a = tr.transform(QgsPointXY(x0 - 50, y0 + 5))
        b = tr.transform(QgsPointXY(x0 + 50, y0 + 5))
        barrier = QgsVectorLayer("linestring?crs=EPSG:4326", "b", "memory")
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromPolylineXY([a, b]))
        barrier.dataProvider().addFeatures([f])
        p0, pN, pE = point(1, x0, y0, M=0.0), point(2, x0, y0 + 10, M=0.0), point(3, x0 + 10, y0, M=0.0)
        ctx = core.mstaSearchContext([p0, pN, pE], src, [barrier])
        self.assertTrue(ctx.crossesBarrier(p0, pN))
        self.assertFalse(ctx.crossesBarrier(p0, pE))

    def test_task_run(self):
        task_mod = importlib.import_module(f"{_pkg}.mstaComputeTask")
        M = variable("M", 0.0)
        M.setSearch(15.0, 15.0, 0.0)
        pts = [point(1, 0, 0, M=1.0), point(2, 0, 10, M=2.0), point(3, 10, 0, M=float("nan"))]
        expr = core.mstaComposedTrendCase(core.mstaTrendCase(M, 'inf'))
        ctx = core.mstaSearchContext(pts)
        task = task_mod.mstaComputeTask(pts, ctx, expr, core.getExpressionVariables(expr))
        self.assertTrue(task.run())
        r = task.results[1]
        # The point with a missing value (NaN) gives no vector
        self.assertEqual(r.GetUsedNeighbor(), 1)
        self.assertAlmostEqual(r.GetAzimuth(), 0.0)
        self.assertEqual(task.results[3].GetUsedNeighbor(), 0)


class TestWeightingAndSignificance(unittest.TestCase):

    def setUp(self):
        self.M = variable("M", 0.0)
        self.M.setSearch(25.0, 25.0, 0.0)
        self.expr = core.mstaComposedTrendCase(core.mstaTrendCase(self.M, 'inf'))

    def test_weighting(self):
        c = point(1, 0, 0, M=1.0)
        nb = [point(2, 0, 10, M=2.0), point(3, 20, 0, M=2.0)]
        expected = {'1/D': (0.1, 0.05), '1/D2': (0.01, 0.0025), 'none': (1.0, 1.0)}
        for key, (n, e) in expected.items():
            r = core.computePointTrend(c, nb, {}, self.expr, key)
            self.assertAlmostEqual(r.GetResultantModule(), math.hypot(n, e), msg=key)
            self.assertAlmostEqual(r.GetAzimuth(), math.degrees(math.atan2(e, n)), msg=key)
        with self.assertRaises(ValueError):
            core.computePointTrend(c, nb, {}, self.expr, '1/D3')

    def grid(self, values):
        pts = []
        for i, v in enumerate(values):
            x, y = (i % 7) * 10.0, (i // 7) * 10.0
            pts.append(point(i + 1, x, y, M=float(v)))
        return pts

    def run_test(self, pts, permutations=199, seed=1):
        ctx = core.mstaSearchContext(pts)
        variables = core.getExpressionVariables(self.expr)
        neighbourIDs, observed = {}, {}
        for p in pts:
            nb, sd = core.findNeighbours(p, ctx, variables)
            neighbourIDs[p.getID()] = [q.getID() for q in nb]
            observed[p.getID()] = core.computePointTrend(p, nb, sd, self.expr).GetResultantModule()
        import numpy as np
        return core.permutationTest(pts, neighbourIDs, self.expr, observed, permutations,
                                    np.random.default_rng(seed))

    def test_gradient_is_significant(self):
        # M increases regularly to the North-East: the vectors of the central points are significant
        pts = self.grid([(i % 7) + (i // 7) for i in range(49)])
        p = self.run_test(pts)
        centre = 7 * 3 + 3 + 1
        self.assertLessEqual(p[centre], 0.05)
        self.assertTrue(all(1.0 / 200 <= v <= 1.0 for v in p.values()))

    def test_reproducible_and_random_field(self):
        import random
        rnd = random.Random(5)
        pts = self.grid([rnd.random() for _ in range(49)])
        p1 = self.run_test(pts, 99, seed=3)
        p2 = self.run_test(pts, 99, seed=3)
        self.assertEqual(p1, p2)
        # No spatial structure: most points are not significant
        self.assertLess(sum(v <= 0.05 for v in p1.values()), 10)

    def test_isolated_point(self):
        pts = [point(1, 0, 0, M=1.0), point(2, 0, 10, M=2.0), point(3, 500, 500, M=0.0)]
        p = self.run_test(pts, 19)
        self.assertEqual(p[3], 1.0)


class TestVariogramWeighting(unittest.TestCase):
    """Each variable is weighted by 1 - gamma(h)/sill of its own model (geometric anisotropy)."""

    def setUp(self):
        self.vm = importlib.import_module(f"{_pkg}.mstaVariogram")
        self.M = variable("M", 0.0)
        self.S = variable("S", 0.0)

    def model(self, a_major, a_minor=None, azimuth=0.0, nugget=0.0):
        return self.vm.VariogramModel("spherical", nugget, 1.0, a_major, a_minor, azimuth)

    def test_isotropic(self):
        expr = core.mstaComposedTrendCase(core.mstaTrendCase(self.M, 'inf'))
        c = point(1, 0, 0, M=1.0)
        nb = [point(2, 0, 10, M=2.0), point(3, 50, 0, M=2.0), point(4, 0, -200, M=2.0)]
        r = core.computePointTrend(c, nb, {}, expr, 'variogram', {"M": self.model(100.0)})
        w10 = 1 - (1.5 * 0.1 - 0.5 * 0.1 ** 3)
        w50 = 1 - (1.5 * 0.5 - 0.5 * 0.5 ** 3)
        self.assertAlmostEqual(r.GetNorthing(), w10)
        self.assertAlmostEqual(r.GetEasting(), w50)
        self.assertEqual(r.GetUsedNeighbor(), 2)  # beyond the range: weight 0, no vector
        with self.assertRaises(ValueError):       # no model for M
            core.computePointTrend(c, nb, {}, expr, 'variogram', {"S": self.model(100.0)})

    def test_geometric_anisotropy(self):
        # major range 100 along the N-S axis, minor range 20 along E-W
        expr = core.mstaComposedTrendCase(core.mstaTrendCase(self.M, 'inf'))
        models = {"M": self.model(100.0, 20.0, 0.0)}
        c = point(1, 0, 0, M=1.0)
        nb = [point(2, 0, 10, M=2.0), point(3, 2, 0, M=2.0), point(4, 30, 0, M=2.0)]
        r = core.computePointTrend(c, nb, {}, expr, 'variogram', models)
        # 10 m along the major axis and 2 m along the minor axis: same reduced distance, same weight
        self.assertAlmostEqual(r.GetNorthing(), r.GetEasting())
        self.assertEqual(r.GetUsedNeighbor(), 2)  # 30 m East is beyond the minor range
        self.assertAlmostEqual(r.GetAzimuth(), 45.0)
        # rotated model (major axis towards the East): the East neighbours weigh more
        r = core.computePointTrend(c, nb, {}, expr, 'variogram', {"M": self.model(100.0, 20.0, 90.0)})
        self.assertGreater(r.GetEasting(), r.GetNorthing())
        self.assertEqual(r.GetUsedNeighbor(), 3)

    def test_separate_weights_and_or(self):
        c = point(1, 0, 0, M=1.0, S=1.0)
        nb = [point(2, 0, 10, M=2.0, S=2.0)]
        models = {"M": self.model(100.0), "S": self.model(20.0)}
        wM = float(models["M"].correlation(10.0))
        wS = float(models["S"].correlation(10.0))
        self.assertGreater(wM, wS)
        tM, tS = core.mstaTrendCase(self.M, 'inf'), core.mstaTrendCase(self.S, 'inf')
        # AND: the smallest weight of the two variables
        expr = core.mstaComposedTrendCase(tM)
        expr.addTrendCase(tS)
        expr.addOperand(core.mstaOperand(cfg.OPERAND['et'], tM.getID(), tS.getID(), 0))
        r = core.computePointTrend(c, nb, {}, expr, 'variogram', models)
        self.assertAlmostEqual(r.GetResultantModule(), wS)
        # OR with only M true: the weight of M
        tM2, tS2 = core.mstaTrendCase(self.M, 'inf'), core.mstaTrendCase(self.S, 'sup')
        expr = core.mstaComposedTrendCase(tM2)
        expr.addTrendCase(tS2)
        expr.addOperand(core.mstaOperand(cfg.OPERAND['ou'], tM2.getID(), tS2.getID(), 0))
        r = core.computePointTrend(c, nb, {}, expr, 'variogram', models)
        self.assertAlmostEqual(r.GetResultantModule(), wM)
        self.assertEqual(r.GetTrendText(), "M < M")
        # the other weightings are unchanged by the models
        r = core.computePointTrend(c, nb, {}, expr, '1/D', models)
        self.assertAlmostEqual(r.GetResultantModule(), 0.1)

    def test_run_computation_and_permutations(self):
        expr = core.mstaComposedTrendCase(core.mstaTrendCase(self.M, 'inf'))
        self.M.setSearch(25.0, 25.0, 0.0)
        pts = [point(i * 7 + j + 1, j * 10.0, i * 10.0, M=float(i + j)) for i in range(7) for j in range(7)]
        ctx = core.mstaSearchContext(pts)
        models = {"M": self.model(40.0, 20.0, 45.0, nugget=0.1)}
        results, p = core.runComputation(pts, ctx, expr, core.getExpressionVariables(expr), 'variogram',
                                         49, 2, _variograms=models)
        centre = 7 * 3 + 3 + 1
        self.assertAlmostEqual(results[centre].GetAzimuth(), 45.0)
        self.assertLessEqual(p[centre], 0.05)
        with self.assertRaises(ValueError):
            core.runComputation(pts, ctx, expr, core.getExpressionVariables(expr), 'variogram')


if __name__ == "__main__":
    unittest.main()
