import os, json, time, threading, tkinter as tk
from tkinter import ttk, messagebox
import cv2, numpy as np, pyautogui

class SQMTracker:
    """Relative visual odometry: screen-scene translation calibrated against one SQM."""
    def __init__(self, root, target, on_position=None):
        self.background=False; self.on_position=on_position; self.valid=False; self.root=root; self.target=target; self.win=tk.Toplevel(root)
        self.win.title("Biel Hazzard • Leitura visual SQM"); self.win.geometry("560x390")
        self.stop=threading.Event(); self.thread=None; self.roi=None; self.px_tile=None
        self.pos=[0,0]; self.last=None; self.lasttime=0; self.frame_change=0; self.frame_time=0; self.latest_frame=None
        folder=os.path.join(os.getenv("LOCALAPPDATA") or os.path.expanduser("~"),"BielHazzard")
        os.makedirs(folder,exist_ok=True)
        self.path=os.path.join(folder,"sqm_profile.json")
        self.load_profile()
        ttk.Label(self.win,text="LOCALIZAÇÃO RELATIVA POR VISÃO (experimental)",font=("Segoe UI",11,"bold")).pack(pady=10)
        ttk.Label(self.win,text="Selecione somente a área do mapa/jogo, sem barras estáticas.").pack()
        ttk.Button(self.win,text="1 • Selecionar área visual",command=self.select_roi).pack(fill="x",padx=18,pady=5)
        ttk.Button(self.win,text="2 • Calibrar escala (mover exatamente 1 SQM)",command=self.calibrate).pack(fill="x",padx=18,pady=5)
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
        try:
            im=self.screen(); cv2.namedWindow("Selecione viewport do jogo — ENTER confirma",cv2.WINDOW_NORMAL)
            r=cv2.selectROI("Selecione viewport do jogo — ENTER confirma",im,False,False);cv2.destroyAllWindows()
            x,y,w,h=map(int,r)
            if w<80 or h<80:return
            self.roi=[x,y,w,h];self.last=self.crop();self.save_profile()
            self.status.set(f"Área visual selecionada {w}×{h}. Agora calibre 1 SQM.")
        except Exception as e:messagebox.showerror("ROI",str(e),parent=self.win)
    def calibrate(self):
        try:
            if not self.roi:raise RuntimeError("Selecione a área visual primeiro.")
            messagebox.showinfo("Calibrar","Deixe o personagem parado e confirme. Depois mova manualmente EXATAMENTE um SQM em linha reta durante os próximos quatro segundos e aguarde a captura.",parent=self.win)
            self.target.activate();time.sleep(.3);a=self.crop();time.sleep(4.0);b=self.crop()
            shift,response=cv2.phaseCorrelate(np.float32(a),np.float32(b))
            dist=float(np.hypot(*shift))
            if response<.12 or dist<2:raise RuntimeError(f"Movimento visual inconclusivo (resposta {response:.2f}, deslocamento {dist:.1f}px). Tente área com textura.")
            self.px_tile=dist;self.last=b;self.save_profile()
            self.status.set(f"Calibrado: {dist:.1f}px/SQM (correlação {response:.2f}). Leitura relativa pronta.")
        except Exception as e:messagebox.showerror("Calibração SQM",str(e),parent=self.win)
    def recent_frame(self,max_age=.9):
        sample=self.latest_frame
        if not self.valid or sample is None or time.monotonic()-sample[0]>max_age:return None
        return sample[1]
    def start(self):
        if not self.roi or not self.px_tile:messagebox.showwarning("SQM","Faça seleção da área e calibração de 1 SQM.",parent=self.win);return
        if self.thread and self.thread.is_alive():return
        self.latest_frame=None;self.valid=False;self.last=self.crop();self.stop.clear();self.valid=True;self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()
        self.status.set("Leitura ativa. Coordenadas relativas — aguardando deslocamento visual.")
    def loop(self):
        while not self.stop.wait(.45):
            try:
                now=self.crop()
                self.frame_time=time.monotonic()
                if np.array_equal(self.last,now):
                    self.latest_frame=(self.frame_time,now)
                    continue
                self.frame_change+=1
                shift,response=cv2.phaseCorrelate(np.float32(self.last),np.float32(now))
                self.last=now
                if not self.valid:continue
                if not np.isfinite(response) or response<.10:
                    self.valid=False
                    self.root.after(0,lambda:self.status.set(f"Baixa confiança visual ({response:.2f}); posição congelada, não inventando SQM."))
                    continue
                # Invert scene motion: camera follows avatar, scene translates oppositely.
                dx=-shift[0]/self.px_tile;dy=-shift[1]/self.px_tile
                sx=int(round(dx));sy=int(round(dy))
                if abs(sx)+abs(sy)>0 and abs(dx-sx)<.42 and abs(dy-sy)<.42:
                    old=tuple(self.pos)
                    self.pos[0]+=sx;self.pos[1]+=sy
                    if self.valid and self.on_position:
                        new=tuple(self.pos)
                        self.root.after(0,lambda a=old,b=new:self.on_position(a,b))
                self.latest_frame=(self.frame_time,now)
                p=tuple(self.pos);self.root.after(0,lambda p=p,r=response,s=shift:self.status.set(f"SQM relativo estimado: {p} • confiança {r:.2f} • fluxo {s[0]:.1f},{s[1]:.1f}px"))
            except Exception as e:
                self.valid=False
                self.root.after(0,lambda e=str(e):self.status.set("Leitura pausada por erro: "+e))
    def reset(self):self.valid=False;self.stop.set();self.pos=[0,0];self.save_profile();self.status.set("Origem relativa redefinida para (0,0).")
    def stop_tracking(self):self.valid=False;self.stop.set();self.status.set("Leitura visual parada.")
    def load_profile(self):
        try:
            d=json.load(open(self.path,encoding="utf8"));self.roi=d.get("roi");self.px_tile=d.get("pixels_per_sqm");self.pos=[0,0]
        except:pass
    def save_profile(self):
        try:json.dump({"roi":self.roi,"pixels_per_sqm":self.px_tile,"relative_position":self.pos,"updated":time.time()},open(self.path,"w",encoding="utf8"),indent=2)
        except:pass
    def close(self):self.valid=False;self.stop.set();self.win.destroy()
