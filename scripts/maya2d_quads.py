"""Build planar quad patches from closed SVG silhouettes in Maya 2024."""
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np
from PySide2.QtCore import QByteArray
from PySide2.QtGui import QImage, QPainter
from PySide2.QtSvg import QSvgRenderer
from maya import cmds
from maya.api import OpenMaya as om


def outlines(source):
    root = ET.parse(source).getroot()
    for parent in root.iter():
        for child in list(parent):
            if child.tag.split("}")[-1] == "image":
                parent.remove(child)
    renderer = QSvgRenderer(QByteArray(ET.tostring(root)))
    if not renderer.isValid():
        raise ValueError("Cannot read this SVG.")
    box = renderer.viewBoxF()
    scale = 1400 / max(box.width(), box.height())
    width, height = [max(1, round(v * scale)) for v in (box.width(), box.height())]
    img = QImage(width, height, QImage.Format_RGBA8888)
    img.fill(0)
    painter = QPainter(img)
    renderer.render(painter)
    painter.end()
    ptr = img.constBits()
    if hasattr(ptr, "setsize"):
        ptr.setsize(img.byteCount())
    alpha = np.frombuffer(ptr, np.uint8).reshape(height, img.bytesPerLine())[:, 3:4*width:4]
    contours, tree = cv2.findContours(np.uint8(alpha >= 128), cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE)
    if tree is None:
        raise ValueError("No filled vector silhouette found.")
    if any(row[3] >= 0 for row in tree[0]):
        raise ValueError("This grid layout requires filled parts without holes.")
    return [c[:, 0, :].astype(float) for c in contours if cv2.contourArea(c) > 0], width, height


def cross(a,b):
    return a[...,0]*b[...,1]-a[...,1]*b[...,0]


def patch(contour, band_scale=1.0):
    c = cv2.approxPolyDP(contour.astype(np.float32), 0.85, True)[:,0].astype(float)
    if len(c)<3:
        raise ValueError("Part too small to mesh.")
    if cv2.contourArea(c.astype(np.float32),oriented=True)<0:
        c=c[::-1]
    c=np.vstack((c,c[0]))
    arc=np.r_[0,np.cumsum(np.linalg.norm(np.diff(c,axis=0),axis=1))]
    length=arc[-1]
    spacing=length/76
    def sample(s):
        return np.stack([np.interp(np.asarray(s)%length,arc,col) for col in c.T],axis=-1)
    stations=np.arange(640)*length/640
    p=sample(stations)
    left=p-sample(stations-spacing*.6)
    right=sample(stations+spacing*.6)-p
    angle=np.abs(np.arctan2(cross(left,right),(left*right).sum(axis=1)))
    corners=[]
    def distance(a,b):
        return abs((a-b+length/2)%length-length/2)
    for i in np.argsort(-angle):
        if angle[i]<0.65:
            break
        s=stations[i]
        if all(distance(k,s)>spacing*1.2 for k in corners):
            near=arc[:-1][distance(arc[:-1],s)<spacing*.45]
            if len(near):
                a=sample(near)-sample(near-spacing*.33)
                b=sample(near+spacing*.33)-sample(near)
                s=near[np.argmax(abs(np.arctan2(cross(a,b),(a*b).sum(axis=1))))]
            corners.append(s)
    # Four distinct grid corners near the diagonal extremes.
    cuts=[]
    for direction in [(1,1),(-1,1),(-1,-1),(1,-1)]:
        for i in np.argsort(-(p@direction)):
            if all(distance(stations[i],s)>length*.09 for s in cuts):
                cuts.append(stations[i])
                break
    cuts.sort()
    anchors=[(k+d)%length for k in corners for d in [-spacing*.18,0,spacing*.18]]
    cuts=[min(anchors,key=lambda a:distance(a,s)) if anchors and min(distance(a,s) for a in anchors)<spacing*.3 else s for s in cuts]
    cuts.sort()
    stops=[]
    divisions=[]
    for s,e in zip(cuts,cuts[1:]+[cuts[0]+length]):
        inside=sorted(x for k in anchors for x in (k,k+length) if s+1.e-6<x<e-1.e-6)
        row=np.array([s,*inside,e])
        stops.append(row)
        divisions.append(np.maximum(1,np.rint(np.diff(row)/spacing).astype(int)))
    for i,j in ((0,2),(1,3)):
        target=max(sum(divisions[i]),sum(divisions[j]))
        for side in (i,j):
            d=divisions[side]
            while sum(d)<target:
                d[np.argmax(np.diff(stops[side])/d)]+=1
    s=np.concatenate([np.linspace(a,b,n,endpoint=False) for row,ds in zip(stops,divisions) for a,b,n in zip(row,row[1:],ds)])
    outer=sample(s)
    n=len(outer)
    edges=np.roll(outer,-1,axis=0)-outer
    normals=edges[:,[1,0]]*[-1,1]/np.linalg.norm(edges,axis=1)[:,None]
    before=np.roll(normals,1,axis=0)
    bisector=(before+normals)/np.maximum(.01,1+(before*normals).sum(axis=1))[:,None]
    w,h=[sum(v) for v in divisions[:2]]
    rim=[(i,0) for i in range(w)]+[(w,j) for j in range(h)]+[(i,h) for i in range(w,0,-1)]+[(0,j) for j in range(h,0,-1)]
    for factor in (1,.6,.3,.12,.05):
        rings=[outer+bisector*spacing*d*factor*band_scale for d in (0,.14,.52,.85)]
        grid=np.zeros((w+1,h+1,2))
        ids=np.empty((w+1,h+1),dtype=int)
        for k,ij in enumerate(rim):
            grid[ij]=rings[-1][k]
            ids[ij]=3*n+k
        grid[1:-1,1:-1]=outer.mean(axis=0)
        for _ in range(2000):
            new=(grid[:-2,1:-1]+grid[2:,1:-1]+grid[1:-1,:-2]+grid[1:-1,2:])*.25
            change=np.max(abs(grid[1:-1,1:-1]-new))
            grid[1:-1,1:-1]=new
            if change<.001: break
        pts=np.vstack([*rings,grid[1:-1,1:-1].reshape(-1,2)])
        ids[1:-1,1:-1]=np.arange(4*n,len(pts)).reshape(w-1,h-1)
        faces=[[j*n+i,j*n+(i+1)%n,(j+1)*n+(i+1)%n,(j+1)*n+i] for j in range(3) for i in range(n)]
        faces.extend([ids[i,j],ids[i+1,j],ids[i+1,j+1],ids[i,j+1]] for i in range(w) for j in range(h))
        f=np.asarray(faces)
        for iteration in range(350):
            sides=np.roll(pts[f],-1,axis=1)-pts[f]
            areas=cross(sides,np.roll(sides,-1,axis=1))
            if iteration==0 and areas[:2*n].min()<=0:
                break
            if areas.min()>1.e-6:
                return pts,f[:,::-1],n
            for face,k in np.argwhere(areas<=1.e-6):
                tri=f[face,[(k+j)%4 for j in range(3)]]
                a,b,c=pts[tri]
                delta=np.array([b-c,c-a,a-b])
                grad=delta[:,[1,0]]*[1,-1]
                grad[tri<3*n]=0
                denom=(grad**2).sum()
                if denom:
                    pts[tri]+=max(0,spacing**2*.035-cross(b-a,c-a))*grad/denom
    raise ValueError("Cannot fit a non-folding quad grid. Split this silhouette at its narrow junction.")


def arch_patch(contour, band_scale=1.0):
    """Lay a shallow quad grid between a flat base and a single curved crown."""
    c=cv2.approxPolyDP(contour.astype(np.float32),1.0,True)[:,0].astype(float)
    if len(c)<6:
        return None
    size=np.ptp(c,axis=0)
    if min(size)<=0 or not .35<size[0]/size[1]<3:
        return None
    q=(c-c.min(axis=0))/size
    floor=c[q[:,1]>.985]
    if len(floor)<2 or np.ptp(floor[:,0])<.86*size[0]:
        return None
    if cv2.contourArea(c.astype(np.float32))/cv2.contourArea(cv2.convexHull(c.astype(np.float32)))<.985:
        return None
    left=np.where(q[:,1]>.985)[0][np.argmin(floor[:,0])]
    right=np.where(q[:,1]>.985)[0][np.argmax(floor[:,0])]
    sides=[c[(left+step*np.arange((step*(right-left))%len(c)+1))%len(c)] for step in (1,-1)]
    roof=min(sides,key=lambda a:a[:,1].min())
    top=roof[:,1].argmin()
    if not 0<top<len(roof)-1:
        return None
    apex=(roof[roof[:,1]<c[:,1].min()+size[1]*.025,0]-c[:,0].min())/size[0]
    if not len(apex) or apex.min()<.17 or apex.max()>.83 or np.ptp(apex)>.49:
        return None
    def cut(chain,y):
        for i,(a,b) in enumerate(zip(chain,chain[1:])):
            if a[1]>=y>b[1]:
                return i,a+(b-a)*((y-a[1])/(b[1]-a[1]))
    y=c[:,1].min()+size[1]*.29
    l=cut(roof[:top+1],y)
    r=cut(roof[top:][::-1],y)
    if l is None or r is None or not .52<(r[1][0]-l[1][0])/size[0]<.98:
        return None
    def spaced(chain,count):
        d=np.r_[0,np.cumsum(np.linalg.norm(np.diff(chain,axis=0),axis=1))]
        return np.column_stack([np.interp(np.linspace(0,d[-1],count+1),d,v) for v in chain.T])
    w,h=8,4
    right_index=len(roof)-1-r[0]
    crown=spaced(np.vstack([l[1],roof[l[0]+1:right_index],r[1]]),w)
    flat=roof[roof[:,1]<=roof[:,1].min()+.002*size[1]]
    if len(flat)>=2 and np.ptp(flat[:,0])>.04*size[0]:
        w=9
        crown=spaced(np.vstack([l[1],roof[l[0]+1:right_index],r[1]]),w)
        crown[4:6]=flat[[flat[:,0].argmin(),flat[:,0].argmax()]]
    if np.any(np.diff(crown[:,0])<=0):
        return None
    west=spaced(np.vstack([roof[:l[0]+1],l[1]]),h)[::-1]
    east=spaced(np.vstack([roof[right_index:][::-1],r[1]]),h)[::-1]
    bottom=np.linspace(roof[0],roof[-1],w+1)
    outer=np.vstack([crown[:-1],east[:-1],bottom[:0:-1],west[:0:-1]])
    # Reject the low-density fit if it would erase substantial detail.
    approx=outer.astype(np.float32)
    if max(abs(cv2.pointPolygonTest(approx,tuple(p),True)) for p in c)>.019*min(size):
        return None
    e=np.roll(outer,-1,axis=0)-outer
    normal=e[:,[1,0]]*[-1,1]/np.linalg.norm(e,axis=1)[:,None]
    prev=np.roll(normal,1,axis=0)
    miter=(normal+prev)/(1+(normal*prev).sum(axis=1))[:,None]
    rings=[outer+miter*min(size)*width*band_scale for width in (0,.013,.038,.065)]
    n=len(outer)
    rim=[(i,0) for i in range(w)]+[(w,j) for j in range(h)]+[(i,h) for i in range(w,0,-1)]+[(0,j) for j in range(h,0,-1)]
    ids={ij:3*n+k for k,ij in enumerate(rim)}
    pts=list(np.vstack(rings))
    faces=[[r*n+i,r*n+(i+1)%n,(r+1)*n+(i+1)%n,(r+1)*n+i] for r in range(3) for i in range(n)]
    for i in range(1,w):
        for j in range(1,h):
            u,v=i/w,j/h
            a,b=pts[ids[0,j]],pts[ids[w,j]]
            p=(1-u)*a+u*b
            # Fade the arch into horizontal rows toward the flat base.
            p+=(1-v)**2*(pts[ids[i,0]]-((1-u)*pts[ids[0,0]]+u*pts[ids[w,0]]))
            p+=v*(pts[ids[i,h]]-((1-u)*pts[ids[0,h]]+u*pts[ids[w,h]]))
            ids[i,j]=len(pts)
            pts.append(p)
    faces.extend([ids[i,j],ids[i+1,j],ids[i+1,j+1],ids[i,j+1]] for i in range(w) for j in range(h))
    pts,faces=np.asarray(pts),np.asarray(faces)
    e=np.roll(pts[faces],-1,axis=1)-pts[faces]
    if cross(e,np.roll(e,-1,axis=1)).min()<=0:
        return None
    return pts,faces[:,::-1],n


def build(source, auto_layout=True, band_scale=1.0, canvas_cm=20.0):
    from maya2d_wall import wall_layout
    wall=wall_layout(source,band_scale) if auto_layout else None
    if wall is None:
        contours,width,height=outlines(source)
        if not contours:
            raise ValueError("No usable outline.")
        patches=[(arch_patch(c,band_scale) if auto_layout else None) or patch(c,band_scale) for c in contours]
    else:
        patches,width,height=wall
    group=cmds.createNode("transform",name="svgQuads#")
    try:
        for pts,faces,n in patches:
            transform=cmds.createNode("transform",name="quadPart#",parent=group)
            sel=om.MSelectionList()
            sel.add(transform)
            mesh=om.MFnMesh()
            mesh.create([om.MPoint((x-width/2)*canvas_cm/width,(height/2-y)*canvas_cm/width,0) for x,y in pts],
                        [4]*len(faces),faces.ravel().tolist(),parent=sel.getDependNode(0))
            mesh.setUVs((pts[:,0]/width).tolist(),(1-pts[:,1]/height).tolist())
            mesh.assignUVs([4]*len(faces),faces.ravel().tolist())
            cmds.sets(transform,edit=True,forceElement="initialShadingGroup")
            for row in ((1,) if wall else (1,2)):
                edge=next(e for e in range(mesh.numEdges) if set(mesh.getEdgeVertices(e))=={row*n,row*n+1})
                loop=cmds.polySelect(transform,edgeLoop=edge,noSelection=True)
                if len(set(loop))!=n: raise ValueError("Contour loop verification failed.")
        cmds.select(group)
        return group
    except Exception:
        cmds.delete(group)
        raise


def choose():
    files=cmds.fileDialog2(fileMode=1,caption="SVG to contour quads",fileFilter="SVG (*.svg)")
    if files:
        try:
            build(files[0])
        except (ValueError,ET.ParseError,OSError) as exc:
            cmds.warning(str(exc))
