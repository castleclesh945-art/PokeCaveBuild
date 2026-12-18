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
    votes=[v for v in (estimate_scene_shift(previous,current,tile),
                       estimate_feature_shift(previous,current,tile),
                       estimate_grid_shift(previous,current,tile))
           if v is not None and np.all(np.isfinite(v[0])) and np.isfinite(v[1]) and v[1]>=.18]
    if len(votes)<2:return None
    best=max(([v for v in votes if np.linalg.norm(np.subtract(v[0],u[0]))<=max(2,tile*.12)] for u in votes),key=len)
    if len(best)<2 or any(np.linalg.norm(np.subtract(a[0],b[0]))>max(2,tile*.12) for a in best for b in best):return None
    return tuple(np.median([v[0] for v in best],axis=0)),float(np.median([v[1] for v in best]))

def same_stationary_scene(previous,current,tile):
    if previous is None or previous.shape!=current.shape:return False
    if min(previous.std(),current.std())<8:return False
    if np.array_equal(previous,current):return True
    similarity=float(cv2.matchTemplate(current,previous,cv2.TM_CCOEFF_NORMED)[0,0])
    if not np.isfinite(similarity) or similarity<.90:return False
    motion=estimate_consensus_shift(previous,current,tile)
    return bool(motion is not None and motion[1]>=.35 and max(map(abs,motion[0]))<=tile*.08)

def estimate_calibration(a,b,guess=None,expected_scroll=None):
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
    if expected_scroll is not None:
        axis = 0 if expected_scroll[0] else 1
        if shift[axis] * expected_scroll[axis] <= 0 or abs(shift[axis]) <= abs(shift[1-axis]):
            raise RuntimeError("O movimento observado não corresponde à direção esperada.")
    response=float(np.median([v[1] for v in best]))
    dist=float(max(map(abs,shift)))
    return dist,response

def match_nearby_sqm(reference, current, scale):
    """Relocalize using overlapping artwork after the camera has scrolled."""
    if reference.shape != current.shape or min(current.shape) < 80:
        return None
    motion = estimate_scene_shift(reference, current, scale)
    if motion is None or motion[1] < .35:
        return None
    shift, _ = motion
    offset = tuple(round(-pixel / scale) for pixel in shift)
    if max(map(abs, offset)) > 3 or any(
            abs(pixel / scale + cell) > .18 for pixel, cell in zip(shift, offset)):
        return None
    dx, dy = (round(-cell * scale) for cell in offset)
    height, width = current.shape
    left, top = max(0, -dx), max(0, -dy)
    right, bottom = min(width, width - dx), min(height, height - dy)
    if (right - left) * (bottom - top) < .4 * width * height:
        return None
    a = reference[top:bottom, left:right]
    b = current[top+dy:bottom+dy, left+dx:right+dx]
    if min(a.std(), b.std()) < 8:
        return None
    score = float(cv2.matchTemplate(b, a, cv2.TM_CCOEFF_NORMED)[0, 0])
    return (score, offset) if np.isfinite(score) and score >= .94 else None


def fixed_minimap_cell(position, point, shape, scales, origin):
    height, width = shape
    x, y = point
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError("Clique dentro do minimapa.")
    origin_x, origin_y = origin
    if not (0 <= origin_x < width and 0 <= origin_y < height):
        raise ValueError("Marque a posição atual dentro do minimapa.")
    return (position[0] + round((x - origin_x) / scales[0]),
            position[1] + round((y - origin_y) / scales[1]))


def measure_minimap_shift(before, after, axis, sign):
    estimate = estimate_scene_shift(before, after, 4)
    if estimate is None:
        raise RuntimeError("O minimapa não apresentou um deslocamento reconhecível.")
    shift, confidence = estimate
    distance = shift[axis] * sign
    if not .7 <= distance <= 40 or abs(shift[1-axis]) > max(.6, distance * .2) or confidence < .35:
        raise RuntimeError("O deslocamento do minimapa não corresponde ao passo indicado.")
    return distance


class SQMTracker:
    """Relative visual odometry: screen-scene translation calibrated against one SQM."""
    def __init__(self, root, target, can_reconfigure=None):
        self.can_reconfigure=can_reconfigure or (lambda: True); self.background=False; self.valid=False; self.root=root; self.target=target; self.win=tk.Toplevel(root)
        self.win.title("Biel Hazzard • Leitura visual SQM"); self.win.geometry("560x450")
        self.roi=None; self.px_tile=None
        self.minimap_roi = None
        self.minimap_scale = None
        self.pos=[0,0]; self.last=None
        folder=os.path.join(os.getenv("LOCALAPPDATA") or os.path.expanduser("~"),"BielHazzard")
        os.makedirs(folder,exist_ok=True)
        self.path=os.path.join(folder,"sqm_profile.json")
        self.load_profile()
        ttk.Label(self.win,text="LOCALIZAÇÃO RELATIVA POR VISÃO (experimental)",font=("Segoe UI",11,"bold")).pack(pady=10)
        ttk.Label(self.win,text="Selecione somente a área do mapa/jogo, sem barras estáticas.").pack()
        ttk.Button(self.win,text="1 • Selecionar área visual",command=self.select_roi).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Calibrar automaticamente",command=self.auto_calibrate).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Calibrar manualmente (mover 1 SQM)",command=self.calibrate).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Ajustar escala manualmente (px/SQM)",command=self.manual_scale).pack(fill="x",padx=18,pady=5)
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
    def crop(self):
        if not self.roi:raise RuntimeError("Selecione a área visual primeiro.")
        x,y,w,h=self.roi; im=self.screen()
        if x+w>im.shape[1] or y+h>im.shape[0]:raise RuntimeError("ROI saiu dos limites da janela; selecione novamente.")
        return im[y:y+h,x:x+w]
    def select_roi(self):
        if not self.can_reconfigure():return
        try:
            self.target.activate();time.sleep(.3)
            im=self.screen(); cv2.namedWindow("Selecione viewport do jogo — ENTER confirma",cv2.WINDOW_NORMAL)
            r=cv2.selectROI("Selecione viewport do jogo — ENTER confirma",im,False,False);cv2.destroyAllWindows()
            x,y,w,h=map(int,r)
            if w<80 or h<80:return
            self.roi=[x,y,w,h];self.px_tile=None;self.last=None;self.valid=False;self.save_profile()
            self.status.set(f"Área visual selecionada {w}×{h}. Agora calibre 1 SQM.")
        except Exception as e:messagebox.showerror("ROI",str(e),parent=self.win)
    def auto_calibrate(self):
        if not self.can_reconfigure():
            return
        try:
            self.measure_automatic_scale()
            self.save_profile()
            self.status.set(f"Calibração automática concluída: {self.px_tile:.1f}px/SQM.")
        except Exception as error:
            messagebox.showwarning("Calibração SQM", str(error), parent=self.win)

    def measure_automatic_scale(self):
        self.target.activate()
        time.sleep(.2)
        original_roi, original_scale = self.roi, self.px_tile
        try:
            if not self.roi:
                height, width = self.screen().shape
                self.roi = [width // 5, height // 5, width * 3 // 5, height * 3 // 5]
            origin = self.crop()
            scales = []
            for forward, backward, scroll in (("right", "left", (-1, 0)), ("down", "up", (0, -1))):
                before = self.crop()
                if not self.target.isActive:
                    raise RuntimeError("Mantenha o jogo em foco durante a calibração.")
                pyautogui.press(forward, _pause=False)
                time.sleep(.32)
                moved = self.crop()
                scale, _ = estimate_calibration(before, moved, original_scale, scroll)
                if not self.target.isActive:
                    raise RuntimeError("O jogo perdeu o foco durante a calibração.")
                pyautogui.press(backward, _pause=False)
                time.sleep(.32)
                restored = self.crop()
                reverse, _ = estimate_calibration(moved, restored, scale, tuple(-v for v in scroll))
                if abs(reverse - scale) > max(2, scale * .15) or not same_stationary_scene(origin, restored, scale):
                    raise RuntimeError("O retorno ao SQM inicial não pôde ser confirmado.")
                scales.extend((scale, reverse))
            scale = float(np.median(scales))
            if max(abs(value - scale) for value in scales) > max(2, scale * .15):
                raise RuntimeError("As escalas horizontal e vertical não concordam.")
        except Exception:
            self.roi, self.px_tile = original_roi, original_scale
            self.invalidate()
            raise
        self.px_tile = scale
        self.invalidate()

    def calibrate_minimap(self):
        self.target.activate()
        time.sleep(.25)
        screen = self.screen()
        title = "Selecione a area do minimapa e pressione Enter"
        cv2.namedWindow(title, cv2.WINDOW_NORMAL)
        try:
            x, y, width, height = map(int, cv2.selectROI(title, screen, False, False))
        finally:
            cv2.destroyWindow(title)
        if min(width, height) < 80:
            raise ValueError("Selecione todo o interior do minimapa (mínimo de 80 × 80 px).")
        roi = (x, y, width, height)
        self.target.activate()
        time.sleep(.25)
        scales = []
        try:
            for axis, (forward, backward) in enumerate((("right", "left"), ("down", "up"))):
                before = self.minimap_crop(roi)
                if not self.target.isActive:
                    raise RuntimeError("Mantenha o jogo em foco durante a calibração.")
                pyautogui.press(forward, _pause=False)
                time.sleep(.35)
                moved = self.minimap_crop(roi)
                scale = measure_minimap_shift(before, moved, axis, -1)
                if not self.target.isActive:
                    raise RuntimeError("O jogo perdeu o foco durante a calibração.")
                pyautogui.press(backward, _pause=False)
                time.sleep(.35)
                restored = self.minimap_crop(roi)
                reverse = measure_minimap_shift(moved, restored, axis, 1)
                if abs(scale - reverse) > max(.5, scale * .2):
                    raise RuntimeError("O retorno ao SQM inicial não foi confirmado.")
                scales.append((scale + reverse) / 2)
        finally:
            self.invalidate()
        self.minimap_roi, self.minimap_scale = roi, tuple(scales)
        self.save_profile()

    def minimap_crop(self, roi=None):
        x, y, width, height = roi or self.minimap_roi
        image = self.screen()
        if x + width > image.shape[1] or y + height > image.shape[0]:
            raise ValueError("A janela mudou. Recalibre o minimapa.")
        return image[y:y+height, x:x+width]

    def pick_fixed_minimap_cell(self, position):
        if self.minimap_roi is None or self.minimap_scale is None:
            raise ValueError("Calibre o minimapa antes de marcar um destino.")
        image = self.minimap_crop()
        points = []
        title = "Destino fixo no minimapa"
        cv2.namedWindow(title, cv2.WINDOW_AUTOSIZE)
        def clicked(event, x, y, flags, data):
            if event == cv2.EVENT_LBUTTONUP and len(points) < 2:
                points.append((x, y))
        try:
            cv2.imshow(title, image)
            cv2.setWindowTitle(title, "1/2 Clique na cruz do personagem (Esc cancela)")
            cv2.setMouseCallback(title, clicked)
            origin_drawn = False
            while len(points) < 2:
                if cv2.waitKey(25) == 27 or cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
                    return None
                if len(points) == 1 and not origin_drawn:
                    preview = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
                    cv2.drawMarker(preview, points[0], (0, 255, 255), markerSize=9)
                    cv2.imshow(title, preview)
                    origin_drawn = True
                    cv2.setWindowTitle(title, "2/2 Clique no destino (Esc cancela)")
            return fixed_minimap_cell(position, points[1], image.shape, self.minimap_scale, points[0])
        finally:
            cv2.destroyAllWindows()

    def restore_minimap_profile(self, profile):
        self.minimap_roi = self.minimap_scale = None
        if profile.get("window_size") != list(self.rect()[2:]):
            return
        roi, scale = profile.get("minimap_roi"), profile.get("minimap_scale")
        if not isinstance(roi, list) or len(roi) != 4 or any(type(v) is not int for v in roi):
            return
        x, y, w, h = roi
        width, height = self.rect()[2:]
        if x < 0 or y < 0 or min(w, h) < 80 or x+w > width or y+h > height:
            return
        if not isinstance(scale, list) or len(scale) != 2 or any(
                type(v) not in (int, float) or not .7 <= v <= 40 for v in scale):
            return
        self.minimap_roi, self.minimap_scale = tuple(roi), tuple(scale)

    def route_profile(self):
        if not self.calibrated:
            return None
        return {"window_size": list(self.rect()[2:]), "roi": self.roi.copy(),
                "pixels_per_sqm": self.px_tile,
                "minimap_roi": list(self.minimap_roi) if self.minimap_roi else None,
                "minimap_scale": list(self.minimap_scale) if self.minimap_scale else None}

    def restore_route_profile(self, profile):
        if not isinstance(profile, dict) or profile.get("window_size") != list(self.rect()[2:]):
            return False
        roi = profile.get("roi")
        scale = profile.get("pixels_per_sqm")
        width, height = self.rect()[2:]
        if not isinstance(roi, list) or len(roi) != 4 or any(type(v) is not int for v in roi):
            return False
        x, y, w, h = roi
        if x < 0 or y < 0 or min(w, h) < 80 or x+w > width or y+h > height:
            return False
        if type(scale) not in (int, float) or not 4 <= scale <= 300:
            return False
        self.roi, self.px_tile = roi.copy(), float(scale)
        if "minimap_roi" in profile:
            self.restore_minimap_profile(profile)
        self.invalidate()
        self.status.set("Calibração da rota carregada. Aguardando reconhecer o ponto.")
        return True

    def calibrate(self):
        if not self.can_reconfigure():return
        try:
            if not self.roi:raise RuntimeError("Selecione a área visual primeiro.")
            messagebox.showinfo("Calibrar","Deixe o personagem parado e confirme. Depois mova manualmente EXATAMENTE um SQM em linha reta durante os próximos quatro segundos e aguarde a captura.",parent=self.win)
            self.target.activate();time.sleep(.3);a=self.crop();time.sleep(4.0);b=self.crop()
            dist,response=estimate_calibration(a,b,self.px_tile)
            self.px_tile=dist;self.invalidate();self.save_profile()
            self.status.set(f"Calibrado: {dist:.1f}px/SQM (correlação {response:.2f}). Leitura relativa pronta.")
        except Exception as e:messagebox.showerror("Calibração SQM",str(e),parent=self.win)
    def manual_scale(self):
        if not self.can_reconfigure():return
        if not self.roi:
            self.status.set("Selecione a área visual primeiro.");return
        value=simpledialog.askfloat("Escala SQM","Pixels por SQM medidos na mesma resolução e área visual:",initialvalue=self.px_tile or 54.7,minvalue=4,maxvalue=300,parent=self.win)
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

    def invalidate(self):
        self.valid = False
        self.last = None

    def confirm_stationary(self, scene):
        return self.valid and same_stationary_scene(self.last, scene, self.px_tile)

    def displacement(self, before, after):
        """Return a confirmed step, zero for a stationary scene, or None."""
        if same_stationary_scene(before, after, self.px_tile):
            return (0, 0)
        if before.shape != after.shape:
            return None
        estimate = estimate_consensus_shift(before, after, self.px_tile)
        if estimate is None or estimate[1] < .35:
            return None
        delta = tuple(-value / self.px_tile for value in estimate[0])
        step = tuple(round(value) for value in delta)
        if max(map(abs, step)) != 1 or any(abs(value - tile) > .18 for value, tile in zip(delta, step)):
            return None
        return step

    def recording_displacement(self, before, after):
        """Check two independent estimates before running the optical-flow fallback."""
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
        try:
            d=json.load(open(self.path,encoding="utf8"));self.roi=d.get("roi");self.px_tile=d.get("pixels_per_sqm");self.pos=[0,0]
            self.restore_minimap_profile(d)
        except:pass
    def save_profile(self):
        try:
            profile = self.route_profile() or {"roi": self.roi, "pixels_per_sqm": self.px_tile}
            with open(self.path, "w", encoding="utf8") as stream:
                json.dump(profile, stream, indent=2)
        except:pass
    def close(self):
        self.win.withdraw()
