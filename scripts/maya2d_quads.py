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


def patch(contour, band_scale=1.0, segments=76):
    c = cv2.approxPolyDP(contour.astype(np.float32), 0.85, True)[:,0].astype(float)
    if len(c)<3:
        raise ValueError("Part too small to mesh.")
    if cv2.contourArea(c.astype(np.float32),oriented=True)<0:
        c=c[::-1]
    c=np.vstack((c,c[0]))
    arc=np.r_[0,np.cumsum(np.linalg.norm(np.diff(c,axis=0),axis=1))]
    length=arc[-1]
    spacing=length/segments
    corner_spacing=length/76
    def sample(s):
        return np.stack([np.interp(np.asarray(s)%length,arc,col) for col in c.T],axis=-1)
    stations=np.arange(640)*length/640
    p=sample(stations)
    left=p-sample(stations-corner_spacing*.6)
    right=sample(stations+corner_spacing*.6)-p
    angle=np.abs(np.arctan2(cross(left,right),(left*right).sum(axis=1)))
    corners=[]
    def distance(a,b):
        return abs((a-b+length/2)%length-length/2)
    for i in np.argsort(-angle):
        if angle[i]<0.65:
            break
        s=stations[i]
        if all(distance(k,s)>corner_spacing*1.2 for k in corners):
            near=arc[:-1][distance(arc[:-1],s)<corner_spacing*.45]
            if len(near):
                a=sample(near)-sample(near-corner_spacing*.33)
                b=sample(near+corner_spacing*.33)-sample(near)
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
    anchors=[(k+d)%length for k in corners for d in [-corner_spacing*.18,0,corner_spacing*.18]]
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
        rings=[outer+bisector*corner_spacing*d*factor*band_scale for d in (0,.14,.52,.85)]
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


def contour_patch(contour, band_scale, low_density):
    if low_density:
        tolerance = .01 * np.ptp(contour, axis=0).max()
        for segments in (36, 48):
            try:
                points, faces, count = patch(contour, band_scale, segments)
            except ValueError:
                continue
            boundary = points[:count].astype(np.float32)
            if all(abs(cv2.pointPolygonTest(boundary, tuple(p), True)) <= tolerance for p in contour):
                return points, faces, count
    return patch(contour, band_scale)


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


def coarse_grid(points, faces, n, target):
    """Keep the three perimeter strips and bridge to a sparser rectangular core."""
    core=faces[3*n:]
    for h in range(3,n//2):
        w=n//2-h
        if w>=3 and w*h==len(core) and core[h,-1]==3*n+1:
            break
    else:
        return None
    choices=[]
    for u in range(max(2,w%2+2),w+1,2):
        for v in range(max(2,h%2+2),h+1,2):
            if 5*u<w or 5*v<h:
                continue
            count=3*n+n//2+u+v+u*v
            if count<len(faces):
                choices.append((abs(count-target)+abs(u/w-v/h)*n,u,v))
    if not choices:
        return None
    _,u,v=min(choices)
    lattice=np.empty((w+1,h+1),int)
    tiles=core[:,::-1].reshape(w,h,4)
    lattice[:-1,:-1]=tiles[:,:,0]
    lattice[1:,:-1]=tiles[:,:,1]
    lattice[1:,1:]=tiles[:,:,2]
    lattice[:-1,1:]=tiles[:,:,3]
    coords=list(points[:4*n])
    ids=np.empty((u+1,v+1),int)
    for i,x in enumerate(np.linspace(1,w-1,u+1)):
        for j,y in enumerate(np.linspace(1,h-1,v+1)):
            ix,iy=int(x),int(y)
            a,b=x-ix,y-iy
            local=points[lattice[ix:ix+2,iy:iy+2]]
            ids[i,j]=len(coords)
            coords.append((1-a)*((1-b)*local[0,0]+b*local[0,1])+a*((1-b)*local[1,0]+b*local[1,1]))
    rim=np.r_[ids[:-1,0],ids[-1,:-1],ids[:0:-1,-1],ids[0,:0:-1]]
    coarse_faces=[]
    start=k=0
    for width,divs in ((w,u),(h,v),(w,u),(h,v)):
        extra=(width-divs)//2
        for i in range(divs):
            step=1+2*(round((i+1)*extra/divs)-round(i*extra/divs))
            row=[3*n+(start+j)%n for j in range(step+1)]
            a,b=rim[k],rim[(k+1)%len(rim)]
            if step==1:
                coarse_faces.append([row[0],row[1],b,a])
            elif step==3:
                coarse_faces.extend([[row[0],row[1],row[2],a],[row[2],row[3],b,a]])
            else:
                coarse_faces.extend([[row[0],row[1],row[2],a],[row[2],row[3],b,a],[row[3],row[4],row[5],b]])
            start+=step
            k+=1
    coarse_faces.extend([ids[i,j],ids[i+1,j],ids[i+1,j+1],ids[i,j+1]] for i in range(u) for j in range(v))
    result=np.vstack((faces[:3*n],np.array(coarse_faces)[:,::-1]))
    coords=np.asarray(coords)
    links=np.unique(np.sort(np.stack((result,np.roll(result,1,axis=1)),axis=-1).reshape(-1,2),axis=1),axis=0)
    src,dst=np.concatenate((links,links[:,::-1])).T
    degree=np.bincount(src)
    rest=coords.copy()
    active=slice(3*n,None)
    for _ in range(55):
        sums=np.zeros_like(coords)
        np.add.at(sums,src,coords[dst])
        coords[active]+=.35*(sums[active]/degree[active,None]-coords[active])+.035*(rest[active]-coords[active])
    for _ in range(90):
        e=np.roll(coords[result],-1,axis=1)-coords[result]
        nxt=np.roll(e,-1,axis=1)
        gap=.12*np.linalg.norm(e,axis=2)*np.linalg.norm(nxt,axis=2)+cross(e,nxt)
        if gap[2*n:].max()<1.e-6:
            return coords,result
        for f,j in np.argwhere(gap[2*n:]>1.e-6):
            tri=result[f+2*n,[(j+t)%4 for t in range(3)]]
            a,b,c=coords[tri]
            delta=np.array([b-c,c-a,a-b])
            grad=delta[:,[1,0]]*[-1,1]
            grad[tri<3*n]=0
            denom=(grad**2).sum()
            if denom:
                coords[tri]+=max(0,.125*np.linalg.norm(b-a)*np.linalg.norm(c-b)+cross(b-a,c-b))*grad/denom
    return None


def reduce_interior(points, faces, locked, percent, regular_grid=False):
    """Collapse short interior quad diagonals in disjoint neighborhoods."""
    if percent<=0:
        return points,faces
    points=points.copy()
    faces=faces.copy()
    target=max(1,round(len(faces)*(1-percent/100)))
    if regular_grid and percent>=20:
        coarse=coarse_grid(points,faces,locked//3,target)
        if coarse is not None:
            return coarse
    while len(faces)>target:
        incident=[set() for _ in points]
        neighbors=[set() for _ in points]
        for index,face in enumerate(faces):
            for j,v in enumerate(face):
                incident[v].add(index)
                neighbors[v].update((face[j-1],face[(j+1)%4]))
        # Removing the smallest cells first distributes the retained detail.
        options=[]
        for i,face in enumerate(faces):
            for k in (0,1):
                a,b=face[k],face[k+2]
                if min(a,b)<locked or len(neighbors[a])+len(neighbors[b])>8:
                    continue
                if neighbors[a]&neighbors[b]!={face[k-1],face[(k+1)%4]}:
                    continue
                if min(len(neighbors[face[k-1]]),len(neighbors[face[(k+1)%4]]))<4:
                    continue
                delta=points[a]-points[b]
                options.append((delta@delta,i,a,b))
        removed=set()
        touched=set()
        for _,i,a,b in sorted(options):
            region=incident[a]|incident[b]
            vertices=set(faces[list(region)].ravel())
            if vertices & touched:
                continue
            indices=list(region-{i})
            local=faces[indices]
            midpoint=(points[a]+points[b])*.5
            polygons=points[local]
            polygons[(local==a)|(local==b)]=midpoint
            sides=np.roll(polygons,-1,axis=1)-polygons
            next_sides=np.roll(sides,-1,axis=1)
            # SVG-space faces wind clockwise. Reject folds and near-flat corners.
            if np.any(-cross(sides,next_sides)<=.13*np.linalg.norm(sides,axis=2)*np.linalg.norm(next_sides,axis=2)):
                continue
            points[a]=midpoint
            faces[indices]=np.where(local==b,a,local)
            removed.add(i)
            touched.update(vertices)
            if len(faces)-len(removed)<=target:
                break
        if not removed:
            break
        faces=np.delete(faces,sorted(removed),axis=0)
    kept,indices=np.unique(faces.ravel(),return_inverse=True)
    return points[kept],indices.reshape(-1,4)


def fit_quad_budget(points, faces, locked, target, regular_grid):
    """Try a coarse core and direct collapses without moving protected vertices."""
    if len(faces) <= target:
        return points, faces

    def trim(pts, quads):
        if len(quads) <= target:
            return pts, quads
        percent = 100 * (1 - target / len(quads))
        return reduce_interior(pts, quads, locked, percent)

    candidates = []
    if regular_grid:
        coarse = coarse_grid(points, faces, locked // 3, target)
        if coarse is not None:
            candidates.append(trim(*coarse))
            if len(candidates[0][1]) == target:
                return candidates[0]
    candidates.append(trim(points, faces))
    return min(candidates, key=lambda mesh: abs(len(mesh[1]) - target))


def even_quads(points, faces, locked, support_faces):
    """Fit each free quad toward a square of the mean interior area."""
    core=faces[support_faces:]
    if not len(core):
        return points
    # Use centered coordinates for stable signed areas on offset SVG islands.
    poly=points[core]-points[core[:,0],None]
    area=-.5*cross(poly,np.roll(poly,-1,axis=1)).sum(axis=1)
    size=np.sqrt(area.mean())
    square=size*np.array([[-.5,-.5],[-.5,.5],[.5,.5],[.5,-.5]])
    result=points.copy()
    degree=np.bincount(core.ravel(),minlength=len(result)).clip(1)
    for _ in range(180):
        poly=result[core]
        center=poly.mean(axis=1,keepdims=True)
        local=poly-center
        cosine=(local*square).sum(axis=(1,2))
        sine=cross(square,local).sum(axis=1)
        norm=np.maximum(np.hypot(cosine,sine),1.e-12)
        rotated=(cosine[:,None,None]*square+sine[:,None,None]*square[:,::-1]*[-1,1])/norm[:,None,None]
        correction=np.zeros_like(result)
        np.add.at(correction,core.ravel(),(center+rotated-poly).reshape(-1,2))
        shift=.8*correction/degree[:,None]
        shift[:locked]=0
        # Back off locally at tight notches; every accepted face stays convex.
        for attempt in range(16):
            candidate=result+shift
            edges=np.roll(candidate[core],-1,axis=1)-candidate[core]
            bad=np.any(cross(edges,np.roll(edges,-1,axis=1))>=-1.e-8,axis=1)
            if not np.any(bad):
                break
            indices=np.unique(core[bad])
            shift[indices]*=.5 if attempt<10 else 0.
        else:
            break
        result=candidate
        if np.max(np.abs(shift))<size*.0001:
            break
    return result


def build(source, auto_layout=True, band_scale=1.0, canvas_cm=20.0, reduction=0, uniform=False, low_density=False, target_quads=0):
    if not isinstance(target_quads, int) or target_quads < 0:
        raise ValueError("Target quads must be a non-negative integer.")
    from maya2d_wall import wall_layout
    wall=wall_layout(source,band_scale) if auto_layout else None
    if wall is None:
        contours,width,height=outlines(source)
        if not contours:
            raise ValueError("No usable outline.")
        patches=[(arch_patch(c,band_scale) if auto_layout else None) or contour_patch(c,band_scale,low_density) for c in contours]
    else:
        patches,width,height=wall
    group=cmds.createNode("transform",name="svgQuads#")
    try:
        cmds.addAttr(group,longName="unreducedFaceCount",attributeType="long")
        cmds.setAttr(group+".unreducedFaceCount",sum(len(f) for _,f,_ in patches),lock=True)
        for pts,faces,n in patches:
            protected=(2 if wall else 3)*n
            if target_quads:
                pts,faces=fit_quad_budget(pts,faces,protected,target_quads,not wall)
            else:
                pts,faces=reduce_interior(pts,faces,protected,reduction,regular_grid=not wall)
            if uniform:
                pts=even_quads(pts,faces,protected,protected-n)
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
