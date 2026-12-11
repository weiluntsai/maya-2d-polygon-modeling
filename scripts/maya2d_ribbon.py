"""Build a front-facing polygon strip from the selected NURBS centerline."""
import math
from bisect import bisect_right

from maya import cmds
from maya.api import OpenMaya as om


def build_selected(width_cm, segments, fit_bends=False):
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
    centers = []
    tangents = []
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
        centers.append(center)
        tangents.append(om.MVector(tangent.x / xy, tangent.y / xy, 0))

    half_widths = [width_cm * .5] * count
    if fit_bends:
        chords = []
        for i in range(segments):
            chord = centers[(i + 1) % count] - centers[i]
            chord.z = 0
            if chord.length() < 1e-8:
                raise ValueError("Two samples coincide in Front view. Adjust the centerline or segment count.")
            chords.append(chord)
        for i, tangent in enumerate(tangents):
            adjacent = []
            if closed or i > 0:
                adjacent.append(chords[(i - 1) % segments].normal())
            if closed or i < segments:
                adjacent.append(chords[i % segments].normal())
            if any(tangent * direction <= 1e-6 for direction in adjacent):
                direction = sum(adjacent, om.MVector())
                if direction.length() < 1e-6:
                    raise ValueError("The centerline doubles back at one sample. Round the turn or increase segments.")
                tangents[i] = direction.normal()
        # Both rails must stay ahead of the preceding cross-section and
        # behind the following one. Each bound applies to one endpoint only.
        for i, chord in enumerate(chords):
            j = (i + 1) % count
            sine = abs((tangents[i] ^ tangents[j]).z)
            if sine > 1e-12:
                for end, other in ((i, j), (j, i)):
                    limit = (chord * tangents[other]) / sine
                    if half_widths[end] >= limit:
                        half_widths[end] = .95 * limit

    points = []
    for center, tangent, half_width in zip(centers, tangents, half_widths):
        offset = om.MVector(-tangent.y, tangent.x, 0) * half_width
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
        cmds.addAttr(transform, longName="minRibbonWidthCm", attributeType="double")
        cmds.setAttr(transform + ".minRibbonWidthCm", 2 * min(half_widths), lock=True)
    except Exception:
        if transform:
            cmds.delete(transform)
        raise
    finally:
        cmds.undoInfo(closeChunk=True)
    return transform
