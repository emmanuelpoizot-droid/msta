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
import numpy as np

from qgis.core import QgsTask, QgsMessageLog, Qgis

from .mstaCoreClass import runComputation
from . import config as cfg


class mstaComputeTask(QgsTask):
    """Compute the trend vector at each point in a QGIS background task.

    The task reads no layer: the points and barriers are in the mstaSearchContext built
    beforehand in the main thread. The results are given to _onFinished(task, ok) in the
    main thread, where they can be written to the layer:
        task.results: {point ID: mstaResults}
        task.pValues: {point ID: p-value} of the permutation test (empty if _permutations = 0)
    _weighting: distance weighting (cfg.WEIGHTING), _permutations: number of permutations of the
    significance test (0: no test), _seed: seed of the random generator (None: random, see task.seed),
    _variograms: {variable name: VariogramModel} for the 'variogram' weighting
    """

    def __init__(self, _points, _context, _expression, _variables, _onFinished=None,
                 _weighting=cfg.DEFAULT_WEIGHTING, _permutations=0, _seed=None, _variograms=None):
        super().__init__("MSTA trend computation", QgsTask.Flag.CanCancel)
        self.points = _points
        self.context = _context
        self.expression = _expression
        self.variables = _variables
        self.onFinished = _onFinished
        self.weighting = _weighting
        self.variograms = dict(_variograms or {})
        self.permutations = int(_permutations)
        self.seed = int(_seed) if _seed is not None else int(np.random.SeedSequence().entropy % (2 ** 31))
        self.results = dict()
        self.pValues = dict()
        self.error = None

    def run(self):
        try:
            out = runComputation(self.points, self.context, self.expression, self.variables, self.weighting,
                                 self.permutations, self.seed, self.setProgress, self.isCanceled,
                                 self.variograms)
            if out is None:  # cancelled
                return False
            self.results, self.pValues = out
            return True
        except Exception as e:  # reported in finished(), in the main thread
            self.error = e
            return False

    def finished(self, ok):
        if self.error is not None:
            QgsMessageLog.logMessage(f"Trend computation failed: {self.error!r}", "MSTA", Qgis.MessageLevel.Critical)
        if self.onFinished is not None:
            self.onFinished(self, ok)
