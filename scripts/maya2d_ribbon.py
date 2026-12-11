"""Build a front-facing polygon strip from the selected NURBS centerline."""
import math
from bisect import bisect_right

from maya import cmds
from maya.api import OpenMaya as om


def build_selected(width_cm, segments):
    if not math.isfinite(width_cm) or width_cm <= 0 or not isinstance(segments, int) or segments < 1:
        raise ValueError("Use a positive width and at least one segment.")
    selected = cmds.ls(selection=True, objectsOnly=True, long=True) or []
    if len(selected) != 1:
        raise ValueError("Select one NURBS centerline in the scene.")
    node = selected[0]
    if cmds.nodeType(node) == "transform":
        shapes = cmds.listRelatives(node, shapes=True, noIntermediate=True, fullPath=True, type="nurbsCurve") or []
        if len(shapes) != 1:
            raise ValueError("Select a transform containing one NURBS curve.")
        node = shapes[0]
    if cmds.nodeType(node) != "nurbsCurve":
        raise ValueError("Select a NURBS curve in the scene.")

    selection = om.MSelectionList()
    selection.add(node)
    path = selection.getDagPath(0)
    curve = om.MFnNurbsCurve(path)
    closed = curve.form != om.MFnNurbsCurve.kOpen
    if closed and segments < 3:
        raise ValueError("Closed curves need at least three segments.")
    # Tabulate arc length in world space, including non-uniform parent scaling.
    start, end = curve.knotDomain
    knots = sorted({start, end, *(k for k in curve.knots() if start < k < end)})
    params = [start]
    distances = [0.0]
    last = curve.getPointAtParam(start, om.MSpace.kWorld)
    for lo, hi in zip(knots, knots[1:]):
        steps = max(16, math.ceil(segments * 4 * (hi - lo) / (end - start)))
        for step in range(1, steps + 1):
            param = lo + (hi - lo) * step / steps
            current = curve.getPointAtParam(param, om.MSpace.kWorld)
            distance = (current - last).length()
            if distance > 0:
                params.append(param)
                distances.append(distances[-1] + distance)
            last = current
    length = distances[-1]
    if length < 1e-8:
        raise ValueError("The centerline has zero length.")
    count = segments if closed else segments + 1
    points = []
    for i in range(count):
        distance = length * i / segments
        j = min(bisect_right(distances, distance), len(params) - 1)
        fraction = (distance - distances[j-1]) / (distances[j] - distances[j-1])
        param = params[j-1] + fraction * (params[j] - params[j-1])
        center = curve.getPointAtParam(param, om.MSpace.kWorld)
        tangent = curve.tangent(param, om.MSpace.kWorld)
        xy = math.hypot(tangent.x, tangent.y)
        if xy < 1e-8:
            raise ValueError("Draw the centerline in Front view (XY). A tangent points along Z.")
        offset = om.MVector(-tangent.y, tangent.x, 0) * (0.5 * width_cm / xy)
        points.extend((center + offset, center - offset))

    indices = []
    for i in range(segments):
        j = (i + 1) % count
        face = [2*i, 2*i+1, 2*j+1, 2*j]
        edges = [points[face[(k+1) % 4]] - points[face[k]] for k in range(4)]
        if any((edge ^ edges[(k+1) % 4]).z <= 0 for k, edge in enumerate(edges)):
            raise ValueError("A quad folds in Front view. Increase segments or reduce line width.")
        indices.extend(face)

    cmds.undoInfo(openChunk=True, chunkName="Curve to Ribbon")
    transform = None
    try:
        transform = cmds.createNode("transform", name="curveRibbon#", skipSelect=True)
        selection.clear()
        selection.add(transform)
        mesh = om.MFnMesh()
        mesh.create(points, [4]*segments, indices, parent=selection.getDependNode(0))
        cmds.sets(transform, edit=True, forceElement="initialShadingGroup")
    except Exception:
        if transform:
            cmds.delete(transform)
        raise
    finally:
        cmds.undoInfo(closeChunk=True)
    return transform
