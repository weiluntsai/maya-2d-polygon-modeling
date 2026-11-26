"""Recognize flat-topped wall profiles and build one patch per merlon."""
import re
from xml.etree import ElementTree as ET
import numpy as np


def wall_layout(source, band_scale=1.0):
    root = ET.parse(source).getroot()
    paths = root.findall(".//{*}path")
    if len(paths) != 1 or any("transform" in e.attrib for e in root.iter()):
        return None
    data = paths[0].get("d", "")
    if not re.fullmatch(r"\s*M[\d\s,.+eE-]+(?:L[\d\s,.+eE-]+)+[Zz]\s*", data):
        return None
    xy = np.array([float(x) for x in re.findall(r"[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?",data)]).reshape(-1,2)
    if len(xy)<8:
        return None
    box=list(map(float, root.get("viewBox","0 0 0 0").split()))
    if len(box)!=4 or min(box[2:])<=0:
        return None
    xy-=box[:2]
    scale=np.ptp(xy,axis=0)
    if min(scale)<=0:
        return None
    if np.sum(xy[:,0]*np.roll(xy[:,1],-1)-xy[:,1]*np.roll(xy[:,0],-1))<0:
        xy=xy[::-1]
    # Sample long edges too, so corner and shoulder detection also works
    # on minimal polygons with perfectly rectangular notches.
    xy=np.vstack([np.linspace(a,b,max(1,int(np.ceil(np.linalg.norm(b-a)/(.01*scale[1])))),endpoint=False)
                  for a,b in zip(xy,np.roll(xy,-1,axis=0)) if np.any(a!=b)])
    q=(xy-xy.min(axis=0))/scale
    floor=np.argmin(q[:,0]+2*(1-q[:,1]))
    xy=np.roll(xy,-floor,axis=0)
    q=np.roll(q,-floor,axis=0)
    delta=np.roll(xy,-1,axis=0)-xy
    flat=abs(delta[:,1])<=.18*abs(delta[:,0])
    def runs(mask):
        cuts=np.flatnonzero(np.diff(np.r_[False,mask,False]))
        return list(zip(cuts[::2],cuts[1::2]))
    tops=[(a,b) for a,b in runs(flat & (delta[:,0]>0) & (q[:,1]<.14))
          if (xy[b,0]-xy[a,0])>.10*scale[1]]
    floor_runs=runs(flat & (delta[:,0]<0) & (q[:,1]>.93))
    if len(tops)<2 or not floor_runs:
        return None
    br,bl=max(floor_runs,key=lambda ab:q[ab[0],0]-q[ab[1]%len(q),0])
    if q[br,0]-q[bl%len(q),0]<.70 or q[tops[0][0],0]>.18 or q[tops[-1][1],0]<.82:
        return None
    marks=[]
    depths=[]
    for i,(a,b) in enumerate(tops):
        marks.extend([a,b])
        if i+1<len(tops):
            gap=q[b:tops[i+1][0]+1]
            if len(gap)<4 or gap[-1,0]<=gap[0,0]:
                return None
            low=int(np.argmax(gap[:,1]))
            depth=gap[low,1]
            if not .13<depth<.68 or low==0 or low==len(gap)-1:
                return None
            level=max(gap[0,1],gap[-1,1])+.76*(depth-max(gap[0,1],gap[-1,1]))
            flat_bottom=np.flatnonzero(depth-gap[:,1]<1.e-7)
            if gap[flat_bottom[-1],0]-gap[flat_bottom[0],0]>.8*(gap[-1,0]-gap[0,0]):
                marks.extend([b+flat_bottom[0],b+flat_bottom[-1]])
                level=depth
            else:
                marks.extend([b+int(np.argmin(abs(gap[:low+1,1]-level))),
                              b+low+int(np.argmin(abs(gap[low:,1]-level)))])
            depths.append(level)
    right=tops[-1][1]
    if right>=br: return None
    side_r=right+int(np.argmin(abs(q[right:br,1]-.943)))
    bl%=len(q)
    left_ids=(bl+np.arange((tops[0][0]-bl)%len(q)))%len(q)
    if not len(left_ids): return None
    side_l=left_ids[np.argmin(abs(q[left_ids,1]-.943))]
    marks.extend([side_r,br,bl,side_l])
    if len(set(marks))!=len(marks): return None
    widths=[2,4]*(len(tops)-1)+[2]
    xs=np.r_[0,np.cumsum(widths)]
    W=int(xs[-1])
    top,shoulder,base,bottom=0,4,6,7
    keys=[]
    for i in range(len(tops)):
        keys.extend([(xs[2*i],top),(xs[2*i+1],top)])
        if i+1<len(tops): keys.extend([(xs[2*i+1],shoulder),(xs[2*i+2],shoulder)])
    keys.extend([(W,base),(W,bottom),(0,bottom),(0,base)])
    outline=[]
    labels=[]
    from cv2 import approxPolyDP
    for k,(a,b) in enumerate(zip(keys,keys[1:]+keys[:1])):
        count=int(max(abs(np.subtract(a,b))))
        start,end=marks[k],marks[(k+1)%len(keys)]
        chain=xy[(start+np.arange((end-start)%len(xy)+1))%len(xy)]
        length=np.r_[0,np.cumsum(np.linalg.norm(np.diff(chain,axis=0),axis=1))]
        if count==1:
            stations=[0.]
        else:
            simple=approxPolyDP(chain.astype(np.float32),scale[0]*.003,False)[:,0]
            anchors=sorted(set(np.argmin(np.linalg.norm(chain-p,axis=1)) for p in simple)|{0,len(chain)-1})
            if len(anchors)>count+1:
                anchors=[0,len(chain)-1]
            breaks=length[anchors]
            parts=np.ones(len(breaks)-1,int)
            while parts.sum()<count:
                parts[np.argmax(np.diff(breaks)/parts)]+=1
            stations=np.concatenate([np.linspace(u,v,n,endpoint=False) for u,v,n in zip(breaks,breaks[1:],parts)])
        if a[0]==b[0] and count in (base,shoulder):
            lower=chain[:,1].max()
            upper=chain[:,1].min()
            shoulder_y=xy.min(axis=0)[1]+scale[1]*np.median(depths)
            first_body_y=xy.min(axis=0)[1]+scale[1]*.88
            end_y=lower if count==shoulder else shoulder_y
            middle=upper+(end_y-upper)*np.array([.25,.52,.78])
            levels=np.r_[upper,middle,lower] if count==shoulder else np.r_[upper,middle,shoulder_y,np.linspace(first_body_y,lower,base-shoulder)]
            ordered=np.argsort(chain[:,1],kind="stable")
            stations=np.interp(levels if a[1]==top else levels[::-1],chain[ordered,1],length[ordered])[:-1]
        if a==(W,bottom) and b==(0,bottom):
            column_x=[]
            for i in range(W,-1,-1):
                candidates=[p[0] for key,p in zip(labels,outline) if key[0]==i and key[1] in (top,shoulder)]
                column_x.append(np.mean(candidates))
            u=(column_x-np.min(column_x))/np.ptp(column_x)
            u=.82*u+.18*np.linspace(1,0,len(u))
            stations=length[-1]*(1-u[:-1])
        for j,s in enumerate(stations):
            labels.append(tuple(np.rint(np.array(a)+(np.array(b)-a)*j/count).astype(int)))
            outline.append([np.interp(s,length,axis) for axis in chain.T])
    outer=np.array(outline)
    n=len(outer)
    edges=np.roll(outer,-1,axis=0)-outer
    if min(np.linalg.norm(edges,axis=1))<1e-8:
        return None
    normals=edges[:,[1,0]]*[-1,1]/np.linalg.norm(edges,axis=1)[:,None]
    prev=np.roll(normals,1,axis=0)
    miter=(normals+prev)/np.maximum(.02,1+(normals*prev).sum(axis=1))[:,None]
    for shrink in (1,.7,.45,.25,.12):
        rings=[outer+miter*scale[0]*w*shrink*band_scale for w in (0,.010,.015)]
        pts=list(np.vstack(rings))
        ids={key:2*n+i for i,key in enumerate(labels)}
        faces=[[r*n+i,r*n+(i+1)%n,(r+1)*n+(i+1)%n,(r+1)*n+i] for r in range(2) for i in range(n)]
        # Cross-wall rows are horizontal below the notches. Each merlon has
        # its own bounded grid above them; sidewall support edges stay local.
        def at(i,j):
            key=(i,j)
            if key in ids:
                return ids[key]
            left,right=rings[-1][labels.index((0,j))],rings[-1][labels.index((W,j))]
            if j>=shoulder:
                p=left+(right-left)*i/W
                if j>shoulder:
                    p[0]=rings[-1][labels.index((i,bottom)),0]
                if j==shoulder:
                    block=next(t for t in range(0,len(widths),2) if xs[t]<=i<=xs[t+1])
                    lo,hi=xs[block:block+2]
                    a,b=(np.array(pts[at(x,j)]) for x in (lo,hi))
                    p=a+(b-a)*(i-lo)/(hi-lo)
            else:
                block=next(t for t in range(0,len(widths),2) if xs[t]<=i<=xs[t+1])
                lo,hi=xs[block:block+2]
                a,b=(np.array(pts[at(x,j)]) for x in (lo,hi))
                p=a+(b-a)*(i-lo)/(hi-lo)
            ids[key]=len(pts)
            pts.append(p)
            return ids[key]
        for block,(lo,hi) in enumerate(zip(xs,xs[1:])):
            for i in range(lo,hi):
                for j in range(shoulder if block%2 else top,bottom):
                    faces.append([at(i,j),at(i+1,j),at(i+1,j+1),at(i,j+1)])
        pts=np.asarray(pts)
        faces=np.asarray(faces)
        e=np.roll(pts[faces],-1,axis=1)-pts[faces]
        nxt=np.roll(e,-1,axis=1)
        if np.min(e[:,:,0]*nxt[:,:,1]-e[:,:,1]*nxt[:,:,0])>1.e-8:
            return [(pts,faces[:,::-1],n)],box[2],box[3]
    return None
