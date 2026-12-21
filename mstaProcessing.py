# -*- coding: utf-8 -*-
"""
/***************************************************************************
 msta
                                 A QGIS plugin
 Multi-Sediment Trend Analysis: Processing provider
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/

The algorithm "Trend analysis from a configuration" runs the MSTA computation on a point
layer with a configuration saved from the MSTA window (File > Save configuration...):
it can be used in the graphical modeler, in batch mode and from Python (processing.run).
"""
import copy
import os

import numpy as np

from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QIcon
from qgis.core import (Qgis, QgsProcessing, QgsProcessingProvider, QgsProcessingAlgorithm,
                       QgsProcessingException, QgsProcessingParameterFeatureSource,
                       QgsProcessingParameterFile, QgsProcessingParameterMultipleLayers,
                       QgsProcessingParameterEnum, QgsProcessingParameterNumber,
                       QgsProcessingParameterFeatureSink, QgsProcessingLayerPostProcessorInterface,
                       QgsFeature, QgsFeatureSink, QgsFields, QgsWkbTypes, QgsVectorLayer)

from .mstaCoreClass import (mstaPoint, mstaVariable, mstaSearchContext, getExpressionVariables,
                            runComputation, checkVariograms)
from . import mstaConfig
from . import config as cfg


# Enums: scoped Qgis enums since QGIS 3.36, the old names are removed in QGIS 4
def _enum(newOwner, newName, oldOwner, oldName):
    owner = getattr(Qgis, newOwner, None)
    if owner is not None and hasattr(owner, newName):
        return getattr(owner, newName)
    return getattr(oldOwner, oldName)


_POINT_SOURCE = _enum("ProcessingSourceType", "VectorPoint", QgsProcessing, "TypeVectorPoint")
_ANY_SOURCE = _enum("ProcessingSourceType", "VectorAnyGeometry", QgsProcessing, "TypeVectorAnyGeometry")
_INTEGER = _enum("ProcessingNumberParameterType", "Integer", QgsProcessingParameterNumber, "Integer")
_FILE = _enum("ProcessingFileParameterBehavior", "File", QgsProcessingParameterFile, "File")

RESULT_FIELDS = [("Trends", "String"), ("Scores", "String"), ("Angle", "Double"), ("Module", "Double"),
                 ("Neigh", "Int"), ("PValue", "Double")]


def _tr(message):
    return QCoreApplication.translate("MSTA", message)


_newField = mstaConfig.newField


#############################################################################
# Points of a feature source with the variables of a configuration.
# A NULL value is NaN. Return (points, features): mstaPoints with IDs 1..n and their source features
def pointsFromSource(_source, _configVariables, _feedback=None):
    fieldNames = _source.fields().names()
    templates = list()
    for d in _configVariables:
        if d["name"] not in fieldNames:
            continue
        v = mstaVariable()
        v.setName(d["name"])
        mstaConfig.applyVariableDict(v, d)
        templates.append(v)
    points, features = list(), list()
    for feature in _source.getFeatures():
        geom = feature.geometry()
        if geom is None or geom.isNull() or geom.isEmpty():
            continue
        if geom.isMultipart():
            parts = geom.asMultiPoint()
            if not parts:
                continue
            pt = parts[0]
        else:
            pt = geom.asPoint()
        p = mstaPoint(pt.x(), pt.y())
        p.setID(len(points) + 1)
        variables = list()
        for t in templates:
            v = copy.copy(t)
            value = feature.attribute(t.getName())
            try:
                v.setValue(float(value) if value is not None and not (hasattr(value, "isNull") and value.isNull())
                           else np.nan)
            except (TypeError, ValueError):
                v.setValue(np.nan)
            variables.append(v)
        if variables:
            p.setVariables(variables)
        points.append(p)
        features.append(feature)
    if _feedback is not None and _source.featureCount() > len(points):
        _feedback.pushWarning(_tr("{} feature(s) without point geometry skipped").format(
            _source.featureCount() - len(points)))
    return points, features, {t.getName(): t for t in templates}


#############################################################################
class _ArrowStyle(QgsProcessingLayerPostProcessorInterface):
    """Apply the arrow style to the output layer once it is loaded in the project."""
    instance = None

    def postProcessLayer(self, layer, context, feedback):
        if isinstance(layer, QgsVectorLayer):
            mstaConfig.applyArrowStyle(layer)

    @staticmethod
    def create():
        _ArrowStyle.instance = _ArrowStyle()  # keep a reference: it is used after processAlgorithm
        return _ArrowStyle.instance


class mstaTrendAlgorithm(QgsProcessingAlgorithm):
    INPUT = "INPUT"
    CONFIG = "CONFIG"
    BARRIERS = "BARRIERS"
    WEIGHTING = "WEIGHTING"
    PERMUTATIONS = "PERMUTATIONS"
    SEED = "SEED"
    OUTPUT = "OUTPUT"

    WEIGHTING_KEYS = [None] + list(cfg.WEIGHTING)  # None: value of the configuration

    def name(self):
        return "trendanalysis"

    def displayName(self):
        return _tr("Trend analysis from a configuration")

    def group(self):
        return ""

    def groupId(self):
        return ""

    def shortHelpString(self):
        return _tr(
            "Sediment trend analysis (MSTA/GSTA) on a point layer.\n\n"
            "The variables settings (tolerance, search ellipse), the trend cases and the expression come "
            "from a configuration saved in the MSTA window (File > Save configuration...). The fields of "
            "the input layer must have the names of the variables of the configuration.\n\n"
            "For each point: Angle = azimuth of the resultant vector (0 = North, clockwise), Module = its "
            "norm, Trends = best trend case, Scores = module and number of neighbours of each trend case, "
            "Neigh = number of vectors, PValue = p-value of the Monte Carlo permutation test (NULL without test).\n\n"
            "Barrier layers: if none is given, those of the configuration are searched in the project.\n\n"
            "Variogram weighting: each variable of the expression is weighted by 1 - gamma(h)/sill of its "
            "variogram model saved in the configuration (geometric anisotropy taken into account).")

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), "icon.png"))

    def createInstance(self):
        return mstaTrendAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(self.INPUT, _tr("Sample points"), [_POINT_SOURCE]))
        self.addParameter(QgsProcessingParameterFile(self.CONFIG, _tr("MSTA configuration"), _FILE, "json"))
        self.addParameter(QgsProcessingParameterMultipleLayers(
            self.BARRIERS, _tr("Barrier layers (lines or polygons)"), _ANY_SOURCE, optional=True))
        labels = [_tr("From the configuration")] + [cfg.WEIGHTING_LABEL[k] for k in cfg.WEIGHTING]
        self.addParameter(QgsProcessingParameterEnum(self.WEIGHTING, _tr("Distance weighting"), labels,
                                                     defaultValue=0))
        self.addParameter(QgsProcessingParameterNumber(
            self.PERMUTATIONS, _tr("Permutations of the significance test (-1: from the configuration, 0: no test)"),
            _INTEGER, defaultValue=-1, minValue=-1))
        self.addParameter(QgsProcessingParameterNumber(
            self.SEED, _tr("Random seed (empty: from the configuration, or random)"), _INTEGER, optional=True))
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, _tr("MSTA trends"), _POINT_SOURCE))

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))
        try:
            conf = mstaConfig.readConfig(self.parameterAsFile(parameters, self.CONFIG, context))
        except (OSError, ValueError) as e:
            raise QgsProcessingException(str(e))
        options = conf.get("options", {})

        points, features, variables = pointsFromSource(source, conf.get("variables", []), feedback)
        if not points:
            raise QgsProcessingException(_tr("No point in the input layer"))
        try:
            expression = mstaConfig.trendFromDict(conf.get("expression", {"type": "composed"}), variables)
        except ValueError as e:
            raise QgsProcessingException(str(e))
        if expression.getTrendCount() == 0:
            raise QgsProcessingException(_tr("The configuration has no expression"))

        weighting = self.WEIGHTING_KEYS[self.parameterAsEnum(parameters, self.WEIGHTING, context)]
        if weighting is None:
            weighting = options.get("weighting", cfg.DEFAULT_WEIGHTING)
        if weighting not in cfg.WEIGHTING:
            raise QgsProcessingException(_tr("Unknown distance weighting: {}").format(weighting))
        variograms = None
        if weighting == 'variogram':
            try:
                variograms = checkVariograms(expression, mstaConfig.variogramsFromConfig(conf))
            except (ValueError, KeyError, TypeError) as e:
                raise QgsProcessingException(str(e))
        permutations = self.parameterAsInt(parameters, self.PERMUTATIONS, context)
        if permutations < 0:
            permutations = int(options.get("permutations", 0))
        seed = None
        if parameters.get(self.SEED) not in (None, ""):
            seed = self.parameterAsInt(parameters, self.SEED, context)
        elif options.get("seed") is not None:
            seed = int(options["seed"])
        if permutations > 0 and seed is None:
            seed = int(np.random.SeedSequence().entropy % (2 ** 31))

        barriers = self.parameterAsLayerList(parameters, self.BARRIERS, context)
        if not barriers:
            barriers, missing = mstaConfig.findBarrierLayers(conf.get("barriers", []), context.project())
            for name in missing:
                feedback.pushWarning(_tr("Barrier layer of the configuration not found: {}").format(name))

        feedback.pushInfo(_tr("Expression: {}").format(expression))
        feedback.pushInfo(_tr("Distance weighting: {}").format(cfg.WEIGHTING_LABEL[weighting]))
        for name, model in (variograms or {}).items():
            feedback.pushInfo(f"  {name}: {model}")
        if permutations > 0:
            feedback.pushInfo(_tr("Significance test: {} permutations, random seed {}").format(permutations, seed))

        searchContext = mstaSearchContext(points, source.sourceCrs(), barriers)
        out = runComputation(points, searchContext, expression, getExpressionVariables(expression), weighting,
                             permutations, seed, feedback.setProgress, feedback.isCanceled, variograms)
        if out is None:
            return {}
        results, pValues = out

        # Output: the input fields, then the result fields (renamed if the name is already used)
        fields = QgsFields(source.fields())
        names = dict()
        for name, typeName in RESULT_FIELDS:
            unique, k = name, 1
            while fields.indexOf(unique) >= 0:
                unique, k = f"{name}_{k}", k + 1
            names[name] = unique
            fields.append(_newField(unique, typeName))
        sink, destId = self.parameterAsSink(parameters, self.OUTPUT, context, fields,
                                            QgsWkbTypes.Type.Point if hasattr(QgsWkbTypes, "Type") else QgsWkbTypes.Point,
                                            source.sourceCrs())
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))
        for p, f in zip(points, features):
            r = results[p.getID()]
            out = QgsFeature(fields)
            out.setGeometry(f.geometry())
            out.setAttributes(f.attributes() + [r.GetTrendText(), r.GetTrendScores(), r.GetAzimuth(),
                                                r.GetResultantModule(), r.GetUsedNeighbor(),
                                                pValues.get(p.getID()) if pValues else None])
            sink.addFeature(out, QgsFeatureSink.Flag.FastInsert)
        if context.willLoadLayerOnCompletion(destId):
            context.layerToLoadOnCompletionDetails(destId).setPostProcessor(_ArrowStyle.create())
        return {self.OUTPUT: destId}


class mstaProvider(QgsProcessingProvider):

    def id(self):
        return "msta"

    def name(self):
        return "MSTA"

    def longName(self):
        return _tr("Multi-Sediment Trend Analysis")

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), "icon.png"))

    def loadAlgorithms(self):
        self.addAlgorithm(mstaTrendAlgorithm())
