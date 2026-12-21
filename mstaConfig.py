# -*- coding: utf-8 -*-
"""
/***************************************************************************
 msta
                                 A QGIS plugin
 Multi-Sediment Trend Analysis: save and load a configuration (JSON) and
 style of the result layer
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/

A configuration holds everything the user sets after loading a data set:
variables (alias, unit, +/- range, search ellipse), selected variables, trend cases,
expression, barrier layers and variogram models (variogram weighting). The data themselves are not saved: a configuration
is loaded on a data set which has the same variable names.
"""
import json
import os

from qgis.PyQt.QtCore import QVariant, QMetaType
from qgis.core import (Qgis, QgsField, QgsProject, QgsMarkerSymbol, QgsSvgMarkerSymbolLayer,
                       QgsSingleSymbolRenderer, QgsProperty)

from .mstaCoreClass import mstaTrendCase, mstaComposedTrendCase, mstaOperand
from . import config as cfg
from .mstaVariogram import VariogramModel

CONFIG_FORMAT = "MSTA configuration"
CONFIG_VERSION = 1


#############################################################################
def newField(name, typeName):
    """Create a QgsField of type 'Int', 'Double' or 'String' on QGIS 3 (Qt5) and QGIS 4 (Qt6).

    Since QGIS 3.38 QgsField takes a QMetaType.Type; QVariant.Type no longer exists with Qt6.
    """
    if Qgis.QGIS_VERSION_INT >= 33800:
        # QMetaType has no "String" type: a string is QMetaType.Type.QString
        return QgsField(name, getattr(QMetaType.Type, "QString" if typeName == "String" else typeName))
    return QgsField(name, getattr(QVariant, typeName))


#############################################################################
# Variables
def variableToDict(_v):
    s = _v.getSearch()
    return {"name": _v.getName(),
            "alias": _v.getAlias(),
            "unit": _v.getUnit(),
            "range": float(_v.getRange()),
            "dg": float(_v.getDg()),
            "search": {"major": float(s.getMajor()), "minor": float(s.getMinor()),
                       "direction": float(s.getDirection())}}


# Copy the settings of the dictionary _d into the variable _v (the value is never changed)
def applyVariableDict(_v, _d):
    _v.setAlias(str(_d.get("alias", _v.getName())))
    if _d.get("unit") in cfg.UNIT.values():
        _v.setUnit(_d["unit"])
    _v.setRange(float(_d.get("range", 0.0)))
    _v.setDg(float(_d.get("dg", 0.0)))
    s = _d.get("search", {})
    _v.setSearch(float(s.get("major", 0.0)), float(s.get("minor", 0.0)), float(s.get("direction", 0.0)))


#############################################################################
# Trend cases and expression
_COMP_KEYS = {v: k for k, v in cfg.COMP.items()}


def trendToDict(_t):
    if _t.isComposed():
        return {"type": "composed",
                "id": _t.getID(),
                "gsta": bool(_t.isGSTATrend()),
                "main": bool(_t.isMainTrend()),
                "trends": [trendToDict(t) for t in _t.getTrend()],
                "operands": [{"op": o.getOP(), "left": o.getLeftTrendID(), "right": o.getRightTrendID(),
                              "level": o.getLevel()} for o in _t.getOperand()]}
    return {"type": "simple",
            "id": _t.getID(),
            "left": _t.getLeftVar().getName(),
            "right": _t.getRightVar().getName(),
            "comp": _COMP_KEYS.get(_t.getComp(), "none"),
            "main": bool(_t.isMainTrend())}


# Build a trend case from its dictionary. _variables: {name: mstaVariable}.
# New objects get new IDs: the operands are rebuilt with the new IDs.
def trendFromDict(_d, _variables):
    if _d.get("type") == "composed":
        c = mstaComposedTrendCase()
        idMap = dict()
        for td in _d.get("trends", []):
            t = trendFromDict(td, _variables)
            c.addTrendCase(t)
            idMap[td.get("id")] = t.getID()
        for od in _d.get("operands", []):
            if od.get("op") in (None, cfg.OPERAND['none']):
                continue
            if od.get("left") not in idMap or od.get("right") not in idMap:
                raise ValueError(f"Invalid operand in the configuration: {od}")
            level = od.get("level")
            c.addOperand(mstaOperand(od["op"], idMap[od["left"]], idMap[od["right"]],
                                     0 if level is None else level))
        c.setComposedGSTATrend(bool(_d.get("gsta", False)))
        c.setMainTrend(bool(_d.get("main", False)))
        return c
    for name in (_d.get("left"), _d.get("right")):
        if name not in _variables:
            raise ValueError(f"The variable {name} used by a trend case is not in the data set")
    t = mstaTrendCase([_variables[_d["left"]], _variables[_d["right"]]], _d.get("comp", "none"))
    t.setMainTrend(bool(_d.get("main", False)))
    return t


#############################################################################
# Whole configuration
def configToDict(_variables, _selected, _trends, _expression, _barriers, _options=None, _variograms=None):
    return {"format": CONFIG_FORMAT,
            "version": CONFIG_VERSION,
            "variables": [variableToDict(v) for v in _variables],
            "selected": list(_selected),
            "trends": [trendToDict(t) for t in _trends],
            "expression": trendToDict(_expression),
            "barriers": [{"id": l.id(), "name": l.name(), "source": l.source()} for l in _barriers],
            "options": dict(_options or {}),
            "variograms": {name: m.as_dict() for name, m in (_variograms or {}).items()}}


# Variogram models of a configuration: {variable name: VariogramModel} (ValueError if invalid)
def variogramsFromConfig(_config):
    return {name: VariogramModel.from_dict(d) for name, d in _config.get("variograms", {}).items()}


def saveConfig(_fileName, _configDict):
    with open(_fileName, "w", encoding="utf-8") as f:
        json.dump(_configDict, f, indent=2, ensure_ascii=False)


def readConfig(_fileName):
    with open(_fileName, encoding="utf-8") as f:
        d = json.load(f)
    if d.get("format") != CONFIG_FORMAT:
        raise ValueError(f"{os.path.basename(_fileName)} is not a MSTA configuration file")
    if int(d.get("version", 0)) > CONFIG_VERSION:
        raise ValueError("This configuration was saved by a more recent version of MSTA")
    return d


# Barrier layers of the configuration found in the current project (by ID, then by name).
# Return (layers, names of the layers not found)
def findBarrierLayers(_barrierDicts, _project=None):
    project = _project or QgsProject.instance()
    layers, missing = list(), list()
    for b in _barrierDicts:
        layer = project.mapLayer(b.get("id", ""))
        if layer is None:
            byName = project.mapLayersByName(b.get("name", ""))
            layer = byName[0] if byName else None
        if layer is None:
            missing.append(b.get("name", b.get("id", "?")))
        else:
            layers.append(layer)
    return layers, missing


#############################################################################
# Style of the result layer: an arrow oriented along "Angle" (azimuth, clockwise from North),
# its size proportional to "Module"; no arrow where Module = 0
ARROW_SVG = os.path.join(os.path.dirname(__file__), "icons", "arrow04.svg")


def arrowRenderer(_maxSize=8.0, _minSize=1.5):
    arrow = QgsSvgMarkerSymbolLayer(ARROW_SVG)
    arrow.setSize(_maxSize)
    symbol = QgsMarkerSymbol()
    symbol.changeSymbolLayer(0, arrow)
    symbol.setDataDefinedAngle(QgsProperty.fromField("Angle"))
    symbol.setDataDefinedSize(QgsProperty.fromExpression(
        f'CASE WHEN coalesce("Module", 0) > 0 '
        f'THEN scale_linear("Module", 0, maximum("Module"), {_minSize}, {_maxSize}) ELSE 0 END'))
    return QgsSingleSymbolRenderer(symbol)


def applyArrowStyle(_layer):
    _layer.setRenderer(arrowRenderer())
    _layer.triggerRepaint()
