# -*- coding: utf-8 -*-
"""
/***************************************************************************
 msta
                                 A QGIS plugin
 Multi-Sediment Trend Analysis: background computation of the trend vectors
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/
"""
from qgis.core import QgsTask, QgsMessageLog, Qgis

from .mstaCoreClass import findNeighbours, computePointTrend


class mstaComputeTask(QgsTask):
    """Compute the trend vector at each point in a QGIS background task.

    The task reads no layer: the points and barriers are in the mstaSearchContext built
    beforehand in the main thread. The results are given to _onFinished(task, ok) in the
    main thread, where they can be written to the layer:
        task.results: {point ID: mstaResults}
    """

    def __init__(self, _points, _context, _expression, _variables, _onFinished=None):
        super().__init__("MSTA trend computation", QgsTask.Flag.CanCancel)
        self.points = _points
        self.context = _context
        self.expression = _expression
        self.variables = _variables
        self.onFinished = _onFinished
        self.results = dict()
        self.error = None

    def run(self):
        try:
            n = len(self.points)
            for i, point in enumerate(self.points):
                if self.isCanceled():
                    return False
                neighbours, surroundingDict = findNeighbours(point, self.context, self.variables)
                self.results[point.getID()] = computePointTrend(point, neighbours, surroundingDict,
                                                                self.expression)
                self.setProgress(100.0 * (i + 1) / n)
            return True
        except Exception as e:  # reported in finished(), in the main thread
            self.error = e
            return False

    def finished(self, ok):
        if self.error is not None:
            QgsMessageLog.logMessage(f"Trend computation failed: {self.error!r}", "MSTA", Qgis.MessageLevel.Critical)
        if self.onFinished is not None:
            self.onFinished(self, ok)
