# -*- coding: utf-8 -*-
"""
/***************************************************************************
 msta
                                 A QGIS plugin
 Mutli-Sediment Trend Analysis
                              -------------------
        copyright            : (C) 2019 by Emmanuel Poizot
        email                : emmanuel.poizot@lecnam.net
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/

Dialog of the variographic analysis: experimental variograms (omni and
directional), variogram map, model fitting (automatic + manual) and export.
The fitted ranges can be sent to the search ellipse of the variable, and the
model can be used to weight the trend vectors of the variable (variogram weighting).

All directions are geographic azimuths (0 = North, clockwise).
"""
import os

import numpy as np
from qgis.PyQt.QtCore import Qt, pyqtSlot
from qgis.PyQt.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QFormLayout, QGroupBox,
                             QComboBox, QDoubleSpinBox, QSpinBox, QCheckBox, QPushButton,
                             QLabel, QTabWidget, QWidget, QScrollArea, QFileDialog,
                             QMessageBox, QSizePolicy)

from matplotlib.figure import Figure
try:  # matplotlib >= 3.5 (follows the Qt binding already loaded, PyQt5 in QGIS 3)
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
except ImportError:  # older matplotlib
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas

from . import mstaVariogram as mv

AUTO = "Best model (automatic)"
WEIGHTINGS = {"Cressie (N/γ²)": "cressie", "Number of pairs": "npairs",
              "Pairs / distance²": "npairs/h2", "Equal": "equal"}
# Decimals of the distance fields (lag, maximum distance, bandwidth, ranges):
# enough for non projected coordinates in decimal degrees (1e-8° ~ 1 mm)
_DIST_DECIMALS = 8


class _CompactDoubleSpinBox(QDoubleSpinBox):
    """QDoubleSpinBox that hides the trailing zeros (1500 rather than 1500.00000000)."""

    def textFromValue(self, _value):
        txt = super().textFromValue(_value)
        point = self.locale().decimalPoint()
        if not isinstance(point, str):   # Qt5 may return a QChar
            point = str(point)
        if point in txt:
            txt = txt.rstrip("0").rstrip(point)
        return txt


class mstaVariogramDlg(QDialog):
    """Variographic analysis of the variables of the current data set.

    :param _points: list of mstaPoint (x(), y() and getVariableValueByName())
    :param _variableNames: names of the numeric variables
    :param _applyCallback: function(name, major, minor, direction) called to set the
        search ellipse of a variable; returns True when done
    :param _logCallback: function(text) to write in the MSTA log view
    :param _workingDir: default directory of the export dialogs
    :param _modelCallback: function(name, model) called to use the model (mstaVariogram.VariogramModel)
        for the variogram weighting of the trend vectors of a variable; returns True when done
    :param _models: {variable name: VariogramModel} models already used for the weighting
    """

    def __init__(self, _points, _variableNames, _applyCallback=None, _logCallback=None,
                 _workingDir=None, parent=None, _modelCallback=None, _models=None):
        super(mstaVariogramDlg, self).__init__(parent)
        self.setWindowTitle("MSTA - Variographic analysis")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1200, 760)
        self.points = _points
        self.applyCallback = _applyCallback
        self.logCallback = _logCallback
        self.modelCallback = _modelCallback
        self.weightingModels = _models if _models is not None else {}
        self.workingDir = _workingDir or os.path.expanduser("~")
        self.x = np.array([p.x() for p in _points], dtype=float)
        self.y = np.array([p.y() for p in _points], dtype=float)

        self.ev = None             # experimental variogram (omni or one direction)
        self.directional = []      # directional variograms (anisotropy)
        self.directionalRanges = []
        self.vmap = None
        self.model = None
        self.updating = False      # True while the spin boxes are filled by the program

        self.buildUi(_variableNames)
        self.setDefaultParameters()
        self.variableChanged()

    ###############################################
    # User interface
    ###############################################
    def buildUi(self, _variableNames):
        main = QHBoxLayout(self)

        # ---------------- left panel (settings) ----------------
        panel = QWidget()
        left = QVBoxLayout(panel)

        g = QGroupBox("Data")
        f = QFormLayout(g)
        self.variableCombo = QComboBox()
        self.variableCombo.addItems(list(_variableNames))
        f.addRow("Variable", self.variableCombo)
        self.infoLabel = QLabel()
        self.infoLabel.setWordWrap(True)
        f.addRow(self.infoLabel)
        left.addWidget(g)

        g = QGroupBox("Experimental variogram")
        f = QFormLayout(g)
        self.lagSpin = self.doubleSpin(0.0, 1e9, _DIST_DECIMALS)
        self.maxDistSpin = self.doubleSpin(0.0, 1e9, _DIST_DECIMALS)
        self.minPairsSpin = QSpinBox()
        self.minPairsSpin.setRange(1, 100000)
        self.minPairsSpin.setValue(5)
        self.minPairsSpin.setToolTip("Classes with fewer pairs are shown hollow and not used in the fit")
        self.directionalCheck = QCheckBox("Directional")
        self.azimuthSpin = self.doubleSpin(0.0, 179.9, 1, 0.0, " °")
        self.azimuthSpin.setToolTip("Geographic azimuth: 0 = North, 90 = East, clockwise")
        self.toleranceSpin = self.doubleSpin(0.5, 90.0, 1, 22.5, " °")
        self.toleranceSpin.setToolTip("Half angular tolerance around the direction")
        self.bandwidthSpin = self.doubleSpin(0.0, 1e9, _DIST_DECIMALS, 0.0)
        self.bandwidthSpin.setSpecialValueText("none")
        self.bandwidthSpin.setToolTip("Maximum distance of a pair to the direction axis (0 = no limit)")
        self.ndirCombo = QComboBox()
        self.ndirCombo.addItems(["4", "6", "8", "12"])
        self.ndirCombo.setCurrentText("8")
        self.ndirCombo.setToolTip("Number of directions of the directional variograms "
                                  "(tab 'Directional variograms' and anisotropy fit)")
        f.addRow("Lag", self.lagSpin)
        f.addRow("Maximum distance", self.maxDistSpin)
        f.addRow("Minimum pairs", self.minPairsSpin)
        f.addRow(self.directionalCheck)
        f.addRow("Azimuth", self.azimuthSpin)
        f.addRow("Angle tolerance (±)", self.toleranceSpin)
        f.addRow("Bandwidth", self.bandwidthSpin)
        f.addRow("Directions (anisotropy)", self.ndirCombo)
        self.computeButton = QPushButton("Compute")
        f.addRow(self.computeButton)
        left.addWidget(g)

        g = QGroupBox("Model")
        f = QFormLayout(g)
        self.modelCombo = QComboBox()
        self.modelCombo.addItems([AUTO] + [m.capitalize() for m in mv.MODELS])
        self.nuggetCheck = QCheckBox("Nugget effect")
        self.nuggetCheck.setChecked(True)
        self.weightCombo = QComboBox()
        self.weightCombo.addItems(list(WEIGHTINGS.keys()))
        self.fitButton = QPushButton("Automatic fit")
        self.anisoButton = QPushButton("Fit anisotropy")
        self.anisoButton.setToolTip("Fit the range in each direction (nugget and sill kept) "
                                    "then an ellipse on these ranges")
        f.addRow("Model", self.modelCombo)
        f.addRow(self.nuggetCheck)
        f.addRow("Weighting", self.weightCombo)
        row = QHBoxLayout()
        row.addWidget(self.fitButton)
        row.addWidget(self.anisoButton)
        f.addRow(row)
        f.addRow(QLabel("<i>Manual adjustment:</i>"))
        self.nuggetSpin = self.doubleSpin(0.0, 1e12, 8)
        self.sillSpin = self.doubleSpin(0.0, 1e12, 8)
        self.majorSpin = self.doubleSpin(0.0, 1e12, _DIST_DECIMALS)
        self.minorSpin = self.doubleSpin(0.0, 1e12, _DIST_DECIMALS)
        self.modelAzimuthSpin = self.doubleSpin(0.0, 179.9, 1, 0.0, " °")
        self.isotropicCheck = QCheckBox("Isotropic (minor range = major range)")
        self.isotropicCheck.setChecked(True)
        f.addRow("Nugget", self.nuggetSpin)
        f.addRow("Sill (total)", self.sillSpin)
        f.addRow("Range (major)", self.majorSpin)
        f.addRow(self.isotropicCheck)
        f.addRow("Range (minor)", self.minorSpin)
        f.addRow("Azimuth of major axis", self.modelAzimuthSpin)
        left.addWidget(g)

        g = QGroupBox("Search ellipse of the variable")
        f = QFormLayout(g)
        self.factorSpin = self.doubleSpin(0.01, 10.0, 2, 1.0)
        self.factorSpin.setSingleStep(0.1)
        self.factorSpin.setToolTip("Semi-axes of the search ellipse = ranges x factor")
        self.ellipseLabel = QLabel()
        self.applyButton = QPushButton("Apply to the variable")
        self.applyButton.setEnabled(self.applyCallback is not None)
        f.addRow("Ranges x", self.factorSpin)
        f.addRow(self.ellipseLabel)
        f.addRow(self.applyButton)
        left.addWidget(g)

        g = QGroupBox("Weighting of the trend vectors")
        f = QFormLayout(g)
        self.weightingModelLabel = QLabel()
        self.weightingModelLabel.setWordWrap(True)
        self.useModelButton = QPushButton("Use the model for the variogram weighting")
        self.useModelButton.setToolTip("Each vector of this variable is weighted by 1 - γ(h)/sill, with the range "
                                       "of the direction of the couple (geometric anisotropy).\n"
                                       "Select Run > Distance weighting > Variogram models to use it.")
        self.useModelButton.setEnabled(self.modelCallback is not None)
        f.addRow(self.weightingModelLabel)
        f.addRow(self.useModelButton)
        left.addWidget(g)

        g = QGroupBox("Export")
        row = QHBoxLayout(g)
        self.saveFigButton = QPushButton("Figures...")
        self.saveParamButton = QPushButton("Parameters...")
        row.addWidget(self.saveFigButton)
        row.addWidget(self.saveParamButton)
        left.addWidget(g)
        left.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(400)
        scroll.setMaximumWidth(460)
        main.addWidget(scroll)

        # ---------------- right panel (figures) ----------------
        right = QVBoxLayout()
        self.tabs = QTabWidget()
        self.figures = {}
        self.canvases = {}
        for key, title in (("variogram", "Variogram"),
                           ("directional", "Directional variograms"),
                           ("map", "Variogram map")):
            fig = Figure(figsize=(7, 5), tight_layout=True)
            canvas = FigureCanvas(fig)
            canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self.figures[key] = fig
            self.canvases[key] = canvas
            self.tabs.addTab(canvas, title)
        right.addWidget(self.tabs, 1)
        self.warningLabel = QLabel()
        self.warningLabel.setWordWrap(True)
        self.warningLabel.setStyleSheet("color: #a03000;")
        right.addWidget(self.warningLabel)
        self.closeButton = QPushButton("Close")
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.closeButton)
        right.addLayout(row)
        main.addLayout(right, 1)

        # ---------------- connections ----------------
        self.variableCombo.currentTextChanged.connect(self.variableChanged)
        self.computeButton.clicked.connect(self.compute)
        self.directionalCheck.toggled.connect(self.directionalToggled)
        self.fitButton.clicked.connect(self.autoFit)
        self.anisoButton.clicked.connect(self.fitAnisotropy)
        for w in (self.nuggetSpin, self.sillSpin, self.majorSpin, self.minorSpin, self.modelAzimuthSpin):
            w.valueChanged.connect(self.manualChanged)
        self.isotropicCheck.toggled.connect(self.isotropicToggled)
        self.modelCombo.currentTextChanged.connect(self.modelTypeChanged)
        self.nuggetCheck.toggled.connect(self.manualChanged)
        self.factorSpin.valueChanged.connect(self.updateEllipseLabel)
        self.applyButton.clicked.connect(self.applyEllipse)
        self.useModelButton.clicked.connect(self.useModel)
        self.saveFigButton.clicked.connect(self.saveFigures)
        self.saveParamButton.clicked.connect(self.saveParameters)
        self.closeButton.clicked.connect(self.accept)
        self.directionalToggled(False)
        self.isotropicToggled(True)

    @staticmethod
    def doubleSpin(_min, _max, _decimals, _value=0.0, _suffix=""):
        s = _CompactDoubleSpinBox() if _decimals > 4 else QDoubleSpinBox()
        s.setRange(_min, _max)
        s.setDecimals(_decimals)
        s.setValue(_value)
        s.setKeyboardTracking(False)   # valueChanged only when editing is finished
        if _suffix:
            s.setSuffix(_suffix)
        return s

    ###############################################
    # Data
    ###############################################
    def values(self):
        name = self.variableCombo.currentText()
        return np.array([p.getVariableValueByName(name) for p in self.points], dtype=float)

    def setDefaultParameters(self):
        if len(self.x) < 2:
            return
        lag, dmax = mv.default_parameters(self.x, self.y)
        self.lagSpin.setValue(lag)
        self.maxDistSpin.setValue(dmax)
        self.lagSpin.setSingleStep(_step(lag))
        self.maxDistSpin.setSingleStep(_step(dmax))
        self.bandwidthSpin.setSingleStep(_step(lag))
        self.majorSpin.setSingleStep(_step(lag))
        self.minorSpin.setSingleStep(_step(lag))

    @pyqtSlot(str)
    def variableChanged(self, _name=None):
        z = self.values()
        ok = np.isfinite(z)
        var = float(np.nanvar(z, ddof=1)) if ok.sum() > 1 else 0.0
        self.infoLabel.setText(f"{ok.sum()} points, mean = {np.nanmean(z):.4g}, variance = {var:.4g}")
        self.nuggetSpin.setSingleStep(_step(var))
        self.sillSpin.setSingleStep(_step(var))
        self.model = None
        self.updateWeightingLabel()
        self.compute()
        self.autoFit()

    @pyqtSlot(bool)
    def directionalToggled(self, _on):
        self.azimuthSpin.setEnabled(_on)

    ###############################################
    # Computations
    ###############################################
    def directions(self):
        n = int(self.ndirCombo.currentText())
        return list(np.arange(n) * 180.0 / n)

    @pyqtSlot()
    def compute(self):
        lag, dmax = self.lagSpin.value(), self.maxDistSpin.value()
        if lag <= 0 or dmax <= lag:
            QMessageBox.warning(self, "Variogram", "The lag must be positive and lower than the maximum distance.")
            return
        bw = self.bandwidthSpin.value() or None
        tol = self.toleranceSpin.value()
        try:
            x, y, z = self.x, self.y, self.values()
            az = self.azimuthSpin.value() if self.directionalCheck.isChecked() else None
            self.ev = mv.experimental_variogram(x, y, z, lag, dmax, azimuth=az, tolerance=tol, bandwidth=bw)
            self.directional = mv.directional_variograms(x, y, z, lag, dmax, self.directions(), tol, bw)
            self.vmap = mv.variogram_map(x, y, z, lag, dmax)
        except (ValueError, MemoryError) as e:
            QMessageBox.critical(self, "Variogram", f"Computation error: {e}")
            return
        self.directionalRanges = []
        self.redraw()

    def fitOptions(self):
        return dict(use_nugget=self.nuggetCheck.isChecked(), min_pairs=self.minPairsSpin.value(),
                    weighting=WEIGHTINGS[self.weightCombo.currentText()])

    @pyqtSlot()
    def autoFit(self):
        if self.ev is None:
            return
        opt = self.fitOptions()
        choice = self.modelCombo.currentText()
        if choice == AUTO:
            m, _ = mv.fit_best_model(self.ev, **opt)
        else:
            m = mv.fit_model(self.ev, choice.lower(), **opt)
        if m is None:
            QMessageBox.warning(self, "Model fit", "Not enough lag classes with the minimum number of pairs "
                                                   "(at least 3 are needed).")
            return
        if self.ev.is_directional():
            # the range fitted on a directional variogram is the range in that direction
            m.azimuth = self.ev.azimuth % 180.0
        self.setModel(m, isotropic=True)

    @pyqtSlot()
    def fitAnisotropy(self):
        if not self.directional:
            return
        if self.model is None:
            self.autoFit()
            if self.model is None:
                return
        opt = self.fitOptions()
        aniso, self.directionalRanges = mv.fit_anisotropy(self.directional, self.model,
                                                          opt["min_pairs"], opt["weighting"])
        nfit = sum(1 for _, r in self.directionalRanges if np.isfinite(r))
        if nfit < 3:
            QMessageBox.warning(self, "Anisotropy",
                                f"The range could be fitted in {nfit} direction(s) only (3 needed). "
                                "Increase the angle tolerance or the lag, or lower the minimum number of pairs.")
            self.redraw()
            return
        self.setModel(aniso, isotropic=False)

    def setModel(self, _model, isotropic):
        self.updating = True
        self.model = _model
        if _model.model.capitalize() in [self.modelCombo.itemText(i) for i in range(self.modelCombo.count())] \
                and self.modelCombo.currentText() != AUTO:
            self.modelCombo.setCurrentText(_model.model.capitalize())
        self.nuggetSpin.setValue(_model.nugget)
        self.sillSpin.setValue(_model.sill)
        self.majorSpin.setValue(_model.range_major)
        self.minorSpin.setValue(_model.range_minor)
        self.modelAzimuthSpin.setValue(_model.azimuth % 180.0)
        self.isotropicCheck.setChecked(isotropic)
        self.updating = False
        self.isotropicToggled(isotropic)

    @pyqtSlot(bool)
    def isotropicToggled(self, _on):
        self.minorSpin.setEnabled(not _on)
        self.modelAzimuthSpin.setEnabled(not _on)
        self.manualChanged()

    @pyqtSlot(str)
    def modelTypeChanged(self, _text):
        if _text != AUTO and self.model is not None:
            self.manualChanged()

    def manualChanged(self, *args):
        """Rebuild the model from the spin boxes (manual adjustment)."""
        if self.updating or self.model is None:
            return
        name = self.modelCombo.currentText()
        name = self.model.model if name == AUTO else name.lower()
        major = self.majorSpin.value()
        iso = self.isotropicCheck.isChecked()
        minor = major if iso else self.minorSpin.value()
        az = self.modelAzimuthSpin.value()
        if minor > major:   # keep major >= minor: swap the axes
            major, minor, az = minor, major, (az + 90.0) % 180.0
        nugget = self.nuggetSpin.value() if self.nuggetCheck.isChecked() else 0.0
        sill = max(self.sillSpin.value(), nugget)
        self.model = mv.VariogramModel(name, nugget, sill, max(major, 1e-12), max(minor, 1e-12),
                                       0.0 if iso else az, self.nuggetCheck.isChecked())
        if iso and self.ev is not None and self.ev.is_directional():
            self.model.azimuth = self.ev.azimuth % 180.0
        self.redraw()

    ###############################################
    # Search ellipse
    ###############################################
    def ellipseParameters(self):
        """(semi-major, semi-minor, direction in integer degrees [0, 180[) or None."""
        if self.model is None:
            return None
        k = self.factorSpin.value()
        major = self.model.range_major * k
        minor = self.model.range_minor * k
        if self.isotropicCheck.isChecked() or np.isclose(major, minor):
            return major, major, 0
        # the direction of the variable dialog is an integer slider
        return major, minor, int(round(self.model.azimuth)) % 180

    def updateEllipseLabel(self, *args):
        p = self.ellipseParameters()
        if p is None:
            self.ellipseLabel.setText("No model")
        elif p[0] == p[1]:
            self.ellipseLabel.setText(f"Circle, Dg = {p[0]:.4g}")
        else:
            self.ellipseLabel.setText(f"Major = {p[0]:.4g}, minor = {p[1]:.4g}, direction = {p[2]}°")

    @pyqtSlot()
    def applyEllipse(self):
        p = self.ellipseParameters()
        if p is None or self.applyCallback is None:
            return
        if self.model.is_pure_nugget():
            if QMessageBox.question(self, "Search ellipse",
                                    "The model is a pure nugget effect: its range has no meaning.\n"
                                    "Apply it anyway ?") != QMessageBox.StandardButton.Yes:
                return
        name = self.variableCombo.currentText()
        if self.applyCallback(name, p[0], p[1], p[2]):
            QMessageBox.information(self, "Search ellipse",
                                    f"Search ellipse of {name} set to: {self.ellipseLabel.text()}")

    ###############################################
    # Variogram weighting of the trend vectors
    ###############################################
    def updateWeightingLabel(self):
        m = self.weightingModels.get(self.variableCombo.currentText())
        self.weightingModelLabel.setText(f"Used: {m}" if m is not None else "No model used for this variable yet")

    @pyqtSlot()
    def useModel(self):
        if self.model is None or self.modelCallback is None:
            return
        if self.model.is_pure_nugget():
            if QMessageBox.question(self, "Variogram weighting",
                                    "The model is a pure nugget effect: all the weights would be close to 0.\n"
                                    "Use it anyway ?") != QMessageBox.StandardButton.Yes:
                return
        name = self.variableCombo.currentText()
        model = mv.VariogramModel(self.model.model, self.model.nugget, self.model.sill, self.model.range_major,
                                  self.model.range_minor, self.model.azimuth, self.model.use_nugget)  # a copy
        if self.modelCallback(name, model):
            self.weightingModels[name] = model
            self.updateWeightingLabel()

    ###############################################
    # Drawing
    ###############################################
    def redraw(self):
        self.updateEllipseLabel()
        self.drawVariogram()
        self.drawDirectional()
        self.drawMap()
        warn = self.model.warnings(self.ev.max_dist) if (self.model is not None and self.ev is not None) else []
        if self.ev is not None and self.ev.valid(self.minPairsSpin.value()).sum() < 3:
            warn.append("Fewer than 3 lag classes have the minimum number of pairs.")
        self.warningLabel.setText("\n".join(warn))

    def plotExperimental(self, ax, ev, color="C0", label=True):
        mp = self.minPairsSpin.value()
        ok = ev.valid(mp)
        weak = ev.valid(1) & ~ok
        ax.plot(ev.mean_dist[ok], ev.gamma[ok], "o", color=color, ms=5, label="Experimental" if label else None)
        ax.plot(ev.mean_dist[weak], ev.gamma[weak], "o", mfc="none", color="0.6", ms=5,
                label=f"< {mp} pairs" if (label and weak.any()) else None)
        return ok

    def drawVariogram(self):
        fig = self.figures["variogram"]
        fig.clear()
        if self.ev is None:
            self.canvases["variogram"].draw_idle()
            return
        ax = fig.add_subplot(111)
        ev = self.ev
        self.plotExperimental(ax, ev)
        for d, g, n in zip(ev.mean_dist, ev.gamma, ev.npairs):
            if n > 0:
                ax.annotate(str(n), (d, g), textcoords="offset points", xytext=(0, 6),
                            ha="center", fontsize=7, color="0.4")
        ax.axhline(ev.variance, color="0.5", ls="--", lw=0.8, label="Sample variance")
        if self.model is not None:
            h = np.linspace(0, ev.max_dist, 300)
            az = ev.azimuth if ev.is_directional() else None
            m = self.model
            r = m.range_in(az)
            ax.plot(h, m(h, az), color="C3", lw=1.8,
                    label=f"{m.model.capitalize()}: C0={m.nugget:.3g}, C={m.sill:.3g}, a={r:.4g}")
            if r <= ev.max_dist:
                ax.axvline(r, color="C3", ls=":", lw=0.8)
        ax.set_xlim(0, ev.max_dist)
        ax.set_ylim(bottom=0)
        ax.set_xlabel("Distance")
        ax.set_ylabel("γ(h)")
        ax.set_title(f"{self.variableCombo.currentText()} - {ev.label()}")
        ax.legend(fontsize=8, loc="best", framealpha=0.8)
        ax.grid(alpha=0.3)
        self.canvases["variogram"].draw_idle()

    def drawDirectional(self):
        fig = self.figures["directional"]
        fig.clear()
        if not self.directional:
            self.canvases["directional"].draw_idle()
            return
        n = len(self.directional)
        ncol = 4 if n > 6 else (3 if n > 4 else 2)
        nrow = int(np.ceil(n / ncol))
        top = max([np.nanmax(np.append(d.gamma, 0)) for d in self.directional] + [self.ev.variance])
        fitted = dict(self.directionalRanges)
        axes = fig.subplots(nrow, ncol, sharex=True, sharey=True, squeeze=False)
        h = np.linspace(0, self.ev.max_dist, 200)
        for k, ax in enumerate(axes.ravel()):
            if k >= n:
                ax.set_visible(False)
                continue
            d = self.directional[k]
            self.plotExperimental(ax, d, label=False)
            ax.axhline(self.ev.variance, color="0.5", ls="--", lw=0.6)
            if self.model is not None:
                ax.plot(h, self.model(h, d.azimuth), color="C3", lw=1.2)
            title = f"{d.azimuth:g}°, n={int(d.npairs.sum())}"
            r = fitted.get(d.azimuth % 180.0)
            if r is not None:
                title += f"\na = {r:.4g}" if np.isfinite(r) else "\nnot fitted"
            ax.set_title(title, fontsize=8)
            ax.tick_params(labelsize=7)
            ax.grid(alpha=0.3)
        axes[0, 0].set_ylim(0, top * 1.15)
        axes[0, 0].set_xlim(0, self.ev.max_dist)
        fig.suptitle(f"{self.variableCombo.currentText()} - directional variograms "
                     f"(tolerance ± {self.toleranceSpin.value():g}°)", fontsize=10)
        self.canvases["directional"].draw_idle()

    def drawMap(self):
        fig = self.figures["map"]
        fig.clear()
        if self.vmap is None:
            self.canvases["map"].draw_idle()
            return
        ex, ny, g, cnt = self.vmap
        g = np.ma.masked_where(cnt < self.minPairsSpin.value(), g)
        ax = fig.add_subplot(111)
        lag = self.ev.lag
        extent = (ex[0] - lag / 2, ex[-1] + lag / 2, ny[0] - lag / 2, ny[-1] + lag / 2)
        im = ax.imshow(g, origin="lower", extent=extent, cmap="viridis", interpolation="nearest")
        fig.colorbar(im, ax=ax, label="γ")
        if self.model is not None and not self.model.is_pure_nugget():
            ex_, ny_ = ellipse_points(self.model.range_major, self.model.range_minor, self.model.azimuth)
            ax.plot(ex_, ny_, color="w", lw=1.5, label="Model ranges")
            a = np.deg2rad(self.model.azimuth)
            R = self.model.range_major
            ax.plot([-R * np.sin(a), R * np.sin(a)], [-R * np.cos(a), R * np.cos(a)], color="w", lw=0.8, ls="--")
        rr = [(a, r) for a, r in self.directionalRanges if np.isfinite(r)]
        if rr:
            a = np.deg2rad([v[0] for v in rr])
            r = np.array([v[1] for v in rr])
            ax.plot(np.r_[r * np.sin(a), -r * np.sin(a)], np.r_[r * np.cos(a), -r * np.cos(a)],
                    "o", color="C1", mec="k", ms=5, label="Directional ranges")
        lim = self.ev.max_dist
        ax.set_xlim(-lim, lim)
        ax.set_ylim(-lim, lim)
        ax.set_aspect("equal")
        ax.set_xlabel("East separation")
        ax.set_ylabel("North separation")
        ax.set_title(f"{self.variableCombo.currentText()} - variogram map (North up)")
        if self.model is not None or rr:
            ax.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, frameon=False)
        self.canvases["map"].draw_idle()

    ###############################################
    # Export
    ###############################################
    def baseName(self):
        return os.path.join(self.workingDir, f"variogram_{self.variableCombo.currentText()}")

    @pyqtSlot()
    def saveFigures(self):
        fileName, _ = QFileDialog.getSaveFileName(self, "Save the figures (one file per tab)",
                                                  self.baseName() + ".png",
                                                  "PNG (*.png);;PDF (*.pdf);;SVG (*.svg)")
        if not fileName:
            return
        root, ext = os.path.splitext(fileName)
        ext = ext or ".png"
        saved = []
        for key, fig in self.figures.items():
            name = f"{root}_{key}{ext}"
            fig.savefig(name, dpi=200)
            saved.append(name)
        self.workingDir = os.path.dirname(fileName)
        self.log("Variogram figures saved:\n" + "\n".join(saved))

    @pyqtSlot()
    def saveParameters(self):
        if self.ev is None:
            return
        fileName, flt = QFileDialog.getSaveFileName(self, "Save the variogram parameters",
                                                    self.baseName() + ".txt",
                                                    "Text report (*.txt);;JSON (*.json)")
        if not fileName:
            return
        name = self.variableCombo.currentText()
        if fileName.lower().endswith(".json"):
            text = mv.parameters_json(name, self.ev, self.model, self.directionalRanges, self.factorSpin.value())
        else:
            text = mv.report(name, self.ev, self.model, self.directional, self.directionalRanges,
                             self.factorSpin.value())
        with open(fileName, "w", encoding="utf-8") as fh:
            fh.write(text)
        self.workingDir = os.path.dirname(fileName)
        self.log(f"Variogram parameters saved in {fileName}")

    def log(self, _text):
        if self.logCallback is not None:
            self.logCallback(_text)

    def accept(self):
        if self.model is not None:
            self.log(f"Variogram of {self.variableCombo.currentText()}: {self.model}")
        super(mstaVariogramDlg, self).accept()


def ellipse_points(major, minor, azimuth, n=181):
    """East / North coordinates of an ellipse centred on 0 whose major axis
    follows the geographic azimuth ``azimuth`` (degrees)."""
    t = np.linspace(0, 2 * np.pi, n)
    u = major * np.cos(t)   # along the major axis
    v = minor * np.sin(t)   # along the minor axis
    a = np.deg2rad(azimuth)
    return u * np.sin(a) + v * np.cos(a), u * np.cos(a) - v * np.sin(a)


def _step(v):
    """Spin box step: a round value about v / 10."""
    if v <= 0:
        return 1.0
    return float(10 ** np.floor(np.log10(v / 2.0)))
