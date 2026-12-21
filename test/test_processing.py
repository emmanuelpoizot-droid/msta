# coding=utf-8
"""Test of the Processing algorithm "Trend analysis from a configuration".

From the folder above the plugin:
    QT_QPA_PLATFORM=offscreen python -m unittest msta.test.test_processing
"""
import importlib
import json
import os
import sys
import tempfile
import unittest

_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_pkg = os.path.basename(_root)
if os.path.dirname(_root) not in sys.path:
    sys.path.insert(0, os.path.dirname(_root))

utilities = importlib.import_module(f"{_pkg}.test.utilities")
QGIS_APP, CANVAS, IFACE, PARENT = utilities.get_qgis_app()

from qgis.core import (QgsApplication, QgsProcessingContext, QgsProcessingFeedback, QgsProject,  # noqa: E402
                       QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY)

mstaProcessing = importlib.import_module(f"{_pkg}.mstaProcessing")
mstaConfig = importlib.import_module(f"{_pkg}.mstaConfig")


class TestProcessing(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.provider = mstaProcessing.mstaProvider()
        QgsApplication.processingRegistry().addProvider(cls.provider)

    @classmethod
    def tearDownClass(cls):
        QgsApplication.processingRegistry().removeProvider(cls.provider)

    def layer(self):
        vl = QgsVectorLayer("point?crs=EPSG:2154&field=M:double&field=Angle:double", "samples", "memory")
        feats = []
        for (x, y), m in (((0, 0), 1.0), ((10, 0), 2.0), ((0, 10), 2.0), ((10, 10), 3.0), ((5, 5), None)):
            f = QgsFeature(vl.fields())
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
            f["M"] = m
            feats.append(f)
        vl.dataProvider().addFeatures(feats)
        return vl

    def config(self, tmp, options=None, variograms=None):
        conf = {"format": mstaConfig.CONFIG_FORMAT, "version": 1,
                "variables": [{"name": "M", "alias": "M", "unit": "%", "range": 0.0, "dg": 12.0,
                               "search": {"major": 12.0, "minor": 12.0, "direction": 0.0}}],
                "selected": ["M"],
                "trends": [{"type": "simple", "id": 1, "left": "M", "right": "M", "comp": "inf"}],
                "expression": {"type": "composed", "id": 2, "gsta": False, "main": False,
                               "trends": [{"type": "simple", "id": 1, "left": "M", "right": "M", "comp": "inf"}],
                               "operands": []},
                "barriers": [], "options": options or {}}
        if variograms is not None:
            conf["variograms"] = variograms
        fileName = os.path.join(tmp, "conf.json")
        with open(fileName, "w") as f:
            json.dump(conf, f)
        return fileName

    def run_alg(self, params):
        alg = QgsApplication.processingRegistry().createAlgorithmById("msta:trendanalysis")
        self.assertIsNotNone(alg)
        context = QgsProcessingContext()
        context.setProject(QgsProject.instance())
        feedback = QgsProcessingFeedback()
        results, ok = alg.run(params, context, feedback)
        self.assertTrue(ok)
        out = context.takeResultLayer(results["OUTPUT"])  # keep the layer after the context
        return {round(f.geometry().asPoint().x()) * 100 + round(f.geometry().asPoint().y()): f
                for f in out.getFeatures()}, out

    def test_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            feats, out = self.run_alg({"INPUT": self.layer(), "CONFIG": self.config(tmp),
                                       "OUTPUT": "memory:"})
        names = out.fields().names()
        self.assertIn("Angle_1", names)   # "Angle" is already an input field
        self.assertIn("PValue", names)
        f = feats[0]
        self.assertAlmostEqual(f["Angle_1"], 45.0)
        self.assertEqual(f["Neigh"], 2)
        self.assertEqual(feats[1010]["Neigh"], 0)
        self.assertFalse(feats[505]["Neigh"])  # NULL value: no vector
        self.assertFalse(f["PValue"])          # no test: NULL

    def test_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = self.config(tmp, {"weighting": "1/D2", "permutations": 19, "seed": 4})
            feats, _ = self.run_alg({"INPUT": self.layer(), "CONFIG": conf, "OUTPUT": "memory:"})
            self.assertAlmostEqual(feats[1000]["Module"], 0.01)  # (10, 0) -> (10, 10), 1/D2
            self.assertTrue(0.05 <= feats[0]["PValue"] <= 1.0)
            # The weighting parameter overrides the configuration (index 3: none, unit vectors)
            feats, _ = self.run_alg({"INPUT": self.layer(), "CONFIG": conf, "WEIGHTING": 3,
                                     "PERMUTATIONS": 0, "OUTPUT": "memory:"})
            self.assertAlmostEqual(feats[1000]["Module"], 1.0)
            self.assertFalse(feats[0]["PValue"])


    def test_variogram_weighting(self):
        # Spherical model, range 20 m along N-S and 10 m along E-W: weight 1 - (1.5 r - 0.5 r^3)
        model = {"model": "spherical", "nugget": 0.0, "sill": 1.0, "range_major": 20.0,
                 "range_minor": 10.0, "azimuth_major": 0.0}
        with tempfile.TemporaryDirectory() as tmp:
            conf = self.config(tmp, {"weighting": "variogram"}, {"M": model})
            feats, _ = self.run_alg({"INPUT": self.layer(), "CONFIG": conf, "OUTPUT": "memory:"})
            # (0, 0): neighbour 10 m North (r = 0.5) and 10 m East (r = 1, weight 0)
            self.assertAlmostEqual(feats[0]["Module"], 1 - (0.75 - 0.0625))
            self.assertAlmostEqual(feats[0]["Angle_1"], 0.0)
            self.assertEqual(feats[0]["Neigh"], 1)
            # No model in the configuration: error
            conf = self.config(tmp, {"weighting": "variogram"})
            alg = QgsApplication.processingRegistry().createAlgorithmById("msta:trendanalysis")
            context = QgsProcessingContext()
            context.setProject(QgsProject.instance())
            _, ok = alg.run({"INPUT": self.layer(), "CONFIG": conf, "OUTPUT": "memory:"}, context,
                            QgsProcessingFeedback())
            self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
