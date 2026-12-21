# -*- coding: utf-8 -*-

from .ui_msta_text_file_analysis import Ui_msta_text_file_analysis
from qgis.PyQt import QtGui, QtWidgets
import numpy as np

XCOORDTEXT = ["x", "lon", "long", "longitude", "coordx", "xx", "xcoord"]
YCOORDTEXT = ["y", "lat", "latitude", "coordy", "yy", "ycoord"]

# -------------------------------------------------------
# A line is empty when it has no character other than blanks and separators
# (e.g. "", "   ", ";;;" for a CSV file exported with empty rows).
def isEmptyLine(_line, _separator):
    stripped = _line.strip()
    if stripped == "":
        return True
    return all(field.strip() == "" for field in stripped.split(_separator))

# -------------------------------------------------------
# Return the lines of the text file after the _skip first lines,
# without the empty lines, so that they can be given to np.genfromtxt.
# With a comma decimal separator, the decimal commas of the data lines are
# replaced by dots (the header line, if any, is kept as is).
def readDataLines(_fileName, _separator, _skip=0, _decimalSeparator='.', _header=False):
    lines = []
    with open(_fileName, mode="r") as textFile:
        for number, line in enumerate(textFile):
            if number < _skip:
                continue
            if isEmptyLine(line, _separator):
                continue
            line = line.rstrip("\r\n")
            isHeader = _header and len(lines) == 0
            if _decimalSeparator == ',' and _separator != ',' and not isHeader:
                line = line.replace(',', '.')
            lines.append(line)
    return lines

# Values read as missing (NaN) in a data file, in addition to the empty field
MISSINGVALUES = ("na", "nan", "null", "n/a", "-")

# -------------------------------------------------------
# Convert the data lines (from readDataLines) into a float array
# (number of lines, number of columns) for the columns _colIds.
# Missing values (empty field, NA, NaN...) are read as NaN.
# Raise ValueError if a value is not a number or a line has too few fields.
def parseDataLines(_lines, _separator, _colIds, _header=False):
    values = np.full((max(len(_lines) - (1 if _header else 0), 0), len(_colIds)), np.nan)
    row = 0
    for number, line in enumerate(_lines):
        if _header and number == 0:
            continue
        fields = line.strip().split(_separator)
        for col, colId in enumerate(_colIds):
            if colId >= len(fields):
                raise ValueError(f"Data line {number+1} has only {len(fields)} field(s): {line}")
            field = fields[colId].strip().strip('"').strip("'").strip()
            if field == "" or field.lower() in MISSINGVALUES:
                continue
            try:
                values[row, col] = float(field)
            except ValueError:
                raise ValueError(f"Data line {number+1}: '{field}' is not a number")
        row += 1
    return values

class IDNAME(object):
    def __init__(self, _id, _name):
        self.ID = _id
        self.NAME = _name
    def setID(self, _id):
        self.ID = _id
    def setNAME(self, _name):
        self.NAME = _name
    def getID(self):
        return self.ID
    def getNAME(self):
        return self.NAME
    def __repr__(self):
        return(f'ID:{self.ID} NAME:{self.NAME}')

# -------------------------------------------------------
# -------------------------------------------------------
#        CLASS FOR TEXT IMPORT DIALOG MANAGEMENT
# -------------------------------------------------------
# -------------------------------------------------------
class pyMstaTextFileAnalysisDialog(QtWidgets.QDialog, Ui_msta_text_file_analysis):
    def __init__(self, initFileName, parent=None):
        super(pyMstaTextFileAnalysisDialog, self).__init__(parent)
        self.setupUi(self)
        # Initialisation
        self.setWindowTitle(initFileName)
        # Variables
        self.fileName = initFileName
        self.currentSeparator = ' '
        self.firstLineAsHeader = False
        self.numberLineToSkip = 0
        self.lineItemsList = list()
        self.variableNameList = list()
        self.sampleNameIndex = IDNAME(-1, '')
        self.xCoordinatesIndex = IDNAME(-1, '')
        self.yCoordinatesIndex = IDNAME(-1, '')
        self.decimalSeparator = '.' # Default is dot
        # Connections definition
        self.radioSpace.toggled.connect(self.spaceToggled)
        self.radioTabulation.toggled.connect(self.tabulationToggled)
        self.radioComma.toggled.connect(self.commaToggled)
        self.radioSimilicon.toggled.connect(self.similiconToggled)
        self.radioPipe.toggled.connect(self.pipeToggled)
        self.radioOther.toggled.connect(self.otherToggled)
        self.checkBoxHeader.toggled.connect(self.headerToggled)
        self.checkBoxCommaSeparator.toggled.connect(self.commaSeparatorToggled)
        self.xCoordComboBox.currentTextChanged.connect(self.setXCoord)
        self.yCoordComboBox.currentTextChanged.connect(self.setYCoord)
        self.spinBoxSkipLine.valueChanged.connect(self.lineToSkip)
        self.lineEditOther.textChanged.connect(self.separatorOther)
        self.sampleNameComboBox.currentIndexChanged.connect(self.sampleNameToggled)
        self.sampleNameGroupBox.toggled.connect(self.sampleNameGroupToggled)
        self.numberofLinesToRead.valueChanged.connect(self.setNumberofLinesToRead)
        self.allLinesToRead.toggled.connect(self.setAllLinesToRead)
        # Comma decimal separator is not allowed if the comma is the field separator
        self.checkBoxCommaSeparator.setEnabled(not self.radioComma.isChecked())
        self.updateTableView()
        
    #----------------------------------------------------
    # Set of functions related to widgets connection
    def spaceToggled(self, _value):
        if not _value:
            return
        self.currentSeparator = ' '
        self.updateTableView()
        
    def tabulationToggled(self, _value):
        if not _value:
            return
        self.currentSeparator = '\t'
        self.updateTableView()
    
    def commaToggled(self, _value):
        # The comma cannot be both the field and the decimal separator
        self.checkBoxCommaSeparator.setEnabled(not _value)
        if _value:
            self.checkBoxCommaSeparator.setChecked(False)
        if not _value:
            return
        self.currentSeparator = ','
        self.updateTableView()
        
    def similiconToggled(self, _value):
        if not _value:
            return
        self.currentSeparator = ';'
        self.updateTableView()
        
    def pipeToggled(self, _value):
        if not _value:
            return
        self.currentSeparator = '|'
        self.updateTableView()
        
    def otherToggled(self, _value):
        if not _value:
            return
        separator = self.lineEditOther.text()
        if separator != "":
            self.currentSeparator = separator
            self.updateTableView()
        
    def headerToggled(self, _value):
        if self.checkBoxHeader.isChecked():
            self.firstLineAsHeader = True
        else:
            self.firstLineAsHeader = False
        self.updateTableView()
    
    def lineToSkip(self, _value):
        linestoread = self.numberofLinesToRead.value()
        if self.numberLineToSkip < _value:
            self.numberofLinesToRead.setValue(linestoread+1)
        else:
            self.numberofLinesToRead.setValue(linestoread-1)
        self.numberLineToSkip = _value
        self.updateTableView()
        
    #def linesToAnalyse(self, _value):
    #    self.numberLinesToAnalyse = _value
    #    self.updateTableView()
        
    def separatorOther(self, _other):
        if _other != "":
            self.currentSeparator = _other
            self.updateTableView()

    def commaSeparatorToggled(self, _value):
        if self.checkBoxCommaSeparator.isChecked():
            self.decimalSeparator = ','
        else:
            self.decimalSeparator = '.'
        self.updateTableView()
            
    def setXCoord(self, _value):
        if len(_value) == 0:
            return
        self.xCoordinatesIndex = IDNAME(self.xCoordComboBox.currentIndex(), _value)
        
    def setYCoord(self, _value):
        if len(_value) == 0:
            return
        self.yCoordinatesIndex = IDNAME(self.yCoordComboBox.currentIndex(), _value)

    def getXIndex(self):
        return self.xCoordinatesIndex.getID()

    def getYIndex(self):
        return self.yCoordinatesIndex.getID()

    def getXName(self):
        return self.xCoordinatesIndex.getNAME()

    def getYName(self):
        return self.yCoordinatesIndex.getNAME()
    
    # Select the X and Y coordinate columns after the combo boxes are (re)filled:
    # keep the previous choice if the column still exists, otherwise look for a
    # usual coordinate name (x, lon, y, lat...), otherwise first and second columns.
    def selectCoordinates(self, _previousX='', _previousY=''):
        items = [self.xCoordComboBox.itemText(i) for i in range(self.xCoordComboBox.count())]
        if len(items) == 0:
            return
        def find(_previous, _names, _default):
            if _previous in items:
                return items.index(_previous)
            for i, item in enumerate(items):
                if item.strip().strip('"').lower() in _names:
                    return i
            return min(_default, len(items) - 1)
        xi = find(_previousX, XCOORDTEXT, 0)
        yi = find(_previousY, YCOORDTEXT, 1)
        self.xCoordComboBox.setCurrentIndex(xi)
        self.yCoordComboBox.setCurrentIndex(yi)
        self.xCoordinatesIndex = IDNAME(xi, items[xi])
        self.yCoordinatesIndex = IDNAME(yi, items[yi])

    # OK button: X and Y must be two different columns
    def accept(self):
        if self.xCoordComboBox.count() > 0 and self.getXIndex() == self.getYIndex():
            QtWidgets.QMessageBox.warning(self, "Text file analysis", 'X and Y coordinates must be different.')
            return
        super(pyMstaTextFileAnalysisDialog, self).accept()

    def sampleNameGroupToggled(self, _value):
        self.sampleNameComboBox.setEnabled(_value)
        # if not self.sampleNameComboBox.isEnabled():
        #     self.sampleNameIndex = IDNAME(-1, '')

    def sampleNameToggled(self, _index):
        if not self.sampleNameComboBox.isEnabled():
            self.sampleNameIndex = IDNAME(-1, '')
            return
        self.sampleNameIndex = IDNAME(self.sampleNameComboBox.currentIndex(),self.sampleNameComboBox.currentText())

    def getSampleNameIndex(self):
        return self.sampleNameIndex.getID()

    def getSampleName(self):
        return self.sampleNameIndex.getNAME()

    def setNumberofLinesToRead(self, _value):
        self.updateTableView()

    def setAllLinesToRead(self):
        self.updateTableView()

    # this return the number of line to skip when reading data from text file
    def getNumberOfFirstLineToSkip(self):
        return self.numberLineToSkip

    # Return the data lines of the file (header included if any),
    # after the lines to skip and without the empty lines
    # Return the values of the columns _colIds as a float array (missing values: NaN)
    def getDataValues(self, _colIds):
        return parseDataLines(self.getDataLines(), self.currentSeparator, _colIds, self.firstLineAsHeader)

    def getDataLines(self):
        return readDataLines(self.fileName, self.currentSeparator, self.numberLineToSkip,
                             self.decimalSeparator, self.firstLineAsHeader)
        
    #-------------------------------------------------------
    # Update the tableView widget base on the user choosen settings
    def updateTableView(self):
        try:
            # Test opening the file
            with open(self.fileName, mode="r") as textFile:
                fields = []
                self.variableNameList.clear()
                currentFileLineNumber = 0
                firstLineToTreat = True
                coordinatesToSelect = True
                previousX = self.xCoordComboBox.currentText()
                previousY = self.yCoordComboBox.currentText()
                self.xCoordComboBox.clear()
                self.yCoordComboBox.clear()
                self.sampleNameComboBox.clear()
                self.tableAnalysisResult.setRowCount(0)
                self.tableAnalysisResult.setColumnCount(0)
        
                # Read the file until the end
                # Choice to read the file line by line is done because file can have a huge size
                while True:
                    line = textFile.readline()
                    # End of file
                    if line == "":
                        break
                    currentFileLineNumber += 1
                    if (currentFileLineNumber > self.numberofLinesToRead.value()) and (self.allLinesToRead.isChecked() == False):
                        break
                    if self.numberLineToSkip >= currentFileLineNumber:
                        continue
                    # Empty lines are ignored
                    if isEmptyLine(line, self.currentSeparator):
                        continue
                    fields = line.strip().split(self.currentSeparator)
                    # Analysis of the first line
                    if firstLineToTreat:
                        firstLineToTreat = False
                        # First line containts variable names
                        if self.firstLineAsHeader:
                            self.tableAnalysisResult.setColumnCount(len(fields))
                            self.tableAnalysisResult.setHorizontalHeaderLabels(fields)
                            self.xCoordComboBox.addItems(fields)
                            self.yCoordComboBox.addItems(fields)
                            self.sampleNameComboBox.addItems(fields)
                            i = 0
                            for field in fields:
                                self.variableNameList.append(IDNAME(i,field))
                                i += 1
                            # the current line of the file is treated as header, so read next line
                            continue
                        # First line containts data directly
                        self.tableAnalysisResult.setColumnCount(len(fields))
                        for i in range(len(fields)):
                            # Set the default name of the columns, i.e. variable names
                            item = QtWidgets.QTableWidgetItem(f'V{i+1}')
                            self.tableAnalysisResult.setHorizontalHeaderItem(i,item)
                            self.xCoordComboBox.addItem(f'V{i+1}')
                            self.yCoordComboBox.addItem(f'V{i+1}')
                            self.sampleNameComboBox.addItem(f'V{i+1}')
                            self.variableNameList.append(IDNAME(i,f'V{i+1}'))
                    if coordinatesToSelect:
                        coordinatesToSelect = False
                        self.selectCoordinates(previousX, previousY)
                    self.tableAnalysisResult.insertRow(self.tableAnalysisResult.rowCount())
                    # Check for the number of fields, it must be the same all along the file
                    if len(fields) != self.tableAnalysisResult.columnCount():
                        QtWidgets.QMessageBox.warning(self, "Text file analysis", "Number of fields at line {} is not equal to {}".format(currentFileLineNumber, self.tableAnalysisResult.columnCount()))
                        return
                    # Fill the table view
                    self.lineItemsList = []
                    for f in range(len(fields)):
                        # Show the values as they will be read (decimal comma converted to dot)
                        if self.decimalSeparator == ',' and self.currentSeparator != ',':
                            item = QtWidgets.QTableWidgetItem(fields[f].replace(",", "."))
                        else:
                            item = QtWidgets.QTableWidgetItem(fields[f])
                        self.lineItemsList.append(item)
                        self.tableAnalysisResult.setItem(self.tableAnalysisResult.rowCount()-1, f, item)
        except IOError:
            QtWidgets.QMessageBox.information(self, "Text file analysis", f'An error occured with file:\n{self.fileName}')
            return
        textFile.close()

    #----------------------------------------------------
    # Return the list of :
    # - Coordinates 
    # - Coordinates name
    # - variables ID
    # - Variables name      
    def getDataVarCoordsList(self):
        retListVarNames = []
        retListVarIds = []
        retListCoordsNames = []
        retListCoordsIds = []
        if self.getSampleNameIndex() != -1:
            for idname in self.variableNameList:
                if idname.getNAME() == self.getSampleName():
                    self.variableNameList.pop(self.variableNameList.index(idname))
        if self.getXIndex() == self.getYIndex():
            QtWidgets.QMessageBox.critical(self, "Text file analysis", 'X and Y coordinates must be different.')
            return retListCoordsIds, retListCoordsNames, retListVarIds, retListVarNames
        for idname in self.variableNameList:
            if idname.getID() != self.getXIndex() and idname.getID() != self.getYIndex():
                retListVarIds.append(idname.getID())
                retListVarNames.append(idname.getNAME())
        retListCoordsIds = [self.getXIndex(), self.getYIndex()]
        retListCoordsNames = [self.getXName(), self.getYName()]
        return retListCoordsIds, retListCoordsNames, retListVarIds, retListVarNames