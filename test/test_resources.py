# coding=utf-8
"""Plugin icon: from the compiled Qt resources, or from the icon file (same rule as initGui)."""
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

from qgis.PyQt.QtCore import QFile  # noqa: E402
from qgis.PyQt.QtGui import QIcon  # noqa: E402


class TestResources(unittest.TestCase):

    def test_icon(self):
        importlib.import_module(f"{_pkg}.resources")  # registers the Qt resources
        path = ':/plugins/msta/icon.png'
        if not QFile.exists(path):
            path = os.path.join(_root, 'icon.png')
        self.assertFalse(QIcon(path).isNull())


if __name__ == "__main__":
    unittest.main()
