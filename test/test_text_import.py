# coding=utf-8
"""Tests of the reading of text/CSV data files (pyMstaTextFileAnalysisDialog.py).

They need QGIS (qgis.PyQt). From the folder above the plugin, run:
    QT_QPA_PLATFORM=offscreen python -m unittest msta.test.test_text_import
"""
import importlib
import os
import sys
import tempfile
import unittest

import numpy as np

_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_pkg = os.path.basename(_root)
if os.path.dirname(_root) not in sys.path:
    sys.path.insert(0, os.path.dirname(_root))

textImport = importlib.import_module(f"{_pkg}.pyMstaTextFileAnalysisDialog")
utilities = importlib.import_module(f"{_pkg}.test.utilities")


class TextImportTest(unittest.TestCase):

    def readLines(self, content, separator, skip=0, decimal='.', header=True):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write(content)
        try:
            return textImport.readDataLines(f.name, separator, skip, decimal, header)
        finally:
            os.remove(f.name)

    def test_empty_lines_and_na(self):
        """Empty lines are skipped, NA values (R export) are read as NaN."""
        content = "X,Y,Mean,Sorting\n-1.6,49.6,NA,NA\n\n,,,\n-1.5,49.7,5.12,1.47\n"
        lines = self.readLines(content, ',')
        self.assertEqual(len(lines), 3)
        coords = textImport.parseDataLines(lines, ',', [0, 1], True)
        values = textImport.parseDataLines(lines, ',', [2, 3], True)
        np.testing.assert_allclose(coords, [[-1.6, 49.6], [-1.5, 49.7]])
        self.assertTrue(np.isnan(values[0]).all())
        np.testing.assert_allclose(values[1], [5.12, 1.47])

    def test_single_column(self):
        """A single variable with missing values (np.genfromtxt failed on it)."""
        lines = ["x;y;v", "1;2;NA", "3;4;", "5;6;7.5", "7;8;abc"]
        values = textImport.parseDataLines(lines[:4], ";", [2], True)
        self.assertEqual(values.shape, (3, 1))
        self.assertTrue(np.isnan(values[:2, 0]).all())
        self.assertRaises(ValueError, textImport.parseDataLines, lines, ";", [2], True)

    def test_decimal_comma(self):
        lines = self.readLines("x;y;v\n1,5;2;0,25\n", ';', decimal=',')
        np.testing.assert_allclose(textImport.parseDataLines(lines, ';', [0, 1, 2], True), [[1.5, 2, 0.25]])

    def test_dialog_coordinates(self):
        """X and Y columns are detected and kept when the settings change."""
        QGIS_APP = utilities.get_qgis_app()[0]  # noqa: F841
        content = "Id,X,Y,Mean\n1,-1.6,49.6,NA\n\n2,-1.5,49.7,5.1\n"
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write(content)
        try:
            dlg = textImport.pyMstaTextFileAnalysisDialog(f.name)
            dlg.radioComma.setChecked(True)
            dlg.checkBoxHeader.setChecked(True)
            self.assertEqual((dlg.getXName(), dlg.getYName()), ("X", "Y"))
            dlg.xCoordComboBox.setCurrentIndex(0)
            dlg.allLinesToRead.setChecked(True)  # table refreshed: choice kept
            self.assertEqual((dlg.getXName(), dlg.getYName()), ("Id", "Y"))
            dlg.xCoordComboBox.setCurrentIndex(1)
            coordsids, _, varids, varnames = dlg.getDataVarCoordsList()
            self.assertEqual(coordsids, [1, 2])
            self.assertEqual(varnames, ["Id", "Mean"])
            self.assertEqual(dlg.getDataValues(varids).shape, (2, 2))
        finally:
            os.remove(f.name)


if __name__ == "__main__":
    unittest.main()
