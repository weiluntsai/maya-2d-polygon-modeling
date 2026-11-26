import sys
from pathlib import Path
from collections import Counter
import re
import numpy as np
import maya.standalone
maya.standalone.initialize(name="python")
from maya import cmds
from maya.api import OpenMaya as om

folder = Path(sys.argv[1]).resolve()
original = folder / "bear_topology_2024.ma"
out = folder / "bear_topology_reduced_2024.ma"
cmds.file(str(original),open=True,force=True)
assert cmds.about(version=True)=="2024"
obj="bear_body"
def path_for(name):
    selection=om.MSelectionList()
    selection.add(name)
    path=selection.getDagPath(0)
    path.extendToShape()
    return path

def smooth_boundary():
    duplicate=cmds.duplicate(obj)[0]
    cmds.polySmooth(duplicate,divisions=2,constructionHistory=False,keepBorder=False)
    path=path_for(duplicate)
    points=om.MFnMesh(path).getPoints()
    it=om.MItMeshEdge(path)
    ids=set()
    while not it.isDone():
        if it.onBoundary():
            ids.update([it.vertexId(0),it.vertexId(1)])
        it.next()
    border=np.array(sorted((points[i].x,points[i].y,points[i].z) for i in ids))
    cmds.delete(duplicate)
    return border

baseline=smooth_boundary()
mesh=om.MFnMesh(path_for(obj))
old_pts=np.array([[p.x,p.y,p.z] for p in mesh.getPoints()])
old_uv=np.array(mesh.getUVs()).T
old_count=mesh.numPolygons
assert old_count==1664
corner_set="bear_corner_vertices"
support_set="bear_support_vertices"
loop_set="bear_inner_loop"
def vtx_members(name):
    return sorted(int(re.search(r"\[(\d+)\]",s).group(1)) for s in cmds.ls(cmds.sets(name,query=True),flatten=True))
corner_ids=vtx_members(corner_set)
support_ids=vtx_members(support_set)
n=150
def rectangular_boundary(w,h):
    return [(i,0) for i in range(w)]+[(w,j) for j in range(h)]+[(i,h) for i in range(w,0,-1)]+[(0,j) for j in range(h,0,-1)]
W,H=31,44
old_grid=np.empty((W+1,H+1,2))
for index,(i,j) in enumerate(rectangular_boundary(W,H)):
    old_grid[i,j]=old_pts[2*n+index,:2]
old_grid[1:-1,1:-1]=old_pts[3*n:,:2].reshape(W-1,H-1,2)

positions=list(old_pts[:3*n,:2])
faces=[]
for offset in (0,n):
    for i in range(n):
        j=(i+1)%n
        faces.append([offset+i,offset+j,offset+n+j,offset+n+i])
w,h=13,16
coarse=np.empty((w+1,h+1),dtype=int)
for i,x in enumerate(np.linspace(1.7,W-1.7,w+1)):
    for j,y in enumerate(np.linspace(1.7,H-1.7,h+1)):
        ix,iy=int(x),int(y)
        fx,fy=x-ix,y-iy
        pt=(1-fx)*((1-fy)*old_grid[ix,iy]+fy*old_grid[ix,iy+1])+fx*((1-fy)*old_grid[ix+1,iy]+fy*old_grid[ix+1,iy+1])
        coarse[i,j]=len(positions)
        positions.append(pt)
ring=[coarse[i,j] for i,j in rectangular_boundary(w,h)]
big=small=0
for steps,count in [(W,w),(H,h),(W,w),(H,h)]:
    triplets=(steps-count)//2
    for k in range(count):
        advance=1+2*(round((k+1)*triplets/count)-round(k*triplets/count))
        a,b=ring[small],ring[(small+1)%len(ring)]
        row=[2*n+(big+i)%n for i in range(advance+1)]
        if advance==1:
            faces.append([row[0],row[1],b,a])
        elif k%2:
            faces.extend([[row[0],row[1],row[2],a],[row[2],row[3],b,a]])
        else:
            faces.extend([[row[0],row[1],b,a],[row[1],row[2],row[3],b]])
        big+=advance
        small+=1
assert big==n and small==len(ring)
for i in range(w):
    for j in range(h):
        faces.append([coarse[i,j],coarse[i+1,j],coarse[i+1,j+1],coarse[i,j+1]])
faces=np.array(faces)[:,::-1]
points=np.array(positions)
edge_pairs=np.sort(np.stack([faces, np.roll(faces,-1,axis=1)],axis=-1).reshape(-1,2),axis=1)
edges,counts=np.unique(edge_pairs,axis=0,return_counts=True)
assert max(counts)==2 and sum(counts==1)==n
src,dst=np.concatenate([edges,edges[:,::-1]]).T
degree=np.bincount(src)
assert np.all(degree[n:2*n]==4)
locked=2*n
def relax(weight):
    centers=np.zeros_like(points)
    np.add.at(centers,src,points[dst])
    points[locked:]+=weight*(centers/degree[:,None]-points)[locked:]
for step in range(400):
    relax(0.52)

def det(a,b):
    return a[...,0]*b[...,1]-a[...,1]*b[...,0]
def improve(iterations, min_sine, area, smoothing):
    for iteration in range(iterations):
        if smoothing:
            relax(smoothing)
        poly=points[faces[n:]]
        sides=np.roll(poly,-1,axis=1)-poly
        others=np.roll(sides,-1,axis=1)
        threshold=np.maximum(area,min_sine*np.linalg.norm(sides,axis=2)*np.linalg.norm(others,axis=2))
        deficits=threshold-det(sides,others)
        bad=np.argwhere(deficits>0.000001)
        if not len(bad) and not smoothing:
            return
        for f,k in bad:
            ids=faces[n+f,[(k+i)%4 for i in [0,1,2]]]
            a,b,c=points[ids]
            value=det(b-a,c-b)
            required=max(area,min_sine*np.linalg.norm(b-a)*np.linalg.norm(c-b))
            if value>=required:
                continue
            delta=np.array([b-c,c-a,a-b])
            grad=np.column_stack((delta[:,1],-delta[:,0]))
            grad[ids<locked]=0
            denominator=(grad**2).sum()
            if denominator:
                points[ids]+=(required-value+1.e-6)*grad/denominator
improve(180,0.22,0.013,0.015)
improve(750,0.23,0.013,0)
poly=points[faces]
sides=np.roll(poly,-1,axis=1)-poly
turns=det(sides,np.roll(sides,-1,axis=1))
print("convex",turns.min(),"faces",len(faces),"vertices",len(points),flush=True)
assert turns.min()>0
assert np.array_equal(points[:locked],old_pts[:locked,:2])
uv_transform=np.linalg.lstsq(np.column_stack((old_pts[:locked,:2],np.ones(locked))),old_uv[:locked],rcond=None)[0]
uv=np.column_stack((points,np.ones(len(points))))@uv_transform
uv[:locked]=old_uv[:locked]
cmds.delete([obj,corner_set,support_set,loop_set])
mesh=om.MFnMesh()
mesh.create([om.MPoint(x,y,0) for x,y in points],[4]*len(faces),faces.ravel().tolist())
obj=cmds.rename(cmds.listRelatives(mesh.name(),parent=True)[0],"bear_body")
cmds.sets(obj,edit=True,forceElement="initialShadingGroup")
mesh.setUVs(uv[:,0].tolist(),uv[:,1].tolist())
mesh.assignUVs([4]*len(faces),faces.ravel().tolist())
loop_edges=[i for i in range(mesh.numEdges) if all(n<=j<2*n for j in mesh.getEdgeVertices(i))]
cmds.sets([f"{obj}.e[{i}]" for i in loop_edges],name=loop_set)
for name,members in [(corner_set,corner_ids),(support_set,support_ids)]:
    cmds.sets([f"{obj}.vtx[{i}]" for i in members],name=name)
cmds.select(clear=True)
cmds.file(rename=str(out))
cmds.file(save=True,type="mayaAscii",force=True)
cmds.file(str(out),open=True,force=True)
mesh=om.MFnMesh(path_for(obj))
assert cmds.polyEvaluate(obj,face=True)==len(faces)
assert all(c==4 for c in mesh.getVertices()[0])
restored=np.array([[p.x,p.y,p.z] for p in mesh.getPoints()])
assert np.array_equal(old_pts[:locked],restored[:locked])
assert np.array_equal(np.array(mesh.getUVs()).T[:locked],old_uv[:locked])
assert len(loop_edges)==n and set(cmds.polySelect(obj,edgeLoop=loop_edges[0],noSelection=True))==set(loop_edges)
assert all(vtx_members(name)==members for name,members in [(corner_set,corner_ids),(support_set,support_ids)])
assert not cmds.polyInfo(obj, nonManifoldVertices=True, nonManifoldEdges=True,laminaFaces=True)
after=smooth_boundary()
assert after.shape==baseline.shape
smooth_error=max(np.min(np.linalg.norm(after-p,axis=1)) for p in baseline)
print("smooth boundary samples",len(after),"max deviation cm",smooth_error,"ratio",1-mesh.numPolygons/old_count,flush=True)
assert smooth_error<1e-5

from PySide2.QtCore import Qt,QPointF
from PySide2.QtGui import QColor,QImage,QPainter,QPen,QPolygonF
image=QImage(1050,780,QImage.Format_ARGB32)
image.fill(QColor("#242a31"))
paint=QPainter(image)
paint.setRenderHint(QPainter.Antialiasing)
def canvas(p):
    return QPointF(525+47*p[0],390-47*p[1])
paint.setPen(QPen(QColor("#a1b2b9"),1))
paint.setBrush(QColor("#39454e"))
for face in faces:
    paint.drawPolygon(QPolygonF([canvas(points[i]) for i in face]))
paint.setBrush(Qt.NoBrush)
for start,color in [(0,"#d1d7d3"),(n,"#64dfc4")]:
    paint.setPen(QPen(QColor(color),2.3))
    paint.drawPolygon(QPolygonF([canvas(p) for p in points[start:start+n]]))
paint.setPen(Qt.NoPen)
paint.setBrush(QColor("#ffbd65"))
for i in corner_ids:
    paint.drawEllipse(canvas(points[i]),4,4)
paint.end()
assert image.save(str(folder/"bear_topology_reduced_preview.png"))
maya.standalone.uninitialize()
