# coding=utf-8
"""Tests of the main window: creation and a full trend computation on a small data set.

They need QGIS. From the folder above the plugin, run:
    QT_QPA_PLATFORM=offscreen python -m unittest msta.test.test_dialog
"""
import importlib
import os
import sys
import unittest

_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_pkg = os.path.basename(_root)
if os.path.dirname(_root) not in sys.path:
    sys.path.insert(0, os.path.dirname(_root))

utilities = importlib.import_module(f"{_pkg}.test.utilities")
QGIS_APP, CANVAS, IFACE, PARENT = utilities.get_qgis_app()

import math  # noqa: E402
import time  # noqa: E402

from qgis.core import QgsProject, QgsApplication, QgsVectorLayer  # noqa: E402

dialogModule = importlib.import_module(f"{_pkg}.multi_sediment_trend_analysis_dialog")
core = importlib.import_module(f"{_pkg}.mstaCoreClass")
cfg = importlib.import_module(f"{_pkg}.config")
mstaConfig = importlib.import_module(f"{_pkg}.mstaConfig")
mstaVariogramModule = importlib.import_module(f"{_pkg}.mstaVariogram")


class TestDialog(unittest.TestCase):

    def setUp(self):
        self.dialog = dialogModule.mstaDialog(IFACE)

    def tearDown(self):
        if self.dialog.temporaryLayer:
            QgsProject.instance().removeMapLayer(self.dialog.temporaryLayer.id())
        self.dialog.close()
        self.dialog = None

    def test_initial_state(self):
        self.assertEqual(self.dialog.windowTitle(), 'Multi Sediment Trend Analysis')
        self.assertFalse(self.dialog.menuVariables.isEnabled())
        self.assertFalse(self.dialog.actionSetTrend.isEnabled())

    def test_barrier_layers_lines_and_polygons(self):
        # Line and polygon layers are proposed as barriers, visible or not; point layers are not
        utils = importlib.import_module(f"{_pkg}.mstaUtilsClass")
        layers = [QgsVectorLayer(f"{wkb}?crs=EPSG:2154", name, "memory")
                  for wkb, name in [("Point", "pts"), ("LineString", "coast"), ("Polygon", "island")]]
        QgsProject.instance().addMapLayers(layers)
        try:
            QgsProject.instance().layerTreeRoot().findLayer(layers[2].id()).setItemVisibilityChecked(False)
            dlg = utils.SelectBarrierLayerDlg([layers[2]])
            self.assertEqual(set(dlg.checkBoxLayerDict), {layers[1].id(), layers[2].id()})
            self.assertEqual([l.id() for l in dlg.GetBarrierLIst()], [layers[2].id()])
        finally:
            QgsProject.instance().removeMapLayers([l.id() for l in layers])

    def test_compute(self):
        # Four samples on a 10 m grid, M increases to the North-East
        coords = [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (10.0, 10.0)]
        values = [[1.0], [2.0], [2.0], [3.0]]
        d = self.dialog
        d.theVariablesObject, d.points = d.createPointDB(values, ["M"], coords)
        d.temporaryLayer = d.CreateTemporaryLayer(coords, "test", "EPSG:2154")
        for p in d.points:
            p.getVariableByName("M").setSearch(12.0, 12.0, 0.0)
        M = d.points[0].getVariableByName("M")
        d.theExpressionObject = core.mstaComposedTrendCase(core.mstaTrendCase(M, 'inf'))
        d.ComputeMSTA()
        # The computation runs in a background task: wait for the results
        self.assertFalse(d.menuBar().isEnabled())
        start = time.time()
        while d.computeTask is not None and time.time() - start < 30:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertIsNone(d.computeTask, "computation not finished")
        self.assertTrue(d.menuBar().isEnabled())

        feats = {f.id(): f for f in d.temporaryLayer.getFeatures()}
        # From (0, 0): neighbours at North and East are both larger -> azimuth 45
        self.assertAlmostEqual(feats[1]["Angle"], 45.0)
        self.assertEqual(feats[1]["Neigh"], 2)
        # From (10, 10): no larger neighbour
        self.assertEqual(feats[4]["Neigh"], 0)
        self.assertAlmostEqual(feats[4]["Module"], 0.0)
        # From (10, 0): only (10, 10) is larger and within 12 m -> North
        self.assertAlmostEqual(feats[2]["Angle"], 0.0)
        self.assertAlmostEqual(feats[2]["Module"], 0.1)
        # No significance test: PValue is NULL
        self.assertFalse(feats[1]["PValue"])  # NULL (None with QGIS 4, null QVariant with QGIS 3)

        # Same computation with 1/D2 and a permutation test
        d.SetWeighting('1/D2')
        d.permutations = 19
        d.randomSeed = 7
        d.ComputeMSTA()
        start = time.time()
        while d.computeTask is not None and time.time() - start < 30:
            QgsApplication.processEvents()
            time.sleep(0.01)
        feats = {f.id(): f for f in d.temporaryLayer.getFeatures()}
        self.assertAlmostEqual(feats[2]["Module"], 0.01)
        for f in feats.values():
            self.assertTrue(0.05 <= f["PValue"] <= 1.0)
        self.assertIn("seed 7", d.textwidget.toPlainText())

    def test_compute_variogram_weighting(self):
        coords = [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (10.0, 10.0)]
        d = self.dialog
        d.theVariablesObject, d.points = d.createPointDB([[1.0], [2.0], [2.0], [3.0]], ["M"], coords)
        d.temporaryLayer = d.CreateTemporaryLayer(coords, "test", "EPSG:2154")
        for p in d.points:
            p.getVariableByName("M").setSearch(12.0, 12.0, 0.0)
        M = d.points[0].getVariableByName("M")
        d.theExpressionObject = core.mstaComposedTrendCase(core.mstaTrendCase(M, 'inf'))
        # Spherical model, range 40 m towards the North, 20 m towards the East
        d.SetVariogramModel("M", mstaVariogramModule.VariogramModel("spherical", 0.0, 1.0, 40.0, 20.0, 0.0))
        d.SetWeighting('variogram')
        d.ComputeMSTA()
        start = time.time()
        while d.computeTask is not None and time.time() - start < 30:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertIsNone(d.computeTask, "computation not finished")
        feats = {f.id(): f for f in d.temporaryLayer.getFeatures()}
        wN = 1 - (1.5 * 0.25 - 0.5 * 0.25 ** 3)
        wE = 1 - (1.5 * 0.5 - 0.5 * 0.5 ** 3)
        self.assertAlmostEqual(feats[2]["Module"], wN)  # (10, 0) -> (10, 10), North
        self.assertAlmostEqual(feats[1]["Angle"], math.degrees(math.atan2(wE, wN)))
        self.assertIn("Variogram models", d.textwidget.toPlainText())

    def test_variogram_dialog_use_model(self):
        import random
        rnd = random.Random(2)
        coords = [(float(i % 8) * 10, float(i // 8) * 10) for i in range(64)]
        d = self.dialog
        d.theVariablesObject, d.points = d.createPointDB([[(c[0] + c[1]) / 10 + rnd.random()] for c in coords],
                                                         ["M"], coords)
        vdlg = importlib.import_module(f"{_pkg}.mstaVariogramDialog")
        dlg = vdlg.mstaVariogramDlg(d.points, ["M"], d.SetSearchEllipseFromVariogram, None, None, d,
                                    d.SetVariogramModel, d.variogramModels)
        self.assertIsNotNone(dlg.model)
        dlg.useModel()
        self.assertIn("M", d.variogramModels)
        self.assertEqual(d.variogramModels["M"].as_dict(), dlg.model.as_dict())
        self.assertIsNot(d.variogramModels["M"], dlg.model)  # a copy: later manual changes do not apply
        self.assertTrue(dlg.weightingModelLabel.text().startswith("Used:"))
        dlg.close()

    def test_read_layer_null_is_nan(self):
        from qgis.core import QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY
        vl = QgsVectorLayer("point?crs=EPSG:2154&field=M:double&field=name:string", "l", "memory")
        feats = []
        for xy, m in (((0, 0), 1.5), ((1, 1), None), (None, 2.0)):
            f = QgsFeature(vl.fields())
            if xy is not None:
                f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*xy)))
            f["M"] = m
            f["name"] = "a"
            feats.append(f)
        vl.dataProvider().addFeatures(feats)
        coords, data, names = self.dialog.ReadPointLayer(vl)
        self.assertEqual(names, ["M"])          # numeric fields only
        self.assertEqual(coords.shape, (2, 2))  # feature without geometry skipped
        self.assertEqual(data[0, 0], 1.5)
        self.assertTrue(math.isnan(data[1, 0]))  # NULL -> NaN, not 0

    def load_points(self):
        coords = [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (10.0, 10.0)]
        values = [[1.0, 5.0], [2.0, 4.0], [2.0, 4.0], [3.0, 3.0]]
        d = self.dialog
        d.theVariablesObject, d.points = d.createPointDB(values, ["M", "S"], coords)
        d.temporaryLayer = d.CreateTemporaryLayer(coords, "test", "EPSG:2154")
        return d

    def test_configuration_round_trip(self):
        d = self.load_points()
        M, S = d.theVariablesObject
        M.setRange(0.25)
        M.setSearch(12.0, 6.0, 30.0)
        S.setAlias("Sorting")
        d.updatePointsDB(d.theVariablesObject, d.points)
        d.selectedVariableNames = ["M", "S"]
        t1 = core.mstaTrendCase(M, 'inf')
        t2 = core.mstaTrendCase(S, 'sup')
        d.theTrendsList = [t1, t2]
        op = core.mstaOperand(cfg.OPERAND['ou'], t1.getID(), t2.getID(), 0)
        d.theExpressionObject = core.mstaComposedTrendCase([t1, t2], op)
        d.SetWeighting('1/D2')
        d.permutations = 499
        model = mstaVariogramModule.VariogramModel("exponential", 0.1, 2.0, 300.0, 100.0, 45.0)
        self.assertTrue(d.SetVariogramModel("M", model))
        saved = d.GetConfiguration()
        d.variogramModels = {}
        d.SetWeighting('1/D')
        d.permutations = 0
        expressionText = str(d.theExpressionObject)

        # Reset, then load the configuration again (through a JSON file)
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            fileName = os.path.join(tmp, "config.json")
            mstaConfig.saveConfig(fileName, saved)
            loaded = mstaConfig.readConfig(fileName)
        M.setRange(0.0)
        M.setSearch(0.0, 0.0, 0.0)
        S.setAlias("S")
        d.theTrendsList, d.selectedVariableNames = [], []
        d.theExpressionObject = core.mstaComposedTrendCase()
        d.ApplyConfiguration(loaded)

        self.assertEqual(json.dumps(d.GetConfiguration()["variables"]), json.dumps(saved["variables"]))
        self.assertEqual(d.GetWeighting(), '1/D2')
        self.assertEqual(d.permutations, 499)
        self.assertEqual(d.variogramModels["M"].as_dict(), model.as_dict())
        self.assertEqual(d.points[2].getVariableByName("M").getRange(), 0.25)  # applied to the points
        self.assertEqual(d.points[2].getVariableByName("M").getValue(), 2.0)   # values unchanged
        self.assertEqual(d.selectedVariableNames, ["M", "S"])
        self.assertEqual(len(d.theTrendsList), 2)
        self.assertEqual(str(d.theExpressionObject), expressionText)
        self.assertTrue(d.computeMSTA.isEnabled())
        # The expression works: (0,0) -> M larger at both neighbours
        ok, names = d.theExpressionObject.compute(d.points[0], d.points[1], {})
        self.assertTrue(ok)

    def test_configuration_missing_variable(self):
        d = self.load_points()
        bad = {"format": mstaConfig.CONFIG_FORMAT, "version": 1, "variables": [],
               "trends": [{"type": "simple", "id": 1, "left": "X", "right": "X", "comp": "inf"}]}
        with self.assertRaises(ValueError):
            d.ApplyConfiguration(bad)
        self.assertEqual(d.theTrendsList, [])  # nothing changed

    def test_export_geopackage(self):
        import tempfile
        d = self.load_points()
        with tempfile.TemporaryDirectory() as tmp:
            fileName = os.path.join(tmp, "results.gpkg")
            ok, error = d.WriteGeoPackage(d.temporaryLayer, fileName, "results")
            self.assertTrue(ok, error)
            # a second export to the same file replaces the layer
            ok, error = d.WriteGeoPackage(d.temporaryLayer, fileName, "results")
            self.assertTrue(ok, error)
            from qgis.core import QgsVectorLayer
            vl = QgsVectorLayer(f"{fileName}|layername=results", "r", "ogr")
            self.assertTrue(vl.isValid())
            self.assertEqual(vl.featureCount(), 4)
            self.assertIn("Angle", vl.fields().names())
            del vl

    def test_arrow_style(self):
        d = self.load_points()
        symbol = d.temporaryLayer.renderer().symbol()
        self.assertTrue(symbol.symbolLayer(0).path().endswith("arrow04.svg"))


if __name__ == "__main__":
    unittest.main()
