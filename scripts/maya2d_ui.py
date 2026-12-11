"""Bitmap tracing and planar mesh toolbox for Maya 2024."""
import importlib
from pathlib import Path

from PySide2 import QtWidgets as Q
from PySide2.QtCore import Qt, QEvent
from PySide2.QtGui import QIcon
from maya import cmds, OpenMayaUI
from shiboken2 import wrapInstance

import maya2d_quads
import maya2d_ribbon
import maya2d_shelf
import maya2d_wall

TITLE = "Bitmpa to 2D Polygon"


class PercentageSpinBox(Q.QSpinBox):
    """Replace the previous percentage on entry; Enter only commits the value."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setKeyboardTracking(False)
        self._select_on_release = False
        self.lineEdit().installEventFilter(self)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.selectAll()
        self._select_on_release = event.reason() == Qt.MouseFocusReason

    def eventFilter(self, watched, event):
        result = super().eventFilter(watched, event)
        if watched is self.lineEdit() and event.type() == QEvent.MouseButtonRelease:
            if self._select_on_release:
                self.selectAll()
                self._select_on_release = False
                return True
        return result

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.interpretText()
            self.selectAll()
            event.accept()
            return
        super().keyPressEvent(event)

class PolygonTools(Q.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Polygon2DToolWindow")
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(370)
        self.resize(420, 320)
        self.setStyleSheet("""
            QDialog#Polygon2DToolWindow {background:#2d2d2d;}
            QLabel,QToolButton {color:#e4e4e4;}
            QLabel#title {background:#202020;color:#ededed;font-weight:bold;padding:7px 10px;border-left:3px solid #42caba;}
            QToolButton {background:transparent;border:0;font-weight:bold;padding:2px;}
            QFrame#rule {color:#595959;}
            QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox {background:#252525;color:#eeeeee;border:1px solid #515151;padding:3px;}
            QComboBox QAbstractItemView {background:#353535;color:#eeeeee;selection-background-color:#406762;}
            QLineEdit:focus,QSpinBox:focus,QDoubleSpinBox:focus,QComboBox:focus {border-color:#58b9ac;}
            QPushButton {background:#444444;color:#eeeeee;border:0;padding:5px 8px;}
            QPushButton:hover,QToolButton:hover {background:#535353;}
            QPushButton:pressed {background:#363636;}
            QPushButton#build {border-left:3px solid #e29b54;background:#494949;}
            QPushButton#build:hover {background:#575757;}
            QLabel#result {color:#9cd9ce;}
        """)
        icon = QIcon(str(Path(cmds.internalVar(userPrefDir=True)) / "icons" / "Polygon2D.svg"))
        self.setWindowIcon(icon)
        layout = Q.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)
        title = Q.QLabel(TITLE)
        title.setObjectName("title")
        layout.addWidget(title)

        trace = self.section(layout, "Bitmap Trace")
        self.bitmap = self.file_row(trace, "Bitmap", "Images (*.png *.bmp *.jpg *.jpeg)")
        self.error_px = Q.QDoubleSpinBox()
        self.error_px.setRange(0, 10)
        self.error_px.setSingleStep(.1)
        self.error_px.setValue(.8)
        self.error_px.setSuffix(" px")
        trace.addRow("Trace tolerance", self.error_px)
        self.alpha = Q.QSpinBox()
        self.alpha.setRange(1, 255)
        self.alpha.setValue(128)
        trace.addRow("Alpha threshold", self.alpha)

        mesh = self.section(layout, "Quad Mesh")
        self.svg = self.file_row(mesh, "SVG", "SVG (*.svg)")
        self.mode = Q.QComboBox()
        self.mode.addItems(["Auto-detect silhouette", "General grid"])
        mesh.addRow("Layout", self.mode)
        self.low_density = Q.QCheckBox("Low-density contour")
        self.low_density.setToolTip("Use fewer contour segments for general grids. Keep sharp corner supports and retry at higher detail if the contour fit exceeds 1% of part size.")
        mesh.addRow("", self.low_density)
        self.reduction = PercentageSpinBox()
        self.reduction.setRange(0,90)
        self.reduction.setSingleStep(5)
        self.reduction.setSuffix(" %")
        self.reduction.setToolTip("Target percentage of faces to remove. Boundary and support loops stay fixed; the actual reduction can be lower.")
        mesh.addRow("Target face reduction", self.reduction)
        self.target_quads = Q.QSpinBox()
        self.target_quads.setRange(0, 1000000)
        self.target_quads.setSpecialValueText("Off")
        self.target_quads.setToolTip("Reduction target for each SVG part. Protected rings can limit reduction. Off uses the percentage above.")
        self.target_quads.valueChanged.connect(lambda value: self.reduction.setEnabled(value == 0))
        mesh.addRow("Target quads per part", self.target_quads)
        self.uniform = Q.QCheckBox("Even quad spacing")
        self.uniform.setChecked(True)
        self.uniform.setStyleSheet("color:#eeeeee")
        self.uniform.setToolTip("Even out interior face areas and edge lengths while keeping the contour and its support loops fixed.")
        mesh.addRow("", self.uniform)
        self.band = Q.QDoubleSpinBox()
        self.band.setRange(.5, 1.5)
        self.band.setSingleStep(.1)
        self.band.setValue(1)
        mesh.addRow("Support loop spacing (×)", self.band)
        self.width = Q.QDoubleSpinBox()
        self.width.setRange(.01, 10000)
        self.width.setValue(20)
        self.width.setSuffix(" cm")
        mesh.addRow("Canvas width", self.width)

        actions = self.section(layout, "Actions")
        row = Q.QHBoxLayout()
        row.setSpacing(2)
        for label, action in [("Trace Bitmap to SVG", "trace"), ("Build Mesh from SVG", "mesh")]:
            button = Q.QPushButton(label)
            button.clicked.connect(lambda checked=False, key=action: self.run(key))
            row.addWidget(button, 1)
        actions.addRow(row)
        both = Q.QPushButton("Build Mesh from Bitmap")
        both.setObjectName("build")
        both.setToolTip("Save an SVG next to the bitmap, then create its quad mesh in the current scene.")
        both.clicked.connect(lambda: self.run("both"))
        actions.addRow(both)
        ribbon = self.section(layout, "Curve to Ribbon")
        self.ribbon_width = Q.QDoubleSpinBox()
        self.ribbon_width.setDecimals(3)
        self.ribbon_width.setRange(.001, 10000)
        self.ribbon_width.setValue(.2)
        self.ribbon_width.setSingleStep(.05)
        self.ribbon_width.setSuffix(" cm")
        ribbon.addRow("Line width", self.ribbon_width)
        self.ribbon_segments = Q.QSpinBox()
        self.ribbon_segments.setRange(1, 10000)
        self.ribbon_segments.setValue(48)
        self.ribbon_segments.setToolTip("Total quads along the entire centerline.")
        ribbon.addRow("Segments", self.ribbon_segments)
        self.fit_bends = Q.QCheckBox("Fit tight bends")
        self.fit_bends.setChecked(True)
        self.fit_bends.setToolTip("Keep the centerline and segment count. Narrow only where a quad would fold.")
        ribbon.addRow("", self.fit_bends)
        build_ribbon = Q.QPushButton("Build Ribbon from Selected Curve")
        build_ribbon.setToolTip("Select a NURBS curve drawn in Front view (XY).")
        build_ribbon.clicked.connect(lambda: self.run("ribbon"))
        ribbon.addRow(build_ribbon)
        self.status = Q.QLabel()
        self.status.setObjectName("result")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.status.hide()
        layout.addWidget(self.status)
        layout.addStretch()

    def section(self, layout, name):
        header = Q.QHBoxLayout()
        toggle = Q.QToolButton()
        toggle.setText(name)
        toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toggle.setArrowType(Qt.DownArrow)
        toggle.setCheckable(True)
        toggle.setChecked(True)
        header.addWidget(toggle)
        rule = Q.QFrame()
        rule.setObjectName("rule")
        rule.setFrameShape(Q.QFrame.HLine)
        header.addWidget(rule, 1)
        layout.addLayout(header)
        body = Q.QWidget()
        layout.addWidget(body)
        form = Q.QFormLayout(body)
        form.setContentsMargins(9, 0, 4, 4)
        form.setSpacing(3)
        form.setFieldGrowthPolicy(Q.QFormLayout.AllNonFixedFieldsGrow)
        def expand(opened):
            body.setVisible(opened)
            toggle.setArrowType(Qt.DownArrow if opened else Qt.RightArrow)
            self.adjustSize()
        toggle.toggled.connect(expand)
        return form

    def file_row(self, form, label, pattern):
        edit = Q.QLineEdit()
        edit.setPlaceholderText("Choose a file or paste a path")
        browse = Q.QPushButton("Browse…")
        row = Q.QHBoxLayout()
        row.setSpacing(2)
        row.addWidget(edit, 1)
        row.addWidget(browse)
        def select():
            name, _ = Q.QFileDialog.getOpenFileName(self, "Select " + label, edit.text(), pattern)
            if name:
                edit.setText(name)
        browse.clicked.connect(select)
        form.addRow(label, row)
        return edit

    def run(self, action):
        messages = []
        try:
            if action == "ribbon":
                segments = self.ribbon_segments.value()
                ribbon = maya2d_ribbon.build_selected(self.ribbon_width.value(), segments, self.fit_bends.isChecked())
                messages.append(f"Created {ribbon} ({segments} quads).")
                minimum = cmds.getAttr(ribbon + ".minRibbonWidthCm")
                if minimum < self.ribbon_width.value() - 1e-8:
                    messages.append(f"Tightest bend narrowed to {minimum:.3f} cm.")
            if action in ("both", "trace"):
                src = Path(self.bitmap.text().strip())
                if not src.is_file():
                    raise ValueError("Choose a bitmap first.")
                dest = maya2d_shelf.next_svg(src)
                rings = maya2d_shelf.trace_bitmap(src, dest, self.error_px.value(), self.alpha.value())
                self.svg.setText(str(dest))
                messages.append(f"Saved {dest.name} ({rings} closed contours).")
            if action in ("both", "mesh"):
                src = Path(self.svg.text().strip())
                if not src.is_file():
                    raise ValueError("Choose an SVG first.")
                group = maya2d_quads.build(src, auto_layout=self.mode.currentIndex()==0,
                                           band_scale=self.band.value(), canvas_cm=self.width.value(),
                                           reduction=self.reduction.value(), uniform=self.uniform.isChecked(), low_density=self.low_density.isChecked(),
                                           target_quads=self.target_quads.value())
                shapes = cmds.listRelatives(group, allDescendents=True, type="mesh", fullPath=True)
                total = sum(cmds.polyEvaluate(s, face=True) for s in shapes)
                if self.target_quads.value():
                    target = self.target_quads.value()
                    counts = [cmds.polyEvaluate(shape, face=True) for shape in shapes]
                    details = ", ".join(f"{shape.split('|')[-2]} = {count}" for shape, count in zip(shapes, counts))
                    messages.append(f"Target {target} quads per part. Built {total} total. {details}.")
                    if any(count > target for count in counts):
                        messages.append("Above target with the contour and support loops locked.")
                elif self.reduction.value():
                    original=cmds.getAttr(group+".unreducedFaceCount")
                    messages.append(f"Created {group}: {original} → {total} quads ({100*(1-total/original):.1f}% removed).")
                else:
                    messages.append(f"Created {group} ({total} quads).")
        except Exception as exc:
            messages.append(str(exc))
            cmds.warning(str(exc))
        self.status.setText("\n".join(messages))
        self.status.show()


def show():
    parent = wrapInstance(int(OpenMayaUI.MQtUtil.mainWindow()), Q.QWidget)
    for existing in parent.findChildren(Q.QDialog, "Polygon2DToolWindow"):
        existing.showNormal()
        existing.raise_()
        existing.activateWindow()
        return existing
    for module in (maya2d_wall, maya2d_shelf, maya2d_quads, maya2d_ribbon):
        importlib.reload(module)
    dialog = PolygonTools(parent)
    dialog.show()
    return dialog
