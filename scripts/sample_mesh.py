import sys
from pathlib import Path
from xml.etree import ElementTree
import re
import math
import numpy as np

folder = Path(sys.argv[1]).resolve()
svg = ElementTree.parse(folder / "bear.svg")
path = svg.find(".//{*}path")
blocks = re.findall(r"([mclz])([^mclz]*)", path.attrib["d"])
assert "".join(command for command, _ in blocks) == "mclcz"
points = []
for command, coordinates in blocks:
    pairs = np.array([float(n) for n in re.findall(r"[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?", coordinates)]).reshape(-1,2)
    if command == "m":
        current = pairs[0]
        points.append(current.copy())
    elif command == "c":
        for a, b, end in pairs.reshape(-1,3,2):
            for t in np.linspace(0,1,81)[1:]:
                points.append(current + 3*(1-t)**2*t*a + 3*(1-t)*t*t*b + t**3*end)
            current = current + end
    elif command == "l":
        for delta in pairs:
            current = current + delta
            points.append(current.copy())
points.append(points[0])
curve = np.array(points)
keep = np.r_[True,np.linalg.norm(np.diff(curve,axis=0),axis=1)>1.e-8]
curve = curve[keep]
arc = np.r_[0,np.cumsum(np.linalg.norm(np.diff(curve,axis=0),axis=1))]
perimeter = arc[-1]
def sample(s):
    return np.stack([np.interp(np.asarray(s)%perimeter,arc,axis) for axis in curve.T],axis=-1)

# Find the strongest inward turn in each contiguous run, using two arc-length scales.
grid = np.linspace(0,perimeter,int(perimeter),endpoint=False)
p = sample(grid)
a = p-sample(grid-18)
b = sample(grid+18)-p
turn = np.degrees(np.arctan2(np.cross(a,b),np.sum(a*b,axis=1)))
corners = []
for i in np.argsort(turn):
    if turn[i] > -17:
        break
    dist = np.abs((grid[i]-np.array(corners)+perimeter/2)%perimeter-perimeter/2)
    if all(dist>45):
        corners.append(grid[i])
corners.sort()
print("corner xy/angles",[(p[abs(grid-s).argmin()].round().astype(int).tolist(),round(turn[abs(grid-s).argmin()])) for s in corners])

def unit(v):
    return v / np.linalg.norm(v,axis=1)[:,None]

# Choose four broad convex points for the four corners of an interior structured grid.
patch_corners = sorted(grid[np.argmax(p @ vec)] for vec in [[-1,-1],[1,-1],[1,1],[-1,1]])
def side_stations(start, end):
    span = end-start
    special = sorted([s+delta+k*perimeter-start for s in corners for delta in [-5,0,5] for k in [0,1] if start < s+delta+k*perimeter < end])
    return np.array([0,*special,span])
stops = [side_stations(s,t) for s,t in zip(patch_corners,patch_corners[1:]+[patch_corners[0]+perimeter])]
divisions = [np.maximum(1,np.rint(np.diff(st)/26).astype(int)) for st in stops]
for a,b in [(0,2),(1,3)]:
    target = max(sum(divisions[a]),sum(divisions[b]))
    for idx in (a,b):
        while sum(divisions[idx]) < target:
            divisions[idx][np.argmax(np.diff(stops[idx])/divisions[idx])] += 1
stations=[]
for start,st,ds in zip(patch_corners,stops,divisions):
    for a,b,n in zip(st,st[1:],ds):
        stations.extend(start+np.linspace(a,b,n,endpoint=False))
outer = sample(stations)
segment = unit(np.roll(outer,-1,axis=0)-outer)
normal = np.stack([-segment[:,1],segment[:,0]],axis=1)
prev = np.roll(normal,1,axis=0)
miter = (prev+normal)/(1+np.sum(prev*normal,axis=1))[:,None]
inner = outer+5*miter
transition = outer+14*miter
n = len(outer)
u, v = [sum(d) for d in divisions[:2]]
boundary = [(i,0) for i in range(u)]+[(u,j) for j in range(v)]+[(i,v) for i in range(u,0,-1)]+[(0,j) for j in range(v,0,-1)]
surface = np.zeros((u+1,v+1,2))
for ij,point in zip(boundary,transition):
    surface[ij] = point
for i in range(1,u):
    surface[i,1:-1] = np.linspace(surface[i,0],surface[i,-1],v+1)[1:-1]
for iteration in range(5000):
    old = surface[1:-1,1:-1].copy()
    surface[1:-1,1:-1] = (surface[2:,1:-1]+surface[:-2,1:-1]+surface[1:-1,2:]+surface[1:-1,:-2])/4
    if np.max(abs(surface[1:-1,1:-1]-old)) < 1.e-6:
        break
coords = list(outer)+list(inner)+list(transition)
indices = {ij:2*n+k for k,ij in enumerate(boundary)}
for i in range(1,u):
    for j in range(1,v):
        indices[i,j] = len(coords)
        coords.append(surface[i,j])
faces = []
for offset in [0,n]:
    for k in range(n):
        nxt = (k+1)%n
        faces.append([offset+k,offset+nxt,offset+n+nxt,offset+n+k])
for i in range(u):
    for j in range(v):
        faces.append([indices[i,j],indices[i+1,j],indices[i+1,j+1],indices[i,j+1]])
coords = np.array(coords)
face_ids = np.array(faces)
# Untangle concave boundary neighborhoods by moving only the free interior vertices.
# Each counterclockwise corner imposes a positive signed-area constraint.
def det(first, second):
    return first[...,0]*second[...,1]-first[...,1]*second[...,0]

for iteration in range(1800):
    polys = coords[face_ids]
    edges = np.roll(polys,-1,axis=1)-polys
    area = det(edges,np.roll(edges,-1,axis=1))
    bad = np.argwhere(area < 20)
    if not len(bad):
        break
    for f,k in bad:
        ids = face_ids[f,[(k+i)%4 for i in (0,1,2)]]
        a,b,c = coords[ids]
        value = det(b-a,c-a)
        if value>=20:
            continue
        delta = np.array([b-c,c-a,a-b])
        gradients = np.column_stack((delta[:,1],-delta[:,0]))
        gradients[ids<3*n] = 0
        denom = (gradients**2).sum()
        if denom:
            coords[ids] += (20.01-value)*gradients/denom
polys = coords[np.array(faces)]
edges = np.roll(polys,-1,axis=1)-polys
cross = np.cross(edges,np.roll(edges,-1,axis=1))
print("ring",n,"grid",u,v,"convex minimum",cross.min(),"bad faces",np.where(cross.min(axis=1)<=0)[0].tolist())
assert (cross>0).all()
from collections import Counter
import maya.standalone
maya.standalone.initialize(name="python")
from maya import cmds
from maya.api import OpenMaya as om
print("Maya",cmds.about(version=True))
assert cmds.about(version=True)=="2024"
cmds.currentUnit(linear="cm")
scale=20/np.ptp(outer[:,0])
center=(outer.max(axis=0)+outer.min(axis=0))/2
world=(coords-center)*[scale,-scale]
mesh=om.MFnMesh()
face_order=np.array(faces)[:,::-1]
mesh.create([om.MPoint(x,y,0) for x,y in world], [4]*len(faces), face_order.ravel().tolist())
obj=cmds.rename(cmds.listRelatives(mesh.name(),parent=True)[0],"bear_body")
cmds.sets(obj,edit=True,forceElement="initialShadingGroup")
cmds.setAttr(obj+".displayColors",0) if cmds.objExists(obj+".displayColors") else None
mesh.setUVs((coords[:,0]/1037.3333).tolist(),(1-coords[:,1]/734.66669).tolist())
mesh.assignUVs([4]*len(faces),face_order.ravel().tolist())
border_ids = []
inner_ids = []
for e in range(mesh.numEdges):
    a,b=mesh.getEdgeVertices(e)
    if max(a,b)<n:
        border_ids.append(e)
    if min(a,b)>=n and max(a,b)<2*n:
        inner_ids.append(e)
assert len(inner_ids)==len(border_ids)==n
found=cmds.polySelect(obj,edgeLoop=inner_ids[0],noSelection=True)
assert set(found)==set(inner_ids),(len(found),n)
cmds.sets([f"{obj}.e[{i}]" for i in inner_ids],name="bear_inner_loop")
corner_v=[int(np.argmin(abs((np.array(stations)-s+perimeter/2)%perimeter-perimeter/2))) for s in corners]
cmds.sets([f"{obj}.vtx[{i}]" for i in corner_v],name="bear_corner_vertices")
support=[(c+d)%n for c in corner_v for d in [-1,1]]
cmds.sets([f"{obj}.vtx[{i}]" for i in support],name="bear_support_vertices")
cmds.setAttr("persp.translate",0,0,40)
cmds.setAttr("persp.rotate",0,0,0)
cmds.setAttr("perspShape.centerOfInterest",40)
cmds.select(clear=True)
dest=folder/"bear_topology_2024.ma"
cmds.file(rename=str(dest))
cmds.file(save=True,type="mayaAscii",force=True)
cmds.file(str(dest),open=True,force=True)
assert not cmds.polyInfo(obj, nonManifoldVertices=True, nonManifoldEdges=True,laminaFaces=True)
assert cmds.polyEvaluate(obj,face=True)==len(faces)
assert set(cmds.polySelect(obj,edgeLoop=inner_ids[0],noSelection=True))==set(inner_ids)
cmds.polySmooth(obj,divisions=2,constructionHistory=False,keepBorder=False)
sel=om.MSelectionList()
sel.add(obj)
dag=sel.getDagPath(0)
dag.extendToShape()
edge_iter=om.MItMeshEdge(dag)
smooth_pts=om.MFnMesh(dag).getPoints()
segments=[]
while not edge_iter.isDone():
    if edge_iter.onBoundary():
        segments.append([[smooth_pts[edge_iter.vertexId(i)].x,smooth_pts[edge_iter.vertexId(i)].y] for i in [0,1]])
    edge_iter.next()
segs=np.array(segments)
def boundary_distance(point):
    v=segs[:,1]-segs[:,0]
    t=np.clip(np.sum((point-segs[:,0])*v,axis=1)/np.sum(v*v,axis=1),0,1)
    return np.linalg.norm(segs[:,0]+v*t[:,None]-point,axis=1).min()
drift=[boundary_distance(world[i]) for i in corner_v]
lengths = np.linalg.norm(np.roll(outer,-1,axis=0)-outer,axis=1)
mask = np.ones(n,dtype=bool)
for c in corner_v:
    mask[[(c-1)%n,c]]=False
print("vertices/faces",len(coords),len(faces),"loop",len(inner_ids),"width cm",scale*5,"corner distances cm",np.round(drift,4),"regular edge lengths cm",np.round(np.percentile(lengths[mask]*scale,[0,10,50,90,100]),4))

from PySide2.QtCore import QPointF,Qt
from PySide2.QtGui import QColor,QImage,QPainter,QPen,QPolygonF
image=QImage(1050,780,QImage.Format_ARGB32)
image.fill(QColor("#242a31"))
paint=QPainter(image)
paint.setRenderHint(QPainter.Antialiasing)
def point(xy):
    return QPointF(float(xy[0]+6),float(xy[1]+15))
paint.setPen(QPen(QColor("#83949c"),0.8))
paint.setBrush(QColor("#39454e"))
for face in faces:
    paint.drawPolygon(QPolygonF([point(coords[i]) for i in face]))
paint.setBrush(Qt.NoBrush)
for loop,color in [(outer,"#d1d7d3"),(inner,"#64dfc4")]:
    paint.setPen(QPen(QColor(color),2.3))
    paint.drawPolygon(QPolygonF([point(p) for p in loop]))
paint.setPen(Qt.NoPen)
paint.setBrush(QColor("#ffbd65"))
for c in corner_v:
    paint.drawEllipse(point(outer[c]),4,4)
paint.end()
assert image.save(str(folder/"bear_topology_preview.png"))
maya.standalone.uninitialize()
