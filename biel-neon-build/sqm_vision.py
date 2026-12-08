import os, json, time, threading, tkinter as tk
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

def estimate_grid_shift(previous,current,tile):
    """Compare overlapping terrain patches at grid-aligned offsets.
    Reject ambiguous repeated terrain and require independent patch agreement."""
    h,w=current.shape
    if previous.shape!=current.shape or tile<4:return None
    step=int(round(tile))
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
    return tuple(np.median([v[:2] for v in best],axis=0)),float(np.median([v[4] for v in best]))

def same_stationary_scene(previous,current,tile):
    if previous is None or previous.shape!=current.shape:return False
    if min(previous.std(),current.std())<8:return False
    if np.array_equal(previous,current):return True
    similarity=float(cv2.matchTemplate(current,previous,cv2.TM_CCOEFF_NORMED)[0,0])
    if not np.isfinite(similarity) or similarity<.97:return False
    motion=estimate_scene_shift(previous,current,tile)
    if motion is None:motion=estimate_feature_shift(previous,current,tile)
    if motion is None:motion=estimate_grid_shift(previous,current,tile)
    return bool(motion is not None and motion[1]>=.35 and max(map(abs,motion[0]))<=tile*.08)

class SQMTracker:
    """Relative visual odometry: screen-scene translation calibrated against one SQM."""
    def __init__(self, root, target, on_position=None, can_reconfigure=None):
        self.can_reconfigure=can_reconfigure or (lambda: True); self.requires_relocation=False; self.background=False; self.on_position=on_position; self.valid=False; self.root=root; self.target=target; self.win=tk.Toplevel(root)
        self.win.title("Biel Hazzard • Leitura visual SQM"); self.win.geometry("560x450")
        self.stop=threading.Event(); self.thread=None; self.roi=None; self.px_tile=None
        self.pos=[0,0]; self.last=None; self.lasttime=0; self.frame_change=0; self.frame_time=0; self.latest_frame=None; self.raw_frame=None
        folder=os.path.join(os.getenv("LOCALAPPDATA") or os.path.expanduser("~"),"BielHazzard")
        os.makedirs(folder,exist_ok=True)
        self.path=os.path.join(folder,"sqm_profile.json")
        self.load_profile()
        ttk.Label(self.win,text="LOCALIZAÇÃO RELATIVA POR VISÃO (experimental)",font=("Segoe UI",11,"bold")).pack(pady=10)
        ttk.Label(self.win,text="Selecione somente a área do mapa/jogo, sem barras estáticas.").pack()
        ttk.Button(self.win,text="1 • Selecionar área visual",command=self.select_roi).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="2 • Calibrar escala (mover exatamente 1 SQM)",command=self.calibrate).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Ajustar escala manualmente (px/SQM)",command=self.manual_scale).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Iniciar leitura contínua",command=self.start).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="Parar leitura",command=self.stop_tracking).pack(fill="x",padx=18,pady=5)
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
            if self.thread and self.thread.is_alive():raise RuntimeError('Pare a leitura antes de alterar a área.')
            self.target.activate();time.sleep(.3)
            im=self.screen(); cv2.namedWindow("Selecione viewport do jogo — ENTER confirma",cv2.WINDOW_NORMAL)
            r=cv2.selectROI("Selecione viewport do jogo — ENTER confirma",im,False,False);cv2.destroyAllWindows()
            x,y,w,h=map(int,r)
            if w<80 or h<80:return
            self.roi=[x,y,w,h];self.px_tile=None;self.last=None;self.valid=False;self.save_profile()
            self.status.set(f"Área visual selecionada {w}×{h}. Agora calibre 1 SQM.")
        except Exception as e:messagebox.showerror("ROI",str(e),parent=self.win)
    def calibrate(self):
        if not self.can_reconfigure():return
        try:
            if self.thread and self.thread.is_alive():raise RuntimeError('Pare a leitura antes de calibrar.')
            if not self.roi:raise RuntimeError("Selecione a área visual primeiro.")
            messagebox.showinfo("Calibrar","Deixe o personagem parado e confirme. Depois mova manualmente EXATAMENTE um SQM em linha reta durante os próximos quatro segundos e aguarde a captura.",parent=self.win)
            self.target.activate();time.sleep(.3);a=self.crop();time.sleep(4.0);b=self.crop()
            shift,response=cv2.phaseCorrelate(np.float32(a),np.float32(b))
            guess=self.px_tile or 54.7
            candidates=[estimate_scene_shift(a,b,guess),estimate_feature_shift(a,b,guess),estimate_grid_shift(a,b,guess)]
            if np.isfinite(response) and response>=.25 and np.all(np.isfinite(shift)):candidates.append((shift,response))
            candidates=[(s,r) for item in candidates if item is not None for s,r in [item] if np.all(np.isfinite(s)) and r>=.25 and 4<=max(map(abs,s))<=300 and min(map(abs,s))<=max(2,max(map(abs,s))*.12)]
            if not candidates:raise RuntimeError("Movimento visual inconclusivo. Mova um SQM em linha reta ou use a escala manual.")
            best=max(([v for v in candidates if np.linalg.norm(np.subtract(v[0],u[0]))<=max(2,np.linalg.norm(u[0])*.08)] for u in candidates),key=len)
            if len(best)<2:raise RuntimeError("Métodos de calibração não concordam. Repita o movimento ou use a escala manual.")
            shift=np.median([v[0] for v in best],axis=0)
            response=float(np.median([v[1] for v in best]))
            dist=float(max(map(abs,shift)))
            self.px_tile=dist;self.last=b;self.save_profile()
            self.status.set(f"Calibrado: {dist:.1f}px/SQM (correlação {response:.2f}). Leitura relativa pronta.")
        except Exception as e:messagebox.showerror("Calibração SQM",str(e),parent=self.win)
    def manual_scale(self):
        if not self.can_reconfigure():return
        if self.thread and self.thread.is_alive():
            self.status.set("Pare a leitura antes de ajustar a escala.");return
        if not self.roi:
            self.status.set("Selecione a área visual primeiro.");return
        value=simpledialog.askfloat("Escala SQM","Pixels por SQM medidos na mesma resolução e área visual:",initialvalue=self.px_tile or 54.7,minvalue=4,maxvalue=300,parent=self.win)
        if value is None or not np.isfinite(value):return
        self.px_tile=float(value);self.valid=False;self.latest_frame=None;self.raw_frame=None
        self.save_profile()
        self.status.set(f"Escala manual: {value:.1f}px/SQM. Confirme com um movimento de teste.")
    def recent_scene(self,max_age=.9):
        sample=self.raw_frame
        if sample is None or self.stop.is_set() or time.monotonic()-sample[0]>max_age:return None
        return sample[1]
    def recent_frame(self,max_age=.9):
        sample=self.latest_frame
        if self.stop.is_set() or not self.valid or sample is None or time.monotonic()-sample[0]>max_age:return None
        return sample[1]
    def start(self, confirmed=False):
        if not self.roi or not self.px_tile:messagebox.showwarning("SQM","Faça seleção da área e calibração de 1 SQM.",parent=self.win);return
        if self.thread and self.thread.is_alive():return
        if self.requires_relocation and not confirmed:
            self.status.set('Localização anterior perdida. Use Localizar ou zere a origem para uma rota nova.');return
        if not confirmed and not self.background:
            self.win.withdraw()
        if not self.background:
            try:
                self.target.activate();time.sleep(.4)
                if not self.target.isActive:raise RuntimeError('Ative a janela do jogo antes de iniciar.')
            except Exception as e:
                self.win.deiconify();self.status.set(str(e));return
        self.latest_frame=None;self.raw_frame=None;self.valid=False
        try:self.last=self.crop()
        except Exception as e:
            self.status.set('Falha na captura inicial: '+str(e));self.win.deiconify();return
        self.latest_frame=(time.monotonic(),self.last);self.raw_frame=self.latest_frame
        self.stop.clear();self.valid=True;self.requires_relocation=True
        self.status.set(f'Leitura ativa: SQM {tuple(self.pos)} — aguardando deslocamento visual.')
        self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()
    def loop(self):
        focus_paused=False
        uncertain=0
        uncertain_since=None
        recovery_streak=0
        previous_capture=None
        self.recovery_candidate=None
        while not self.stop.wait(.08):
            try:
                if not self.background and not self.target.isActive:
                    self.raw_frame=None;self.latest_frame=None
                    if not focus_paused:
                        focus_paused=True
                        self.root.after(0,lambda p=tuple(self.pos):self.status.set(f'SQM {p}: aguardando foco do jogo; não mova o personagem.'))
                    continue
                now=self.crop()
                if focus_paused:
                    focus_paused=False
                    if not same_stationary_scene(self.last,now,self.px_tile):
                        self.valid=False
                        self.root.after(0,lambda:self.status.set('Cena mudou durante a pausa; confirme a localização.'))
                    else:
                        self.root.after(0,lambda:self.status.set('Foco recuperado; cena confirmada.'))
                self.frame_time=time.monotonic()
                self.raw_frame=(self.frame_time,now)
                if previous_capture is not None and not np.array_equal(previous_capture,now):self.frame_change+=1
                previous_capture=now
                if not self.valid:
                    # Only recover the retained anchor, never infer a path across missing frames.
                    same=False
                    if self.last is not None and self.last.shape==now.shape:
                        if np.array_equal(self.last,now):
                            same=True
                        elif self.last.std()>=8 and now.std()>=8:
                            similarity=float(cv2.matchTemplate(now,self.last,cv2.TM_CCOEFF_NORMED)[0,0])
                            motion=estimate_scene_shift(self.last,now,self.px_tile)
                            if motion is None:motion=estimate_feature_shift(self.last,now,self.px_tile)
                            if motion is None:motion=estimate_grid_shift(self.last,now,self.px_tile)
                            if motion is not None:
                                delta,confidence=motion
                                same=bool(np.isfinite(similarity) and similarity>=.97 and confidence>=.35 and max(abs(delta[0]),abs(delta[1]))<=self.px_tile*.08)
                    candidate=self.recovery_candidate
                    if not same and candidate is not None and candidate[0]==tuple(self.pos) and candidate[1].shape==now.shape:
                        ref=candidate[1]
                        if min(ref.std(),now.std())>=8:
                            similarity=float(cv2.matchTemplate(now,ref,cv2.TM_CCOEFF_NORMED)[0,0])
                            same=bool(np.isfinite(similarity) and similarity>=.98)
                    recovery_streak=recovery_streak+1 if same else 0
                    if recovery_streak<3:continue
                    self.last=now;self.recovery_candidate=None
                    self.valid=True;uncertain=0;uncertain_since=None;recovery_streak=0
                    self.root.after(0,lambda p=tuple(self.pos):self.status.set(f'SQM {p}: referência anterior recuperada.'))
                if np.array_equal(self.last,now):
                    was_uncertain=uncertain>0
                    uncertain=0;uncertain_since=None;self.latest_frame=(self.frame_time,now)
                    if was_uncertain:self.root.after(0,lambda p=tuple(self.pos):self.status.set(f'SQM {p}: referência confirmada; leitura ativa.'))
                    continue
                estimate=estimate_scene_shift(self.last,now,self.px_tile)
                if estimate is None:
                    estimate=estimate_feature_shift(self.last,now,self.px_tile)
                if estimate is None:
                    estimate=estimate_grid_shift(self.last,now,self.px_tile)
                if estimate is None:
                    uncertain+=1;self.latest_frame=None
                    if uncertain_since is None:uncertain_since=time.monotonic()
                    if time.monotonic()-uncertain_since>=4:self.valid=False
                    p=tuple(self.pos)
                    self.root.after(0,lambda p=p,n=uncertain:self.status.set(f'SQM {p}: regiões discordam ({n}); aguardando confirmação.'))
                    continue
                uncertain=0;uncertain_since=None
                shift,response=estimate
                if not self.valid:continue
                if not np.isfinite(response) or response<.10:
                    self.valid=False
                    self.root.after(0,lambda response=response:self.status.set(f"Baixa confiança visual ({response:.2f}); posição congelada, não inventando SQM."))
                    continue
                # Invert scene motion: camera follows avatar, scene translates oppositely.
                dx=-shift[0]/self.px_tile;dy=-shift[1]/self.px_tile
                sx=int(round(dx));sy=int(round(dy))
                if max(abs(dx),abs(dy))>1.65:
                    alternative=estimate_grid_shift(self.last,now,self.px_tile)
                    if alternative is not None:
                        alt_shift,alt_response=alternative
                        ax,ay=-alt_shift[0]/self.px_tile,-alt_shift[1]/self.px_tile
                        if max(abs(ax),abs(ay))<=1.18 and max(abs(ax-round(ax)),abs(ay-round(ay)))<=.18:
                            shift,response=alt_shift,alt_response
                            dx,dy=ax,ay
                            sx,sy=int(round(dx)),int(round(dy))
                if max(abs(dx),abs(dy))>1.65:
                    self.valid=False;self.latest_frame=None
                    self.root.after(0,lambda p=tuple(self.pos),x=dx,y=dy:self.status.set(f'SQM {p}: salto visual {x:.2f},{y:.2f}; localização inválida.'))
                    continue
                if max(abs(sx),abs(sy))>1 or abs(dx-sx)>.18 or abs(dy-sy)>.18:
                    self.latest_frame=None
                    self.root.after(0,lambda p=tuple(self.pos),x=dx,y=dy:self.status.set(f'SQM {p}: deslocamento parcial {x:.2f},{y:.2f}; aguardando estabilização.'))
                    continue
                if abs(sx)+abs(sy)>0:
                    self.last=now
                    old=tuple(self.pos)
                    self.pos[0]+=sx;self.pos[1]+=sy
                    self.latest_frame=(self.frame_time,now)
                    if self.valid and self.on_position:
                        new=tuple(self.pos)
                        self.root.after(0,lambda a=old,b=new:self.on_position(a,b))
                self.latest_frame=(self.frame_time,now)
                p=tuple(self.pos);self.root.after(0,lambda p=p,r=response,s=shift:self.status.set(f"SQM relativo estimado: {p} • confiança {r:.2f} • fluxo {s[0]:.1f},{s[1]:.1f}px"))
            except Exception as e:
                self.raw_frame=None;self.latest_frame=None;self.valid=False
                self.root.after(0,lambda e=str(e):self.status.set("Leitura pausada por erro: "+e))
    def reset(self):
        if not self.can_reconfigure():return
        self.requires_relocation=False;self.valid=False;self.stop.set();self.pos=[0,0];self.save_profile();self.status.set("Origem relativa redefinida para (0,0).")
    def stop_tracking(self):self.valid=False;self.stop.set();self.status.set("Leitura visual parada.")
    def load_profile(self):
        try:
            d=json.load(open(self.path,encoding="utf8"));self.roi=d.get("roi");self.px_tile=d.get("pixels_per_sqm");self.pos=[0,0]
        except:pass
    def save_profile(self):
        try:json.dump({"roi":self.roi,"pixels_per_sqm":self.px_tile,"relative_position":self.pos,"updated":time.time()},open(self.path,"w",encoding="utf8"),indent=2)
        except:pass
    def close(self):
        if not self.can_reconfigure():
            self.win.withdraw();return
        self.valid=False;self.stop.set();self.win.destroy()
