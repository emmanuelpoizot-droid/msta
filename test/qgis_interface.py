# coding=utf-8
"""Minimal stub of the QGIS interface (iface) for the tests (QGIS 3 and 4)."""

from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.core import QgsProject, QgsMapLayer


class QgisInterface(QObject):
    """Expose the few iface functions the plugin uses. Most methods are stubs."""

    currentLayerChanged = pyqtSignal(QgsMapLayer)

    def __init__(self, canvas):
        QObject.__init__(self)
        self.canvas = canvas
        self._activeLayer = None

    def mapCanvas(self):
        return self.canvas

    def mainWindow(self):
        return self.canvas.parent()

    def activeLayer(self):
        return self._activeLayer

    def setActiveLayer(self, layer):
        self._activeLayer = layer
        return True

    def addVectorLayer(self, path, base_name, provider_key):
        from qgis.core import QgsVectorLayer
        layer = QgsVectorLayer(path, base_name, provider_key)
        QgsProject.instance().addMapLayer(layer)
        return layer

    def messageBar(self):
        return None

    def legendInterface(self):
        return None

    def addToolBarIcon(self, action):
        pass

    def removeToolBarIcon(self, action):
        pass

    def addPluginToMenu(self, name, action):
        pass

    def removePluginMenu(self, name, action):
        pass
