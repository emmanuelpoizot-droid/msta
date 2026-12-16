# coding=utf-8
"""French translation of the interface (i18n/msta_fr.qm)."""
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

from qgis.PyQt.QtCore import QCoreApplication, QTranslator  # noqa: E402


class TestTranslations(unittest.TestCase):

    def test_french(self):
        path = os.path.join(_root, "i18n", "msta_fr.qm")
        self.assertTrue(os.path.exists(path), "run: lrelease i18n/msta_fr.ts")
        translator = QTranslator()
        self.assertTrue(translator.load(path))
        QCoreApplication.installTranslator(translator)
        try:
            self.assertEqual(QCoreApplication.translate("MainWindow", "File"), "Fichier")
            self.assertEqual(QCoreApplication.translate("mstaDialog", "Significance test..."),
                             "Test de significativité...")
            # Texts compared by the code (units) are not translated
            self.assertEqual(QCoreApplication.translate("SetMSTAVarOptionsDlg", "metre"), "metre")
        finally:
            QCoreApplication.removeTranslator(translator)


if __name__ == "__main__":
    unittest.main()
