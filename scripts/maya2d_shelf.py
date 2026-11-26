"""Maya 2024 shelf commands for tracing cutouts and loading the approved mesh."""
from pathlib import Path
from xml.etree import ElementTree as ET
import os
import tempfile


def trace_bitmap(source, target, tolerance=0.8, alpha_threshold=128):
    import cv2
    import numpy as np
    from PySide2.QtGui import QImage

    img = QImage(str(source))
    if img.isNull():
        raise ValueError("Maya could not read the selected image.")
    img = img.convertToFormat(QImage.Format_RGBA8888)
    ptr = img.constBits()
    if hasattr(ptr, "setsize"):
        ptr.setsize(img.byteCount())
    rgba = np.frombuffer(ptr, np.uint8).reshape(img.height(), img.bytesPerLine())[:, :4*img.width()].reshape(img.height(), img.width(), 4)
    alpha = rgba[:, :, 3]
    if alpha.min() < 255:
        mask = np.uint8(alpha >= alpha_threshold) * 255
    else:
        grey = cv2.cvtColor(rgba, cv2.COLOR_RGBA2GRAY)
        if grey.min() == grey.max():
            raise ValueError("Use a transparent cutout or a dark silhouette on white.")
        _, mask = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    rings = []
    for contour in contours:
        ring = cv2.approxPolyDP(contour, tolerance, True)
        if len(ring) < 3 or cv2.contourArea(ring) == 0:
            ring = contour
        if len(ring) >= 3 and cv2.contourArea(ring) > 0:
            rings.append(ring[:, 0].tolist())
    if not rings:
        raise ValueError("No closed silhouette was found.")
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                     viewBox=f"0 0 {img.width()} {img.height()}",
                     width=str(img.width()), height=str(img.height()))
    geometry = " ".join("M " + " L ".join(f"{x+.5:g},{y+.5:g}" for x,y in ring) + " Z" for ring in rings)
    ET.SubElement(svg, "path", {"d": geometry, "fill-rule": "evenodd", "fill": "#000000"})
    with tempfile.NamedTemporaryFile(dir=Path(target).parent, delete=False) as temp:
        pending = Path(temp.name)
    try:
        ET.ElementTree(svg).write(pending, encoding="utf-8", xml_declaration=True)
        os.replace(pending, target)
    finally:
        pending.unlink(missing_ok=True)
    return len(rings)


def convert():
    from maya import cmds
    files = cmds.fileDialog2(caption="Trace silhouette", fileMode=1, fileFilter="Bitmap (*.png *.bmp *.jpg *.jpeg)")
    if not files:
        return
    source = Path(files[0])
    target = next_svg(source)
    try:
        count = trace_bitmap(source, target)
    except (ValueError, OSError, ImportError) as exc:
        cmds.warning(str(exc))
        return
    cmds.confirmDialog(title="PNG to SVG", message=f"{count} closed contours\n{target}", button=["OK"])


def next_svg(source):
    target = source.with_suffix(".svg")
    index = 1
    while target.exists():
        target = source.with_name(f"{source.stem}_trace{index}.svg")
        index += 1
    return target


def import_bear():
    from maya import cmds
    scene = Path(__file__).with_name("bear_topology_clean_2024.ma")
    if not scene.exists():
        scene = Path(__file__).resolve().parents[1] / "sample" / scene.name
    cmds.file(str(scene), i=True, type="mayaAscii", namespace="bear2D", mergeNamespacesOnClash=False)
