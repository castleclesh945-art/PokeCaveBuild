import os, json, time, tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import cv2, numpy as np, pyautogui

def estimate_scene_shift(previous,current,tile):
    """Require agreement of independent scene regions, not a single animated sprite."""
    h,w=current.shape
    if previous.shape!=current.shape or min(h,w)<80:raise ValueError("Área visual alterada")
    votes=[]
    for y0,y1,x0,x1 in ((0,h//2,0,w//2),(0,h//2,w//2,w),(h//2,h,0,w//2),(h//2,h,w//2,w)):
        a=previous[y0:y1,x0:x1];b=current[y0:y1,x0:x1]
        if min(a.shape)<max(32,3*tile) or min(np.std(a),np.std(b))<6:continue
        window=cv2.createHanningWindow((a.shape[1],a.shape[0]),cv2.CV_32F)
        shift,response=cv2.phaseCorrelate(np.float32(a),np.float32(b),window)
        if np.isfinite(response) and response>=.18 and np.all(np.isfinite(shift)):votes.append((shift,response))
    if len(votes)<2:return None
    best=[]
    for shift,_ in votes:
        group=[(s,r) for s,r in votes if np.linalg.norm(np.subtract(s,shift))<=max(2,tile*.20)]
        if len(group)>len(best):best=group
    if len(best)<2 or len(best)*2<=len(votes):return None
    return tuple(np.median([s for s,r in best],axis=0)),float(np.median([r for s,r in best]))

def estimate_feature_shift(previous,current,tile):
    """Fallback: track textured landmarks and require spatially distributed consensus."""
    if previous.shape!=current.shape:return None
    pts=cv2.goodFeaturesToTrack(previous,maxCorners=240,qualityLevel=.025,minDistance=8)
    if pts is None or len(pts)<16:return None
    nxt,ok,_=cv2.calcOpticalFlowPyrLK(previous,current,pts,None,winSize=(31,31),maxLevel=3)
    if nxt is None or ok is None:return None
    back,ok2,_=cv2.calcOpticalFlowPyrLK(current,previous,nxt,None,winSize=(31,31),maxLevel=3)
    if back is None or ok2 is None:return None
    a=pts.reshape(-1,2);b=nxt.reshape(-1,2)
    mask=(ok.ravel()==1)&(ok2.ravel()==1)&(np.linalg.norm(back.reshape(-1,2)-a,axis=1)<1.5)
    a=a[mask];d=(b-pts.reshape(-1,2))[mask]
    if len(d)<16:return None
    best=None
    for v in d:
        m=np.linalg.norm(d-v,axis=1)<=max(2,tile*.10)
        if best is None or m.sum()>best.sum():best=m
    n=int(best.sum())
    if n<12 or n/len(d)<.70:return None
    h,w=current.shape
    regions=set((int(x>=w/2),int(y>=h/2)) for x,y in a[best])
    if len(regions)<3:return None
    shift=np.median(d[best],axis=0)
    if not np.all(np.isfinite(shift)):return None
    return tuple(shift),float(n/len(d))

def estimate_grid_shift(previous,current,tile,span=1):
    """Compare overlapping terrain patches at grid-aligned offsets.
    Reject ambiguous repeated terrain and require independent patch agreement."""
    h,w=current.shape
    if previous.shape!=current.shape or tile<4:return None
    step=int(round(tile*span))
    radius=max(8,int(tile*.45))
    votes=[]
    for y in np.linspace(step+radius,h-step-radius-1,4).astype(int):
        for x in np.linspace(step+radius,w-step-radius-1,5).astype(int):
            if y-step-radius<0 or x-step-radius<0 or y+step+radius>=h or x+step+radius>=w:continue
            patch=previous[y-radius:y+radius+1,x-radius:x+radius+1]
            if patch.std()<10:continue
            search=current[y-radius-step:y+radius+step+1,x-radius-step:x+radius+step+1]
            scores=cv2.matchTemplate(search,patch,cv2.TM_CCOEFF_NORMED)
            _,peak,_,(px,py)=cv2.minMaxLoc(scores)
            other=scores.copy()
            gap=max(3,int(tile*.22))
            other[max(0,py-gap):py+gap+1,max(0,px-gap):px+gap+1]=-1
            if peak<.78 or peak-float(other.max())<.07:continue
            votes.append((px-step,py-step,x,y,peak))
    if len(votes)<5:return None
    best=max(([v for v in votes if np.hypot(v[0]-a[0],v[1]-a[1])<=max(2,tile*.10)] for a in votes),key=len)
    if len(best)<5 or len(best)/len(votes)<.75:return None
    if len(set((v[2]>=w/2,v[3]>=h/2) for v in best))<3:return None
    confidence=float(np.median([v[4] for v in best]))
    if span>1 and (len(best)<8 or confidence<.86):return None
    return tuple(np.median([v[:2] for v in best],axis=0)),confidence

def estimate_consensus_shift(previous,current,tile):
    phase=estimate_scene_shift(previous,current,tile)
    grid=estimate_grid_shift(previous,current,tile)
    if phase is not None and grid is not None:
        if min(phase[1],grid[1])>=.45 and np.linalg.norm(np.subtract(phase[0],grid[0]))<=max(2,tile*.10):
            return tuple(np.mean([phase[0],grid[0]],axis=0)),min(phase[1],grid[1])
    feature=estimate_feature_shift(previous,current,tile)
    votes=[v for v in (phase,feature,grid)
           if v is not None and np.all(np.isfinite(v[0])) and np.isfinite(v[1]) and v[1]>=.18]
    if len(votes)<2:return None
    best=max(([v for v in votes if np.linalg.norm(np.subtract(v[0],u[0]))<=max(2,tile*.12)] for u in votes),key=len)
    if len(best)<2 or any(np.linalg.norm(np.subtract(a[0],b[0]))>max(2,tile*.12) for a in best for b in best):return None
    return tuple(np.median([v[0] for v in best],axis=0)),float(np.median([v[1] for v in best]))

def location_similarity(reference, frame):
    """Score fixed-position terrain while allowing a moving foreground region."""
    if reference.shape != frame.shape or min(reference.shape) < 80:
        return -1.0
    height, width = frame.shape
    scores = []
    for top, bottom in ((0, height // 2), (height // 2, height)):
        for left, right in ((0, width // 2), (width // 2, width)):
            a = reference[top:bottom, left:right]
            b = frame[top:bottom, left:right]
            if min(a.std(), b.std()) < 8:
                continue
            score = float(cv2.matchTemplate(b, a, cv2.TM_CCOEFF_NORMED)[0, 0])
            if np.isfinite(score):
                scores.append(score)
    whole = float(cv2.matchTemplate(frame, reference, cv2.TM_CCOEFF_NORMED)[0, 0])
    if len(scores) == 4:
        return max(whole, sorted(scores)[1])
    return whole


def same_stationary_scene(previous,current,tile):
    if previous is None or previous.shape!=current.shape:return False
    if min(previous.std(),current.std())<8:return False
    if np.array_equal(previous,current):return True
    similarity=location_similarity(previous,current)
    if not np.isfinite(similarity) or similarity<.90:return False
    motion=estimate_consensus_shift(previous,current,tile)
    return bool(motion is not None and motion[1]>=.35 and max(map(abs,motion[0]))<=tile*.08)

def estimate_calibration(a,b,guess=None):
    shift,response=cv2.phaseCorrelate(np.float32(a),np.float32(b))
    guess=guess or 54.7
    candidates=[estimate_scene_shift(a,b,guess),estimate_feature_shift(a,b,guess),estimate_grid_shift(a,b,guess)]
    if np.isfinite(response) and response>=.25 and np.all(np.isfinite(shift)):candidates.append((shift,response))
    candidates=[(s,r) for item in candidates if item is not None for s,r in [item] if np.all(np.isfinite(s)) and r>=.25 and 4<=max(map(abs,s))<=300 and min(map(abs,s))<=max(2,max(map(abs,s))*.12)]
    if not candidates:raise RuntimeError("Movimento visual inconclusivo. Mova um SQM em linha reta ou use a escala manual.")
    best=max(([v for v in candidates if np.linalg.norm(np.subtract(v[0],u[0]))<=max(2,np.linalg.norm(u[0])*.08)] for u in candidates),key=len)
    if len(best)<2 or any(np.linalg.norm(np.subtract(u[0],v[0]))>max(2,min(np.linalg.norm(u[0]),np.linalg.norm(v[0]))*.08) for u in best for v in best):
        raise RuntimeError("Métodos de calibração não concordam. Repita o movimento ou use a escala manual.")
    shift=np.median([v[0] for v in best],axis=0)
    response=float(np.median([v[1] for v in best]))
    dist=float(max(map(abs,shift)))
    return dist,response

def match_minimap_offset(previous, current, offsets):
    """Find a unique terrain translation using regions outside the fixed crosshair."""
    if previous.shape != current.shape or min(previous.shape) < 80:
        return None
    height, width = previous.shape
    margin_x = max(abs(dx) for dx, _ in offsets)
    margin_y = max(abs(dy) for _, dy in offsets)
    center_x, center_y = width // 2, height // 2
    gap_x, gap_y = max(6, width // 16), max(6, height // 16)
    patches = []
    for left, right in ((margin_x, center_x-gap_x), (center_x+gap_x, width-margin_x)):
        for top, bottom in ((margin_y, center_y-gap_y), (center_y+gap_y, height-margin_y)):
            if min(right-left, bottom-top) < 10:
                continue
            patch = previous[top:bottom,left:right]
            if cv2.meanStdDev(patch)[1].item() >= 5:
                patches.append((top,bottom,left,right,patch))
    if not patches:
        return None
    ranked = []
    for dx,dy in offsets:
        scores = []
        for top,bottom,left,right,patch in patches:
            sample = current[top-dy:bottom-dy,left-dx:right-dx]
            if cv2.meanStdDev(sample)[1].item() < 5:
                continue
            score = float(cv2.matchTemplate(sample, patch, cv2.TM_CCOEFF_NORMED)[0,0])
            if np.isfinite(score):
                scores.append(score)
        if len(scores) == len(patches):
            ranked.append((float(np.median(scores)),dx,dy))
    ranked.sort(reverse=True)
    minimum_score = .98 if len(patches) == 1 else .90
    minimum_gap = .025 if len(patches) == 1 else .008
    if not ranked or ranked[0][0] < minimum_score:
        return None
    score,dx,dy = ranked[0]
    if len(ranked) > 1 and score-ranked[1][0] < minimum_gap:
        return None
    return (dx,dy),score


def minimap_step(previous,current,tile,span=1):
    # Compare larger cardinal shifts as well so a missed frame cannot look like a one-tile move.
    steps = [(0,0),(0,1),(0,-1),(1,0),(-1,0),(1,1),(1,-1),(-1,1),(-1,-1)]
    for size in (2,3):
        steps.extend([(0,size),(0,-size),(size,0),(-size,0)])
    offsets = {(round(x*tile),round(y*tile)):(x,y) for x,y in steps}
    result = match_minimap_offset(previous,current,list(offsets))
    if result is None:
        return None
    step = offsets[result[0]]
    return step if max(map(abs,step)) <= span else None

def minimap_location_delta(previous,current,tile):
    offsets={(round(x*tile),round(y*tile)):(x,y) for x in range(-3,4) for y in range(-3,4)}
    result=match_minimap_offset(previous,current,list(offsets))
    if result is None or result[1]<.97:
        return None
    return offsets[result[0]]


def match_positions(screen, icon, minimum=.97):
    gray = cv2.cvtColor(icon, cv2.COLOR_BGRA2GRAY)
    mask = (icon[:, :, 3] >= 192).astype(np.uint8) * 255
    scores = cv2.matchTemplate(screen, gray, cv2.TM_SQDIFF_NORMED, mask=mask)
    scores[~np.isfinite(scores)] = 1
    height, width = gray.shape
    for _ in range(8):
        error, _, (left, top), _ = cv2.minMaxLoc(scores)
        if error > 1-minimum:
            return
        yield left+width//2, top+height//2, error
        scores[max(0,top-height):top+height+1,max(0,left-width):left+width+1] = 1


def find_panel(screen,cross,floor_down,floor_up):
    height,width = screen.shape
    possibilities = []
    ups = list(match_positions(screen,floor_up))
    for bx,by,button_error in match_positions(screen,floor_down):
        if not any(abs(x-bx)<=1 and abs(y-(by-24))<=1 for x,y,_ in ups):
            continue
        right,bottom = bx+38,by+14
        for cx,cy,cross_error in match_positions(screen,cross):
            left,top = 2*cx-right,2*cy-bottom
            panel_width,panel_height = right-left,bottom-top
            if (0<=left<right<=width and 0<=top<bottom<=height
                    and 85<=panel_width<=520 and 85<=panel_height<=520):
                possibilities.append((button_error+cross_error,(left,top,panel_width,panel_height)))
    possibilities.sort()
    if not possibilities or (len(possibilities)>1 and possibilities[1][0]-possibilities[0][0]<.01):
        return None
    return possibilities[0][1]


def infer_pixels_per_tile(terrain):
    """Find the grid spacing from static map boundaries, excluding the UI."""
    values = terrain.astype(np.int16)
    h,w = values.shape
    mask = np.ones((h,w),dtype=bool)
    mask[:27,:52] = False
    mask[-48:,-52:] = False
    mask[h//2-9:h//2+9,w//2-9:w//2+9] = False
    xs = np.nonzero((np.abs(np.diff(values,axis=1))>=12) & mask[:,1:] & mask[:,:-1])[1]+1
    ys = np.nonzero((np.abs(np.diff(values,axis=0))>=12) & mask[1:] & mask[:-1])[0]+1
    grids = []
    for coordinates in (xs,ys):
        positions = np.unique(coordinates)
        if len(positions)<6:
            return None
        for spacing in (16,8,4,2):
            counts = np.bincount(positions % spacing,minlength=spacing)
            if counts.max()>=.88*len(positions):
                grids.append(spacing)
                break
        else:
            grids.append(1)
    return grids[0] if grids[0]==grids[1] else None


def client_minimap_assets(window):
    """Find the UI assets next to the selected client executable."""
    import ctypes
    from ctypes import wintypes
    from pathlib import Path
    import win32process

    _,pid=win32process.GetWindowThreadProcessId(window._hWnd)
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.OpenProcess.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD)
    kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes=(wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD))
    kernel.CloseHandle.argtypes=(wintypes.HANDLE,)
    handle=kernel.OpenProcess(0x1000,False,pid)
    if not handle:
        raise OSError("Não consegui identificar o cliente selecionado.")
    try:
        path=ctypes.create_unicode_buffer(32768)
        size=wintypes.DWORD(len(path))
        if not kernel.QueryFullProcessImageNameW(handle,0,path,ctypes.byref(size)):
            raise OSError("Não consegui identificar a pasta do cliente.")
    finally:
        kernel.CloseHandle(handle)
    return Path(path.value).parent/"data"/"images"/"game"/"minimap"


class SQMTracker:
    """Relative visual odometry: screen-scene translation calibrated against one SQM."""
    def __init__(self, root, target, can_reconfigure=None):
        self.can_reconfigure=can_reconfigure or (lambda: True); self.background=False; self.valid=False; self.root=root; self.target=target; self.win=tk.Toplevel(root)
        self.win.title("Biel Hazzard • Leitura visual SQM"); self.win.geometry("560x510")
        self.roi=None; self.px_tile=None; self.minimap=False
        self.support_roi=None; self.support_scale=None
        self.map_header=None; self.header_offset=None; self.active_roi=None
        self.pos=[0,0]; self.last=None; self.recording_candidate=None
        folder=os.path.join(os.getenv("LOCALAPPDATA") or os.path.expanduser("~"),"BielHazzard")
        os.makedirs(folder,exist_ok=True)
        self.path=os.path.join(folder,"sqm_profile.json")
        self.load_profile()
        ttk.Label(self.win,text="LOCALIZAÇÃO RELATIVA POR VISÃO (experimental)",font=("Segoe UI",11,"bold")).pack(pady=10)
        ttk.Label(self.win,text="Selecione somente a área do mapa/jogo, sem barras estáticas.").pack()
        ttk.Button(self.win,text="1 • Selecionar área visual",command=self.select_roi).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Selecionar minimapa centrado no +",command=lambda:self.select_roi(minimap=True)).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Fixar referência do cabeçalho do minimapa",command=self.select_map_header).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Área de apoio no cenário (opcional)",command=lambda:self.select_roi(support=True)).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="2 • Calibrar escala (mover exatamente 1 SQM)",command=self.calibrate).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Ajustar escala manualmente (px/SQM)",command=self.manual_scale).pack(fill="x",padx=18,pady=5)
        self.native_walk=tk.BooleanVar(value=False)
        ttk.Checkbutton(self.win,text="Usar caminhada nativa pelo minimapa (experimental)",variable=self.native_walk).pack(pady=3)
        ttk.Button(self.win,text="Zerar coordenada relativa",command=self.reset).pack(fill="x",padx=18,pady=5)
        self.status=tk.StringVar(value="Perfil não calibrado — selecione ROI e calibre.")
        ttk.Label(self.win,textvariable=self.status,wraplength=520).pack(padx=15,pady=12)
        ttk.Label(self.win,text="Limite: estima deslocamento relativo da cena; não identifica coordenada absoluta do servidor nem distingue tiles visualmente iguais.").pack(padx=12)
        self.win.protocol("WM_DELETE_WINDOW",self.close)
        if self.roi and self.px_tile:self.status.set(f"Perfil carregado: escala {self.px_tile:.1f}px/SQM; posição relativa {self.pos}.")
    def rect(self):
        w=self.target
        return (int(w.left),int(w.top),int(w.width),int(w.height))
    def screen(self):
        if self.background:
            from window_io import capture_window
            return cv2.cvtColor(capture_window(self.target),cv2.COLOR_BGRA2GRAY)
        if not self.target.isActive:raise RuntimeError('Janela sem foco no modo normal')
        x,y,w,h=self.rect()
        if w<100 or h<100:raise RuntimeError("Janela do game inválida/minimizada.")
        im=np.array(pyautogui.screenshot(region=(x,y,w,h)))
        return cv2.cvtColor(im,cv2.COLOR_RGB2GRAY)
    @staticmethod
    def region(image, roi):
        x,y,w,h=roi
        if min(x,y)<0 or x+w>image.shape[1] or y+h>image.shape[0]:
            raise RuntimeError("Área visual fora da janela. Selecione a área novamente.")
        return image[y:y+h,x:x+w]

    def auto_setup_minimap(self):
        asset_dir=client_minimap_assets(self.target)
        icons=[]
        for filename in ("cross.png","floor_down.png","floor_up.png"):
            path=asset_dir/filename
            if not path.is_file():
                raise RuntimeError("O cliente selecionado não expõe os controles do minimapa reconhecidos pelo modo automático.")
            icon=cv2.imdecode(np.frombuffer(path.read_bytes(),dtype=np.uint8),cv2.IMREAD_UNCHANGED)
            if icon is None or icon.ndim!=3 or icon.shape[2]!=4:
                raise RuntimeError("O cliente usa um formato de minimapa diferente.")
            icons.append(icon if filename=="cross.png" else icon[32:48,:16])
        image=self.screen()
        roi=find_panel(image,*icons)
        if roi is None:
            raise RuntimeError("Abra o minimapa e mantenha o marcador + no centro para o bot localizar o painel.")
        scale=infer_pixels_per_tile(self.region(image,roi))
        if scale is None:
            raise RuntimeError("O minimapa está sem detalhes suficientes. Abra a área do mapa com terreno visível.")
        self.roi=roi
        self.active_roi=roi
        self.px_tile=scale
        self.minimap=True
        self.auto_icons=icons
        self.map_header=self.header_offset=None
        self.support_roi=self.support_scale=None
        self.invalidate()

    def select_map_header(self):
        if not self.can_reconfigure():
            return
        if not self.minimap or not self.roi:
            self.status.set("Selecione a área do minimapa antes do cabeçalho.")
            return
        try:
            self.target.activate()
            time.sleep(.3)
            image=self.screen()
            x,y,w,h=map(int,cv2.selectROI("Selecione só o ícone e o título do minimapa",image,False,False))
            if w<20 or h<8:
                return
            header=image[y:y+h,x:x+w].copy()
            if header.std()<10:
                raise ValueError("Selecione um cabeçalho com ícone e texto legíveis.")
            self.map_header=header
            self.header_offset=(self.roi[0]-x,self.roi[1]-y)
            self.active_roi=None
            self.save_profile()
            self.status.set("Cabeçalho salvo. O bot pode localizar o painel se ele mudar de lugar.")
        except Exception as error:
            messagebox.showerror("Cabeçalho do minimapa",str(error),parent=self.win)
        finally:
            cv2.destroyAllWindows()

    def locate_minimap(self,image):
        icons=getattr(self,'auto_icons',None)
        if icons is not None:
            x,y,w,h=self.active_roi
            cross=icons[0]
            ih,iw=cross.shape[:2]
            cx,cy=x+w//2,y+h//2
            sample=image[max(0,cy-ih//2-2):cy+ih//2+2,max(0,cx-iw//2-2):cx+iw//2+2]
            found=list(match_positions(sample,cross)) if sample.shape[0]>=ih and sample.shape[1]>=iw else []
            if not found or found[0][:2]!=(sample.shape[1]//2,sample.shape[0]//2):
                self.active_roi=find_panel(image,*icons)
                if self.active_roi is None:
                    self.active_roi=(x,y,w,h)
                    raise RuntimeError("Minimapa não localizado. Deixe o painel aberto e centralizado.")
            return self.active_roi
        header=getattr(self,'map_header',None)
        offset=getattr(self,'header_offset',None)
        if header is None or offset is None:
            self.active_roi=self.roi
            return self.roi
        if header.shape[0]>image.shape[0] or header.shape[1]>image.shape[1]:
            raise RuntimeError("O cabeçalho salvo não cabe na janela selecionada.")
        scores=cv2.matchTemplate(image,header,cv2.TM_CCOEFF_NORMED)
        _,score,_,(x,y)=cv2.minMaxLoc(scores)
        h,w=header.shape
        scores[max(0,y-h):y+h+1,max(0,x-w):x+w+1]=-1
        if not np.isfinite(score) or score<.88 or score-float(scores.max())<.07:
            raise RuntimeError("Cabeçalho do minimapa não localizado. Confira se o painel está visível.")
        roi=(x+offset[0],y+offset[1],self.roi[2],self.roi[3])
        self.region(image,roi)
        self.active_roi=roi
        return roi

    def crop(self):
        if not self.roi:
            raise RuntimeError("Selecione a área visual primeiro.")
        image=self.screen()
        primary=self.region(image,self.locate_minimap(image))
        if not self.has_support():
            return primary
        support=self.region(image,self.support_roi)
        h,w=primary.shape
        sh,sw=support.shape
        result=np.zeros((h+sh,max(w,sw)),dtype=primary.dtype)
        result[:h,:w]=primary
        result[h:,:sw]=support
        return result

    def has_support(self):
        return bool(getattr(self,'minimap',False) and getattr(self,'support_roi',None) and getattr(self,'support_scale',None))

    def primary_frame(self, frame):
        if not self.has_support():
            return frame
        return frame[:self.roi[3],:self.roi[2]]

    def minimap_displacement(self, before, after, *, span=1):
        if before.shape!=after.shape:
            return None
        delta=minimap_step(self.primary_frame(before),self.primary_frame(after),self.px_tile,span=span)
        if not self.has_support():
            return delta
        h=self.roi[3]
        w=self.support_roi[2]
        terrain_before,terrain_after=before[h:,:w],after[h:,:w]
        if delta is None or delta==(0,0):
            secondary=self.world_displacement(terrain_before,terrain_after,self.support_scale)
        else:
            step=round(self.support_scale)
            choices={(x*step,y*step):(x,y) for x in (-1,0,1) for y in (-1,0,1)}
            match=match_minimap_offset(terrain_before,terrain_after,list(choices))
            secondary=choices[match[0]] if match is not None else None
        if delta is None or delta==(0,0):
            return secondary if secondary is not None else delta
        if secondary is None or secondary==(0,0) or secondary==delta:
            return delta
        return None

    def select_roi(self,minimap=False,support=False):
        if not self.can_reconfigure():return
        if support and not self.minimap:
            self.status.set('Selecione o minimapa antes da área de apoio.')
            return
        try:
            self.target.activate();time.sleep(.3)
            im=self.screen(); cv2.namedWindow("Selecione viewport do jogo — ENTER confirma",cv2.WINDOW_NORMAL)
            r=cv2.selectROI("Selecione viewport do jogo — ENTER confirma",im,False,False);cv2.destroyAllWindows()
            x,y,w,h=map(int,r)
            if w<80 or h<80:return
            if support:
                self.support_roi=[x,y,w,h]
                self.support_scale=None
            else:
                self.roi=[x,y,w,h]
                self.px_tile=None
                self.minimap=minimap
                self.auto_icons=None
                self.map_header=None
                self.header_offset=None
                self.active_roi=None
                self.support_roi=None
                self.support_scale=None
            self.invalidate();self.save_profile()
            self.status.set(f"Área visual selecionada {w}×{h}. Agora calibre 1 SQM.")
        except Exception as e:messagebox.showerror("ROI",str(e),parent=self.win)
    def calibrate(self):
        if not self.can_reconfigure():return
        try:
            if not self.roi:raise RuntimeError("Selecione a área visual primeiro.")
            direction="para a direita" if self.minimap else "em linha reta"
            messagebox.showinfo("Calibrar",f"Deixe o personagem parado e confirme. Depois mova exatamente um SQM {direction} durante os próximos quatro segundos e aguarde a captura.",parent=self.win)
            self.target.activate();time.sleep(.3);before=self.screen();time.sleep(4.0);after=self.screen()
            a,b=self.region(before,self.locate_minimap(before)),self.region(after,self.locate_minimap(after))
            if self.minimap:
                limit=min(24,max(1,a.shape[1]//2-a.shape[1]//16-10))
                match=match_minimap_offset(a,b,[(x,0) for x in range(limit+1)])
                if match is None or match[0][0]==0:
                    raise RuntimeError("Na calibração do minimapa, mova exatamente um SQM para a direita.")
                dist,response=float(match[0][0]),match[1]
            else:
                dist,response=estimate_calibration(a,b,self.px_tile)
            support_scale=None
            if self.minimap and self.support_roi:
                support_scale,_=estimate_calibration(self.region(before,self.support_roi),self.region(after,self.support_roi),self.support_scale)
            self.px_tile=dist;self.support_scale=support_scale;self.invalidate();self.save_profile()
            self.status.set(f"Calibrado: {dist:.1f}px/SQM (correlação {response:.2f}). Leitura relativa pronta.")
        except Exception as e:messagebox.showerror("Calibração SQM",str(e),parent=self.win)
    def manual_scale(self):
        if not self.can_reconfigure():return
        if not self.roi:
            self.status.set("Selecione a área visual primeiro.");return
        value=simpledialog.askfloat("Escala SQM","Pixels por SQM medidos na mesma resolução e área visual:",initialvalue=self.px_tile or (4 if self.minimap else 54.7),minvalue=1 if self.minimap else 4,maxvalue=300,parent=self.win)
        if value is None or not np.isfinite(value):return
        self.px_tile=float(value);self.invalidate()
        self.save_profile()
        self.status.set(f"Escala manual: {value:.1f}px/SQM. Confirme com um movimento de teste.")
    @property
    def calibrated(self):
        return bool(self.roi and self.px_tile)

    def anchor(self, position, scene):
        if not self.calibrated or scene.std() < 8:
            raise ValueError("Selecione a área, calibre 1 SQM e capture um cenário com textura.")
        self.pos = list(position)
        self.last = scene
        self.valid = True
        self.recording_candidate = None

    def invalidate(self):
        self.valid = False
        self.last = None
        self.recording_candidate = None

    def confirm_stationary(self, scene):
        if not self.valid:
            return False
        if getattr(self,'minimap',False):
            return self.minimap_displacement(self.last,scene)==(0,0)
        return same_stationary_scene(self.last, scene, self.px_tile)

    def displacement(self, before, after):
        """Return a confirmed step, zero for a stationary scene, or None."""
        if getattr(self,'minimap',False):
            return self.minimap_displacement(before,after)
        return self.world_displacement(before,after,self.px_tile)

    @staticmethod
    def world_displacement(before,after,tile):
        if same_stationary_scene(before, after, tile):
            return (0, 0)
        if before.shape != after.shape:
            return None
        estimate = estimate_consensus_shift(before, after, tile)
        if estimate is None or estimate[1] < .35:
            return None
        delta = tuple(-value / tile for value in estimate[0])
        step = tuple(round(value) for value in delta)
        if max(map(abs, step)) != 1 or any(abs(value - cell) > .18 for value, cell in zip(delta, step)):
            return None
        return step

    def recording_displacement(self, before, after, *, allow_gap=True):
        """Check two independent estimates before running the optical-flow fallback."""
        if getattr(self,'minimap',False):
            return self.minimap_displacement(before,after,span=3 if allow_gap else 1)
        candidate = getattr(self, "recording_candidate", None)
        self.recording_candidate = None
        if before.shape != after.shape:
            return None
        tile = self.px_tile
        if np.array_equal(before, after):
            return (0, 0) if after.std() >= 8 else None
        phase = estimate_scene_shift(before, after, tile)
        grid = estimate_grid_shift(before, after, tile)
        if phase is not None and grid is not None:
            if min(phase[1], grid[1]) >= .45 and np.linalg.norm(np.subtract(phase[0], grid[0])) <= max(2, tile * .10):
                delta = tuple(-value / tile for value in grid[0])
                step = tuple(round(value) for value in delta)
                if max(map(abs, delta)) <= .08:
                    return (0, 0)
                if max(map(abs, step)) == 1 and all(abs(value - cell) <= .18 for value, cell in zip(delta, step)):
                    return step
        adjacent = self.displacement(before, after)
        if adjacent is not None:
            return adjacent
        if grid is not None and grid[1] >= .90:
            delta = tuple(-value / tile for value in grid[0])
            step = tuple(round(value) for value in delta)
            if max(map(abs, step)) == 1 and all(abs(value - cell) <= .12 for value, cell in zip(delta, step)):
                # A grid-only reading must survive a second frame at the same position.
                self.recording_candidate = step
                if step == candidate:
                    return step
                return None
        if not allow_gap:
            return None
        wide = estimate_grid_shift(before, after, tile, span=3)
        if wide is None:
            return None
        delta = tuple(-value / tile for value in wide[0])
        count = tuple(round(value) for value in delta)
        if 2 <= max(map(abs, count)) <= 3 and min(map(abs, count)) == 0:
            if all(abs(value - cell) <= .14 for value, cell in zip(delta, count)):
                return count
        return None

    def reset(self):
        if not self.can_reconfigure():
            return
        self.invalidate()
        self.pos = [0, 0]
        self.save_profile()
        self.status.set("Origem relativa redefinida para (0,0).")

    def load_profile(self):
        import base64
        try:
            d=json.load(open(self.path,encoding="utf8"));self.roi=d.get("roi");self.px_tile=d.get("pixels_per_sqm");self.minimap=bool(d.get("minimap"));self.support_roi=d.get("support_roi");self.support_scale=d.get("support_scale");self.pos=[0,0]
            if d.get("map_header") and d.get("header_offset"):
                raw=base64.b64decode(d["map_header"],validate=True)
                self.map_header=cv2.imdecode(np.frombuffer(raw,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
                self.header_offset=tuple(d["header_offset"])
        except:pass
    def save_profile(self):
        import base64
        encoded=None
        if self.map_header is not None:
            ok,data=cv2.imencode(".png",self.map_header)
            if ok:
                encoded=base64.b64encode(data.tobytes()).decode("ascii")
        try:json.dump({"roi":self.roi,"pixels_per_sqm":self.px_tile,"minimap":self.minimap,"support_roi":self.support_roi,"support_scale":self.support_scale,"map_header":encoded,"header_offset":self.header_offset,"relative_position":self.pos,"updated":time.time()},open(self.path,"w",encoding="utf8"),indent=2)
        except:pass
    def close(self):
        self.win.withdraw()
