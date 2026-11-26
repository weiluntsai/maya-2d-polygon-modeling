"""Polygon2D tool window for Maya 2024."""
import importlib
from pathlib import Path
from PySide2 import QtWidgets as Q
from PySide2.QtCore import Qt
from PySide2.QtGui import QIcon
from maya import cmds, OpenMayaUI
from shiboken2 import wrapInstance

import maya2d_quads
import maya2d_shelf
import maya2d_wall


class PolygonTools(Q.QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setObjectName("Polygon2DToolWindow")
        self.setWindowTitle("Polygon2D｜剪影建模")
        self.setMinimumWidth(500)
        self.setStyleSheet("""
            QDialog#Polygon2DToolWindow {background:#202832; color:#ecf3f7;}
            QLabel,QGroupBox {color:#d5e1e9;}
            QLabel#toolTitle {font-size:22px; font-weight:600; color:#edf7fa;}
            QGroupBox {background:#283440; border:1px solid #455663; border-radius:7px;
                       margin-top:9px; padding:16px 10px 8px; font-weight:600;}
            QGroupBox::title {subcontrol-origin:margin; left:14px; color:#a4e1eb;}
            QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox {background:#1c252d;color:#edf5f8;
                      border:1px solid #596977; border-radius:3px; padding:4px;min-height:20px;}
            QLineEdit:focus,QSpinBox:focus,QDoubleSpinBox:focus,QComboBox:focus {border-color:#38c8e5;}
            QPushButton {background:#394b5a;color:#f4f7fa;border:1px solid #596c7a;
                         padding:5px 12px;border-radius:4px;min-height:18px;}
            QPushButton:hover {background:#465d6e;}
            QPushButton#buildAll {background:#38c8e5;color:#102630;border:0;font-weight:600;padding:9px;}
            QPushButton#buildAll:hover {background:#72dbee;}
            QLabel#result {color:#b9d8e8;}
        """)
        layout=Q.QVBoxLayout(self)
        layout.setContentsMargins(18,16,18,16)
        layout.setSpacing(12)
        header=Q.QHBoxLayout()
        icon=QIcon(str(Path(cmds.internalVar(userPrefDir=True))/"icons"/"Polygon2D.svg"))
        if not icon.isNull():
            self.setWindowIcon(icon)
            logo=Q.QLabel()
            logo.setPixmap(icon.pixmap(42,42))
            header.addWidget(logo)
        title=Q.QLabel("Polygon2D  剪影建模")
        title.setObjectName("toolTitle")
        header.addWidget(title,1)
        bear_btn=Q.QPushButton("匯入熊身範例")
        bear_btn.setToolTip("將 654 面熊身模型匯入目前場景")
        bear_btn.clicked.connect(lambda: self.run("bear"))
        header.addWidget(bear_btn)
        layout.addLayout(header)
        trace=Q.QGroupBox("點陣圖描圖")
        layout.addWidget(trace)
        form=Q.QFormLayout(trace)
        self.bitmap=self.file_row(form,"點陣圖","Images (*.png *.bmp *.jpg *.jpeg)")
        self.error_px=Q.QDoubleSpinBox()
        self.error_px.setRange(0,10)
        self.error_px.setSingleStep(.1)
        self.error_px.setValue(.8)
        self.error_px.setSuffix(" px")
        form.addRow("輪廓簡化容許誤差",self.error_px)
        self.alpha=Q.QSpinBox()
        self.alpha.setRange(1,255)
        self.alpha.setValue(128)
        form.addRow("透明圖 Alpha 門檻",self.alpha)
        trace_btn=Q.QPushButton("轉成 SVG")
        trace_btn.clicked.connect(lambda: self.run("trace"))
        form.addRow(trace_btn)
        model=Q.QGroupBox("四邊面建模")
        layout.addWidget(model)
        form=Q.QFormLayout(model)
        self.svg=self.file_row(form,"SVG","SVG (*.svg)")
        self.mode=Q.QComboBox()
        self.mode.addItems(["自動辨識輪廓","一般網格"])
        form.addRow("佈線方式",self.mode)
        self.band=Q.QDoubleSpinBox()
        self.band.setRange(.5,1.5)
        self.band.setSingleStep(.1)
        self.band.setValue(1)
        self.band.setSuffix(" ×")
        form.addRow("支撐環線間距倍率",self.band)
        self.width=Q.QDoubleSpinBox()
        self.width.setRange(.01,10000)
        self.width.setValue(20)
        self.width.setSuffix(" cm")
        form.addRow("SVG 畫布對應寬度",self.width)
        mesh_btn=Q.QPushButton("從 SVG 建模")
        mesh_btn.clicked.connect(lambda: self.run("mesh"))
        form.addRow(mesh_btn)
        both=Q.QPushButton("點陣圖 → SVG → 建模")
        both.setObjectName("buildAll")
        both.clicked.connect(lambda: self.run("both"))
        layout.addWidget(both)
        self.status=Q.QLabel()
        self.status.setObjectName("result")
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.status.hide()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def file_row(self,form,label,pattern):
        edit=Q.QLineEdit()
        edit.setPlaceholderText("選擇檔案或貼上路徑")
        browse=Q.QPushButton("瀏覽…")
        row=Q.QHBoxLayout()
        row.addWidget(edit)
        row.addWidget(browse)
        def select():
            name,_=Q.QFileDialog.getOpenFileName(self,label,edit.text(),pattern)
            if name:
                edit.setText(name)
        browse.clicked.connect(select)
        form.addRow(label,row)
        return edit

    def run(self,action):
        messages=[]
        try:
            if action=="bear":
                maya2d_shelf.import_bear()
                messages.append("已匯入熊身範例（654 個四邊面）")
            if action in ("both","trace"):
                src=Path(self.bitmap.text().strip())
                if not src.is_file():
                    raise ValueError("請先選取點陣圖。")
                dest=maya2d_shelf.next_svg(src)
                rings=maya2d_shelf.trace_bitmap(src,dest,self.error_px.value(),self.alpha.value())
                self.svg.setText(str(dest))
                messages.append(f"已儲存 {dest.name}（{rings} 個輪廓）")
            if action in ("both","mesh"):
                src=Path(self.svg.text().strip())
                if not src.is_file():
                    raise ValueError("請先選取 SVG。")
                group=maya2d_quads.build(src,auto_layout=self.mode.currentIndex()==0,
                                          band_scale=self.band.value(),canvas_cm=self.width.value())
                shapes=cmds.listRelatives(group,allDescendents=True,type="mesh",fullPath=True)
                total=sum(cmds.polyEvaluate(s,face=True) for s in shapes)
                messages.append(f"已建立 {group}（{total} 個四邊面）")
        except Exception as exc:
            messages.append(str(exc))
            cmds.warning(str(exc))
        self.status.setText("\n".join(messages))
        self.status.show()


def show():
    parent=wrapInstance(int(OpenMayaUI.MQtUtil.mainWindow()),Q.QWidget)
    for existing in parent.findChildren(Q.QDialog,"Polygon2DToolWindow"):
        existing.showNormal()
        existing.raise_()
        existing.activateWindow()
        return existing
    for module in (maya2d_wall,maya2d_shelf,maya2d_quads):
        importlib.reload(module)
    dialog=PolygonTools(parent)
    dialog.show()
    return dialog
