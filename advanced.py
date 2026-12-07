import os, time, threading, heapq
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import cv2
import numpy as np
import mss
from pynput.keyboard import Key

class AdvancedPanel:
    """Configurable template matching and A* route planning on a user-marked grid."""
    def __init__(self, app):
        self.app=app
        self.win=tk.Toplevel(app.root); self.win.title("PokeCave — Visão e navegação A*")
        self.win.geometry("900x720")
        self.templates=os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
        os.makedirs(self.templates,exist_ok=True)
        self.stopwatch=threading.Event(); self.watch_thread=None
        self.threshold=tk.DoubleVar(value=.82); self.template=tk.StringVar()
        self.auto_action=tk.StringVar(value="Somente avisar")
        self.status=tk.StringVar(value="Capture um recorte visual estável (ícone, personagem ou diálogo).")
        top=ttk.LabelFrame(self.win,text="Reconhecimento visual (OpenCV template matching)")
        top.pack(fill="x",padx=10,pady=8)
        ttk.Button(top,text="Capturar tela da janela",command=self.capture_template).grid(row=0,column=0,padx=5,pady=6)
        ttk.Label(top,text="Modelo").grid(row=0,column=1)
        self.combo=ttk.Combobox(top,textvariable=self.template,state="readonly",width=28)
        self.combo.grid(row=0,column=2,padx=4); self.refresh_templates()
        ttk.Button(top,text="Atualizar",command=self.refresh_templates).grid(row=0,column=3,padx=4)
        ttk.Label(top,text="Confiança").grid(row=1,column=0)
        ttk.Scale(top,from_=.55,to=.98,variable=self.threshold).grid(row=1,column=1,columnspan=2,sticky="ew")
        ttk.Label(top,text="Ao detectar").grid(row=1,column=3)
        ttk.Combobox(top,textvariable=self.auto_action,state="readonly",values=["Somente avisar","Parar rota","Pressionar Enter","Clique no centro detectado"],width=28).grid(row=1,column=4,padx=4)
        ttk.Button(top,text="Testar detecção",command=self.detect_once).grid(row=2,column=0,padx=5,pady=6)
        ttk.Button(top,text="Iniciar monitoramento",command=self.start_watch).grid(row=2,column=1,padx=5)
        ttk.Button(top,text="Parar monitoramento",command=self.stop_watch).grid(row=2,column=2,padx=5)
        ttk.Label(top,text="A detecção usa uma imagem-modelo; evite animações e mudanças de escala.").grid(row=3,column=0,columnspan=5,pady=4)
        mapf=ttk.LabelFrame(self.win,text="Planejador A* em grade marcada pelo usuário")
        mapf.pack(fill="both",expand=True,padx=10,pady=8)
        ttk.Label(mapf,text="Clique nas células para alternar bloqueio. Defina início/fim e calcule; a grade é manual, não inferida automaticamente.").pack(pady=4)
        controls=ttk.Frame(mapf);controls.pack()
        self.mode=tk.StringVar(value="block")
        for label,val in [("Bloquear/desbloquear","block"),("Definir início","start"),("Definir destino","goal")]:
            ttk.Radiobutton(controls,text=label,value=val,variable=self.mode).pack(side="left",padx=5)
        ttk.Button(controls,text="Calcular caminho",command=self.solve).pack(side="left",padx=8)
        ttk.Button(controls,text="Limpar obstáculos",command=self.clear_grid).pack(side="left",padx=4)
        self.cols=24;self.rows=15;self.cell=24;self.blocked=set();self.start=(1,1);self.goal=(22,13);self.path=[]
        self.canvas=tk.Canvas(mapf,width=self.cols*self.cell,height=self.rows*self.cell,bg="#20242a")
        self.canvas.pack(pady=5);self.canvas.bind("<Button-1>",self.grid_click);self.draw_grid()
        bottom=ttk.Frame(mapf);bottom.pack(fill="x")
        ttk.Label(bottom,text="Duração estimada por tile (s)").pack(side="left",padx=4)
        self.tile_time=tk.DoubleVar(value=.18);ttk.Spinbox(bottom,from_=.05,to=2,increment=.01,width=8,textvariable=self.tile_time).pack(side="left")
        ttk.Button(bottom,text="Adicionar caminho à rota macro",command=self.append_path).pack(side="left",padx=8)
        ttk.Label(self.win,textvariable=self.status,wraplength=860).pack(pady=6)
        ttk.Label(self.win,text="Nota: grade A* é uma ferramenta de planejamento. Calibre tiles/tempo no seu mapa; não detecta paredes sozinho.").pack(pady=4)
    def target_rect(self):
        r=self.app.rect()
        if not r: raise RuntimeError("Selecione e vincule primeiro a janela do jogo.")
        x,y,w,h=r
        if w<80 or h<80: raise RuntimeError("Dimensões inválidas da janela-alvo.")
        return {"left":x,"top":y,"width":w,"height":h}
    def screenshot(self):
        with mss.mss() as sct:
            shot=np.array(sct.grab(self.target_rect()))
        return cv2.cvtColor(shot,cv2.COLOR_BGRA2BGR)
    def capture_template(self):
        try:
            img=self.screenshot()
            cv2.namedWindow("Selecione o modelo visual — ENTER confirma / ESC cancela",cv2.WINDOW_NORMAL)
            roi=cv2.selectROI("Selecione o modelo visual — ENTER confirma / ESC cancela",img,showCrosshair=True,fromCenter=False)
            cv2.destroyAllWindows()
            x,y,w,h=map(int,roi)
            if w<8 or h<8:return
            name=simpledialog.askstring("Nome do modelo","Nome curto (ex.: erro_conexao):",parent=self.win)
            if not name:return
            safe="".join(c for c in name if c.isalnum() or c in "_-")[:48]
            if not safe:return
            path=os.path.join(self.templates,safe+".png")
            cv2.imwrite(path,img[y:y+h,x:x+w]);self.refresh_templates();self.template.set(safe+".png")
            self.status.set("Modelo salvo: "+safe+".png")
        except Exception as e:messagebox.showerror("Captura",str(e),parent=self.win)
    def refresh_templates(self):
        try: names=sorted(n for n in os.listdir(self.templates) if n.lower().endswith((".png",".jpg",".bmp")))
        except: names=[]
        self.combo["values"]=names
        if names and self.template.get() not in names:self.template.set(names[0])
    def match(self):
        name=self.template.get()
        if not name:raise RuntimeError("Capture ou selecione um modelo visual.")
        model=cv2.imread(os.path.join(self.templates,name),cv2.IMREAD_COLOR)
        if model is None:raise RuntimeError("Modelo não pôde ser lido.")
        screen=self.screenshot()
        if model.shape[0]>screen.shape[0] or model.shape[1]>screen.shape[1]:raise RuntimeError("Modelo maior que a janela atual.")
        res=cv2.matchTemplate(screen,model,cv2.TM_CCOEFF_NORMED)
        _,score,_,loc=cv2.minMaxLoc(res)
        return score,loc,(model.shape[1],model.shape[0])
    def detect_once(self):
        try:
            score,loc,size=self.match();hit=score>=self.threshold.get()
            self.status.set(f"{'DETECTADO' if hit else 'Não detectado'} — confiança {score:.3f}, limiar {self.threshold.get():.2f}, posição {loc}")
            if hit:self.apply_action(loc,size)
        except Exception as e:messagebox.showerror("Detecção",str(e),parent=self.win)
    def apply_action(self,loc,size):
        action=self.auto_action.get()
        if action=="Parar rota":self.app.stop_play()
        elif action=="Pressionar Enter":self.app.kctl.press(Key.enter);self.app.kctl.release(Key.enter)
        elif action=="Clique no centro detectado":
            r=self.target_rect();self.app.mctl.position=(r["left"]+loc[0]+size[0]//2,r["top"]+loc[1]+size[1]//2);self.app.mctl.click()
    def start_watch(self):
        if self.watch_thread and self.watch_thread.is_alive():return
        self.stopwatch.clear()
        self.watch_thread=threading.Thread(target=self.watch_loop,daemon=True);self.watch_thread.start()
        self.status.set("Monitoramento visual ativo (polling ~3 Hz).")
    def stop_watch(self):self.stopwatch.set();self.status.set("Monitoramento parado.")
    def watch_loop(self):
        latched=False
        while not self.stopwatch.wait(.33):
            try:
                score,loc,size=self.match()
                if score>=self.threshold.get() and not latched:
                    latched=True
                    self.apply_action(loc,size)
                    self.app.ui(lambda:self.status.set(f"Modelo detectado ({score:.3f}) em {loc}; ação: {self.auto_action.get()}"))
                elif score<self.threshold.get()*.92:
                    latched=False
            except Exception as e:self.app.ui(lambda:self.status.set("Monitoramento: "+str(e)))
    def draw_grid(self):
        self.canvas.delete("all")
        for y in range(self.rows):
            for x in range(self.cols):
                cell=(x,y);x0=x*self.cell;y0=y*self.cell
                color="#555b63" if cell in self.blocked else "#343a40"
                if cell==self.start:color="#27864b"
                if cell==self.goal:color="#b53b3b"
                if cell in self.path:color="#2878bd"
                self.canvas.create_rectangle(x0,y0,x0+self.cell,y0+self.cell,fill=color,outline="#707780")
        self.canvas.create_text(5,5,anchor="nw",fill="white",text="S=início  G=destino  azul=caminho")
    def grid_click(self,event):
        x=min(self.cols-1,event.x//self.cell);y=min(self.rows-1,event.y//self.cell);p=(x,y);mode=self.mode.get()
        if mode=="start":self.start=p;self.blocked.discard(p)
        elif mode=="goal":self.goal=p;self.blocked.discard(p)
        elif p not in (self.start,self.goal):
            if p in self.blocked:self.blocked.remove(p)
            else:self.blocked.add(p)
        self.path=[];self.draw_grid()
    def clear_grid(self):self.blocked.clear();self.path=[];self.draw_grid()
    def solve(self):
        start,goal=self.start,self.goal
        if start in self.blocked or goal in self.blocked:messagebox.showwarning("A*","Início/destino bloqueado.",parent=self.win);return
        openq=[(0,start)];came={};g={start:0};closed=set()
        while openq:
            _,cur=heapq.heappop(openq)
            if cur==goal:break
            if cur in closed:continue
            closed.add(cur)
            for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                nxt=(cur[0]+dx,cur[1]+dy)
                if not(0<=nxt[0]<self.cols and 0<=nxt[1]<self.rows) or nxt in self.blocked:continue
                ng=g[cur]+1
                if ng<g.get(nxt,10**9):
                    came[nxt]=cur;g[nxt]=ng;heapq.heappush(openq,(ng+abs(goal[0]-nxt[0])+abs(goal[1]-nxt[1]),nxt))
        if goal not in came and goal!=start:self.path=[];self.draw_grid();self.status.set("Sem caminho livre entre os pontos.");return
        p=goal;path=[p]
        while p!=start:p=came[p];path.append(p)
        self.path=list(reversed(path));self.draw_grid();self.status.set(f"Caminho A*: {len(self.path)-1} tiles.")
    def append_path(self):
        if len(self.path)<2:self.solve()
        if len(self.path)<2:return
        try:dur=max(.05,float(self.tile_time.get()))
        except:dur=.18
        for a,b in zip(self.path,self.path[1:]):
            dx=b[0]-a[0];dy=b[1]-a[1]
            key="right" if dx>0 else "left" if dx<0 else "down" if dy>0 else "up"
            self.app.events.append({"type":"hold","key":key,"seconds":dur,"dt":0,"planner":"astar"})
        self.app.refresh();self.status.set(f"Adicionados {len(self.path)-1} passos à macro. Ajuste duração conforme velocidade do personagem.")
