import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import json, time, threading, os
from pynput import keyboard, mouse
from pynput.keyboard import Controller as KeyController, Key
from pynput.mouse import Controller as MouseController, Button
import pygetwindow as gw
try:
    import win32gui
except Exception:
    win32gui = None

APP="Biel Hazzard"
VERSION="5.1"
SPECIAL={"space":Key.space,"enter":Key.enter,"tab":Key.tab,"esc":Key.esc,"shift":Key.shift,
"ctrl":Key.ctrl,"alt":Key.alt,"left":Key.left,"right":Key.right,"up":Key.up,"down":Key.down,
"backspace":Key.backspace,"delete":Key.delete,"home":Key.home,"end":Key.end}
RESERVED={Key.f8,Key.f9,Key.f10,Key.f12}

class CaveApp:
 def __init__(self,root):
  self.root=root;root.title(f"{APP}");root.geometry("1360x900");root.minsize(1120,760)
  root.configure(bg="#06111f")
  style=ttk.Style(root)
  try: style.theme_use("clam")
  except Exception: pass
  style.configure(".",background="#071727",foreground="#d8efff",font=("Bahnschrift",10))
  style.configure("TFrame",background="#071727")
  style.configure("TLabelframe",background="#071727",foreground="#00c8ff",bordercolor="#087ba8")
  style.configure("TLabelframe.Label",background="#071727",foreground="#00c8ff",font=("Bahnschrift",10,"bold"))
  style.configure("TLabel",background="#071727",foreground="#d8efff")
  style.configure("TButton",background="#102d47",foreground="#e8f8ff",bordercolor="#00a9e8",font=("Bahnschrift",10,"bold"),padding=5)
  style.map("TButton",background=[("active","#14527a")],foreground=[("active","#ffffff")])
  style.configure("TEntry",fieldbackground="#06111f",foreground="#e8f8ff")
  style.configure("TSpinbox",fieldbackground="#06111f",foreground="#e8f8ff")
  style.configure("TCombobox",fieldbackground="#06111f",foreground="#e8f8ff")
  self.bg_image=None
  try:
   bg_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "biel_hazzard_bg.png")
   if os.path.isfile(bg_path):
    self.bg_image=tk.PhotoImage(file=bg_path)
    if self.bg_image.width()>1000 or self.bg_image.height()>750:self.bg_image=self.bg_image.subsample(2,2)
    self.bg_label=tk.Label(root,image=self.bg_image,borderwidth=0,highlightthickness=0)
    self.bg_label.place(relx=.5,rely=.5,anchor="center")
    self.bg_label.lower()
  except Exception: self.bg_image=None
  self.events=[];self.recording=False;self.playing=False;self.last=0;self.stop_event=threading.Event()
  self.kctl=KeyController();self.mctl=MouseController();self.lock=threading.RLock()
  self.repeat=tk.IntVar(value=0);self.speed=tk.DoubleVar(value=1.0);self.safe=tk.BooleanVar(value=True)
  self.posfile=tk.StringVar(value=os.path.join(os.getcwd(),'pokecave_position.json'));self.posstatus=tk.StringVar(value='Coordenadas: arquivo não configurado')
  self.target=tk.StringVar(value="(Nenhuma janela selecionada — modo global)")
  self.windows=[];self.status=tk.StringVar(value="Pronto. Selecione a janela do OTCv8 e atualize a lista.")
  self._build();self.refresh_windows()
  self.hot=keyboard.Listener(on_press=self.hotkey);self.hot.start();root.protocol("WM_DELETE_WINDOW",self.close)
 def _build(self):
  # Redesigned three-panel neon interface, with real controls (not a static mockup).
  self.root.geometry("1360x900");self.root.minsize(1120,760)
  style=ttk.Style(self.root)
  style.configure("Hero.TLabel",background="#06101f",foreground="#35cfff",font=("Bahnschrift",26,"bold"))
  style.configure("Sub.TLabel",background="#06101f",foreground="#8ceaff",font=("Bahnschrift",10))
  style.configure("Neon.TLabelframe",background="#06101f",foreground="#25cfff",bordercolor="#078bd2",relief="solid")
  style.configure("Neon.TLabelframe.Label",background="#06101f",foreground="#32d2ff",font=("Bahnschrift",13,"bold"))
  style.configure("TButton",background="#102b48",foreground="#ecfaff",bordercolor="#14bfff",font=("Bahnschrift",11,"bold"),padding=(10,8))
  style.map("TButton",background=[("active","#14517b"),("pressed","#087cae")],foreground=[("active","white")])
  style.configure("Green.TButton",background="#087c22",foreground="white",font=("Bahnschrift",13,"bold"),padding=(14,10))
  style.configure("Danger.TButton",background="#4b1528",foreground="#ffb5c7")
  style.configure("TFrame",background="#06101f")
  style.configure("TLabel",background="#06101f",foreground="#d8efff",font=("Bahnschrift",10))
  style.configure("TCheckbutton",background="#06101f",foreground="#e7f7ff")
  style.configure("TEntry",fieldbackground="#08182b",foreground="#e8f8ff")
  style.configure("TCombobox",fieldbackground="#08182b",foreground="#e8f8ff")
  self.root.configure(bg="#06101f")
  outer=ttk.Frame(self.root,padding=14);outer.pack(fill="both",expand=True)
  head=ttk.Frame(outer);head.pack(fill="x",pady=(0,12))
  ttk.Label(head,text="BIEL HAZZARD",style="Hero.TLabel").pack()
  ttk.Label(head,text="AUTOMAÇÃO DE ROTAS • OTCv8",style="Sub.TLabel").pack()
  target=ttk.LabelFrame(outer,text="Janela do jogo",style="Neon.TLabelframe",padding=8);target.pack(fill="x",pady=(0,12))
  self.winbox=ttk.Combobox(target,textvariable=self.target,state="readonly")
  self.winbox.pack(side="left",fill="x",expand=True,padx=5)
  ttk.Button(target,text="↻ Atualizar",command=self.refresh_windows).pack(side="left",padx=4)
  ttk.Button(target,text="Selecionar janela",command=self.choose_window).pack(side="left",padx=4)
  panels=ttk.Frame(outer);panels.pack(fill="x")
  panels.columnconfigure(0,weight=1);panels.columnconfigure(1,weight=1);panels.columnconfigure(2,weight=1)
  cfg=ttk.LabelFrame(panels,text="⚙ CONFIGURAÇÕES",style="Neon.TLabelframe",padding=12);cfg.grid(row=0,column=0,sticky="nsew",padx=(0,8))
  ttk.Label(cfg,text="Intervalo entre waypoints (SQMs)").pack(anchor="w",pady=(2,5))
  self.wp_spacing=tk.IntVar(value=5)
  ttk.Spinbox(cfg,from_=1,to=30,width=8,textvariable=self.wp_spacing).pack(anchor="w")
  ttk.Separator(cfg).pack(fill="x",pady=10)
  ttk.Label(cfg,text="Execução da macro").pack(anchor="w")
  row=ttk.Frame(cfg);row.pack(fill="x",pady=5)
  ttk.Label(row,text="Repetições (0 = infinito)").pack(side="left")
  self.repeat=tk.IntVar(value=0);ttk.Spinbox(row,from_=0,to=999999,width=8,textvariable=self.repeat).pack(side="right")
  row=ttk.Frame(cfg);row.pack(fill="x",pady=5)
  ttk.Label(row,text="Velocidade").pack(side="left")
  self.speed=tk.DoubleVar(value=1.0);ttk.Spinbox(row,from_=.2,to=5,increment=.1,width=8,textvariable=self.speed).pack(side="right")
  self.safe=tk.BooleanVar(value=True);ttk.Checkbutton(cfg,text="Pausas de segurança",variable=self.safe).pack(anchor="w",pady=4)
  ttk.Label(cfg,text="Delay entre movimentos (ms)").pack(anchor="w",pady=(8,3))
  self.delay_ui=tk.IntVar(value=50);ttk.Spinbox(cfg,from_=0,to=5000,increment=10,width=8,textvariable=self.delay_ui).pack(anchor="w")
  ctl=ttk.LabelFrame(panels,text="▶ CONTROLE",style="Neon.TLabelframe",padding=12);ctl.grid(row=0,column=1,sticky="nsew",padx=4)
  ttk.Button(ctl,text="▶  Iniciar gravação",style="Green.TButton",command=self.start_record).pack(fill="x",pady=4)
  ttk.Button(ctl,text="■  Parar gravação",command=self.stop_record).pack(fill="x",pady=4)
  ttk.Button(ctl,text="▶  Executar macro",command=self.play).pack(fill="x",pady=4)
  ttk.Button(ctl,text="■  PARAR / EMERGÊNCIA",style="Danger.TButton",command=self.stop_play).pack(fill="x",pady=4)
  ttk.Separator(ctl).pack(fill="x",pady=8)
  ttk.Button(ctl,text="● Gravar percurso real",command=self.start_wp_record).pack(fill="x",pady=3)
  ttk.Button(ctl,text="■ Parar percurso",command=self.stop_wp_record).pack(fill="x",pady=3)
  ttk.Button(ctl,text="⚑  Stand (adicionar posição atual)",command=self.add_stand).pack(fill="x",pady=5)
  ttk.Button(ctl,text="▶ Executar waypoints",command=self.play_waypoints).pack(fill="x",pady=3)
  route=ttk.LabelFrame(panels,text="▤ ROTA",style="Neon.TLabelframe",padding=12);route.grid(row=0,column=2,sticky="nsew",padx=(8,0))
  self.wpstatus=tk.StringVar(value="Waypoints: 0")
  ttk.Label(route,textvariable=self.wpstatus,font=("Bahnschrift",12,"bold")).pack(anchor="w",pady=(0,8))
  ttk.Button(route,text="📂 Carregar rota",command=self.load_waypoints).pack(fill="x",pady=4)
  ttk.Button(route,text="▣ Salvar rota",command=self.save_waypoints).pack(fill="x",pady=4)
  ttk.Button(route,text="⌫ Limpar waypoints",command=self.clear_waypoints).pack(fill="x",pady=4)
  self.wplist=tk.Listbox(route,height=8,font=("Consolas",10),bg="#071426",fg="#9beaff",selectbackground="#075f99",highlightbackground="#087ba8",relief="flat")
  self.wplist.pack(fill="both",expand=True,pady=6)
  ttk.Label(route,text="Stand captura a posição atual via bridge JSON.").pack(anchor="w")
  lower=ttk.Frame(outer);lower.pack(fill="both",expand=True,pady=(12,0))
  lower.columnconfigure(0,weight=1);lower.columnconfigure(1,weight=1)
  bridge=ttk.LabelFrame(lower,text="BRIDGE OTCv8 / COORDENADAS",style="Neon.TLabelframe",padding=10);bridge.grid(row=0,column=0,sticky="nsew",padx=(0,8))
  self.posfile=tk.StringVar(value=os.path.join(os.getcwd(),'pokecave_position.json'));self.posstatus=tk.StringVar(value="Bridge: aguardando arquivo de posição")
  ttk.Entry(bridge,textvariable=self.posfile).pack(fill="x",pady=4)
  buttons=ttk.Frame(bridge);buttons.pack(fill="x")
  ttk.Button(buttons,text="Selecionar JSON",command=self.pick_posfile).pack(side="left",padx=3)
  ttk.Button(buttons,text="Ler posição",command=self.read_position).pack(side="left",padx=3)
  ttk.Label(bridge,textvariable=self.posstatus,wraplength=560).pack(anchor="w",pady=5)
  nav=ttk.LabelFrame(lower,text="NAVEGAÇÃO EXPERIMENTAL",style="Neon.TLabelframe",padding=10);nav.grid(row=0,column=1,sticky="nsew",padx=(8,0))
  self.navx=tk.StringVar(value="");self.navy=tk.StringVar(value="");self.navz=tk.StringVar(value="")
  for label,var in [("X",self.navx),("Y",self.navy),("Z",self.navz)]:
   rr=ttk.Frame(nav);rr.pack(fill="x",pady=3);ttk.Label(rr,text=label,width=3).pack(side="left");ttk.Entry(rr,textvariable=var,width=10).pack(side="left")
  rr=ttk.Frame(nav);rr.pack(fill="x",pady=4)
  ttk.Button(rr,text="Ir ao destino",command=self.navigate).pack(side="left",padx=3)
  ttk.Button(rr,text="Parar navegação",command=self.stop_navigation).pack(side="left",padx=3)
  ttk.Label(nav,text="Move um tile por vez; não faz pathfinding nem usa escadas.",wraplength=560).pack(anchor="w",pady=4)
  actions=ttk.LabelFrame(outer,text="MACRO / AÇÕES MANUAIS",style="Neon.TLabelframe",padding=8);actions.pack(fill="x",pady=(12,0))
  self.kind=ttk.Combobox(actions,state="readonly",width=18,values=["Tecla por tempo","Esperar","Clique esquerdo","Clique direito"]);self.kind.current(0);self.kind.pack(side="left",padx=4)
  self.keyvar=tk.StringVar(value="up");ttk.Combobox(actions,textvariable=self.keyvar,width=10,values=["up","down","left","right","w","a","s","d","space","enter"]).pack(side="left",padx=4)
  self.duration=tk.DoubleVar(value=.5);ttk.Spinbox(actions,from_=.05,to=120,increment=.05,width=8,textvariable=self.duration).pack(side="left",padx=4)
  ttk.Button(actions,text="＋ Inserir ação",command=self.add_manual).pack(side="left",padx=4)
  ttk.Button(actions,text="Salvar macro",command=self.save).pack(side="left",padx=4)
  ttk.Button(actions,text="Abrir macro",command=self.load).pack(side="left",padx=4)
  ttk.Button(actions,text="Remover",command=self.remove).pack(side="left",padx=4)
  ttk.Button(actions,text="Limpar",command=self.clear).pack(side="left",padx=4)
  self.list=tk.Listbox(outer,height=5,font=("Consolas",9),bg="#071426",fg="#9beaff",selectbackground="#075f99",highlightbackground="#087ba8",relief="flat")
  self.list.pack(fill="x",pady=5)
  self.status=tk.StringVar(value="Pronto para usar • F8 grava • F9 para • F10 executa • F12 emergência")
  ttk.Label(outer,textvariable=self.status,wraplength=1300,foreground="#57e68a").pack(anchor="w",pady=3)
  self.events=[];self.recording=False;self.playing=False;self.last=0;self.stop_event=threading.Event()
  self.kctl=KeyController();self.mctl=MouseController();self.lock=threading.RLock()
  self.target=tk.StringVar(value="(Nenhuma janela selecionada — modo global)")
  self.windows=[];self.waypoints=[];self.wp_recording=False;self.wp_stop=threading.Event();self.wp_playing=False
  self.nav_running=False;self.nav_stop=threading.Event();self.wp_thread=None
  self.root.after(1000,self.poll_position)
 def pick_posfile(self):
  p=filedialog.askopenfilename(title="Selecione pokecave_position.json",filetypes=[("JSON","*.json"),("Todos","*.*")])
  if p:self.posfile.set(p);self.read_position()
 def read_position(self):
  try:
   p=self.posfile.get().strip()
   with open(p,"r",encoding="utf-8") as f:d=json.load(f)
   x,y,z=int(d["x"]),int(d["y"]),int(d["z"])
   ts=float(d.get("timestamp",0))
   age=max(0,time.time()-ts) if ts else None
   freshness=(" • atualizado há %.1fs"%age) if age is not None else ""
   self.posstatus.set(f"OTCv8 posição: X={x} Y={y} Z={z}{freshness}")
   return d
  except Exception as e:
   self.posstatus.set("Bridge indisponível: "+str(e)[:100])
   return None
 def poll_position(self):
  if os.path.isfile(self.posfile.get().strip()):self.read_position()
  self.root.after(1500,self.poll_position)
 def navigate(self):
  if self.nav_running or self.playing:
   messagebox.showinfo("Navegação","Pare a execução atual antes de navegar.");return
  try:tx,ty,tz=int(self.navx.get()),int(self.navy.get()),int(self.navz.get())
  except:messagebox.showerror("Destino","Informe X, Y e Z inteiros.");return
  p=self.read_position()
  if not p:return
  if int(p.get("z",-999))!=tz:
   messagebox.showwarning("Piso diferente","Navegação automática só funciona no mesmo andar (Z). Não usa escadas/teleportes.");return
  if not self.focus_target():return
  self.nav_stop.clear();self.nav_running=True
  self.status.set(f"Navegando para X={tx} Y={ty} Z={tz} — F12/Parar navegação interrompe.")
  threading.Thread(target=self.nav_worker,args=(tx,ty,tz),daemon=True).start()
 def stop_navigation(self):
  self.nav_stop.set();self.status.set("Parada da navegação solicitada…")
 def nav_worker(self,tx,ty,tz):
  try:
   stalled=0;steps=0
   while not self.nav_stop.is_set() and steps<1500:
    p=self.read_position()
    if not p:raise RuntimeError("Bridge JSON deixou de ser legível.")
    ts=float(p.get("timestamp",0))
    if not ts or time.time()-ts>3:raise RuntimeError("Coordenadas desatualizadas (>3 s).")
    x,y,z=int(p["x"]),int(p["y"]),int(p["z"])
    if z!=tz:raise RuntimeError("Mudou de andar; navegação interrompida por segurança.")
    if x==tx and y==ty:
     self.ui(lambda:self.status.set("Destino alcançado!"));return
    # Move one tile at a time; prefer axis with larger remaining distance.
    dx,dy=tx-x,ty-y
    key=("right" if dx>0 else "left") if abs(dx)>=abs(dy) and dx else ("down" if dy>0 else "up")
    before=(x,y)
    k=self.resolve(key)
    self.kctl.press(k);time.sleep(.06);self.kctl.release(k)
    deadline=time.monotonic()+1.25;changed=False
    while time.monotonic()<deadline and not self.nav_stop.is_set():
     time.sleep(.12);q=self.read_position()
     if q and (int(q.get("x",x)),int(q.get("y",y)))!=before:
      changed=True;break
    steps+=1
    if changed:stalled=0
    else:
     stalled+=1
     if stalled>=3:raise RuntimeError("Não detectei deslocamento após 3 tentativas. Pode haver parede, bloqueio, lag ou tecla de movimento diferente.")
   if self.nav_stop.is_set():self.ui(lambda:self.status.set("Navegação interrompida pelo usuário."))
   else:raise RuntimeError("Limite de 1500 passos atingido; interrompido.")
  except Exception as ex:self.ui(lambda:messagebox.showwarning("Navegação interrompida",str(ex)))
  finally:self.nav_running=False
 def wp_refresh(self):
  self.wplist.delete(0,"end")
  for i,p in enumerate(self.waypoints):
   self.wplist.insert("end",f"{i+1:04d}  X={p['x']} Y={p['y']} Z={p['z']}")
  self.wpstatus.set(f"Waypoints: {len(self.waypoints)}"+(" • GRAVANDO posição real" if self.wp_recording else "")+(" • EXECUTANDO" if self.wp_playing else ""))
 def _fresh_waypoint_position(self):
  p=self.read_position()
  if not p:raise ValueError("Bridge OTCv8 indisponível; configure o JSON.")
  ts=float(p.get("timestamp",0))
  if not ts or time.time()-ts>3:raise ValueError("Coordenadas desatualizadas (>3 s).")
  return {"x":int(p["x"]),"y":int(p["y"]),"z":int(p["z"])}
 def add_stand(self):
  if self.wp_recording or self.wp_playing or self.nav_running:
   messagebox.showinfo("Stand","Pare gravação/execução antes de adicionar um Stand manual.");return
  try:q=self._fresh_waypoint_position()
  except Exception as ex:messagebox.showwarning("Stand",str(ex));return
  if self.waypoints and self.waypoints[-1]==q:
   self.status.set("Stand ignorado: posição igual ao último waypoint.");return
  self.waypoints.append(q);self.wp_refresh()
  self.status.set(f"Stand manual #{len(self.waypoints)} adicionado em X={q['x']} Y={q['y']} Z={q['z']}.")
 def start_wp_record(self):
  if self.wp_recording or self.wp_playing or self.nav_running:return
  try:p=self._fresh_waypoint_position()
  except Exception as ex:messagebox.showwarning("Bridge",str(ex));return
  self.waypoints=[];self.wp_recording=True;self.wp_stop.clear();self.wp_refresh()
  self.status.set("Gravando por distância; curvas preservadas. Caminhe normalmente.")
  self.wp_thread=threading.Thread(target=self.wp_record_worker,args=(p,),daemon=True);self.wp_thread.start()
 def wp_record_worker(self,start):
  try:spacing=max(1,min(30,int(self.wp_spacing.get())))
  except Exception:spacing=5
  last_saved=start;prev=start;last_direction=None
  self.waypoints.append(start);self.ui(self.wp_refresh)
  while self.wp_recording and not self.wp_stop.is_set():
   p=self.read_position()
   if p:
    try:
     ts=float(p.get("timestamp",0))
     if not ts or time.time()-ts>3:raise ValueError("timestamp desatualizado")
     q={"x":int(p["x"]),"y":int(p["y"]),"z":int(p["z"])}
     if q!=prev:
      if q["z"]!=prev["z"]:
       if self.waypoints[-1]!=prev:self.waypoints.append(prev)
       self.waypoints.append(q);last_saved=q;last_direction=None;self.ui(self.wp_refresh)
      else:
       dx=q["x"]-prev["x"];dy=q["y"]-prev["y"]
       direction=(0 if dx==0 else (1 if dx>0 else -1),0 if dy==0 else (1 if dy>0 else -1))
       if last_direction is not None and direction!=last_direction and prev!=last_saved:
        self.waypoints.append(prev);last_saved=prev;self.ui(self.wp_refresh)
       dist=abs(q["x"]-last_saved["x"])+abs(q["y"]-last_saved["y"])
       if dist>=spacing:
        self.waypoints.append(q);last_saved=q;self.ui(self.wp_refresh)
       last_direction=direction
      prev=q
    except Exception:pass
   self.wp_stop.wait(.08)
  if prev!=last_saved and (not self.waypoints or self.waypoints[-1]!=prev):
   self.waypoints.append(prev);self.ui(self.wp_refresh)
 def stop_wp_record(self):
  if not self.wp_recording:return
  self.wp_recording=False;self.wp_stop.set();self.wp_refresh()
  self.status.set(f"Gravação de waypoints parada: {len(self.waypoints)} posições capturadas.")
 def clear_waypoints(self):
  if self.wp_recording or self.wp_playing:return
  self.waypoints=[];self.wp_refresh();self.status.set("Lista de waypoints limpa.")
 def save_waypoints(self):
  if self.wp_recording:self.stop_wp_record()
  p=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("Percurso de waypoints","*.json")])
  if p:
   with open(p,"w",encoding="utf-8") as f:json.dump({"app":APP,"type":"waypoints","version":VERSION,"waypoints":self.waypoints},f,ensure_ascii=False,indent=2)
   self.status.set("Percurso de waypoints salvo.")
 def load_waypoints(self):
  p=filedialog.askopenfilename(filetypes=[("Percurso JSON","*.json")])
  if not p:return
  try:
   with open(p,encoding="utf-8") as f:d=json.load(f)
   pts=d.get("waypoints",[])
   if not isinstance(pts,list) or any(not all(k in q for k in ("x","y","z")) for q in pts):raise ValueError("Formato de waypoints inválido")
   self.waypoints=[{"x":int(q["x"]),"y":int(q["y"]),"z":int(q["z"])} for q in pts]
   self.wp_refresh();self.status.set(f"Percurso carregado: {len(self.waypoints)} posições.")
  except Exception as ex:messagebox.showerror("Abrir percurso",str(ex))
 def play_waypoints(self):
  if self.wp_recording:self.stop_wp_record()
  if self.wp_playing or self.nav_running or self.playing:return
  if len(self.waypoints)<2:
   messagebox.showinfo("Waypoints","Grave ou carregue um percurso com pelo menos 2 posições.");return
  p=self.read_position()
  if not p:return
  if int(p.get("z",-999))!=int(self.waypoints[0]["z"]):
   messagebox.showwarning("Piso","Você está em outro andar. Vá para o piso inicial do percurso.");return
  if not self.focus_target():return
  self.wp_stop.clear();self.wp_playing=True;self.wp_refresh()
  threading.Thread(target=self.wp_play_worker,daemon=True).start()
 def wp_play_worker(self):
  try:
   # Route-following with continuous re-alignment against the recorded polyline.
   route=[(int(p["x"]),int(p["y"]),int(p["z"])) for p in self.waypoints]
   if len(route)<2:raise RuntimeError("Percurso insuficiente.")
   z0=route[0][2]
   cursor=1;steps=0;stalled=0;last_pos=None
   while cursor<len(route) and not self.wp_stop.is_set() and steps<10000:
    p=self.read_position()
    if not p:raise RuntimeError("Bridge JSON indisponível.")
    ts=float(p.get("timestamp",0))
    if not ts or time.time()-ts>3:raise RuntimeError("Coordenadas desatualizadas (>3 s).")
    x,y,z=int(p["x"]),int(p["y"]),int(p["z"])
    if z!=z0:raise RuntimeError("Mudou de andar; percurso interrompido por segurança.")
    # Find closest point in a bounded forward window. This skips stale/already-passed
    # checkpoints and snaps the cursor back onto the route after a small deviation.
    lo=max(0,cursor-3);hi=min(len(route),cursor+35)
    candidates=list(range(lo,hi))
    nearest=min(candidates,key=lambda j:abs(route[j][0]-x)+abs(route[j][1]-y))
    dist=abs(route[nearest][0]-x)+abs(route[nearest][1]-y)
    if dist==0:
     cursor=max(cursor,nearest+1)
     stalled=0
     continue
    # If slightly off-route, target the nearest route point; otherwise keep the
    # immediate next recorded checkpoint to preserve bends and loops.
    if dist<=3 or nearest>cursor:
     target_idx=nearest
    else:
     target_idx=cursor
    tx,ty,tz=route[target_idx]
    if tz!=z0:raise RuntimeError("Waypoints em outro piso; parei por segurança.")
    dx,dy=tx-x,ty-y
    # Use one tile per command; recompute from live coordinates after every move.
    key=("right" if dx>0 else "left") if abs(dx)>=abs(dy) and dx else ("down" if dy>0 else "up")
    before=(x,y);k=self.resolve(key)
    self.kctl.press(k);time.sleep(.055);self.kctl.release(k)
    deadline=time.monotonic()+1.5;changed=False;after=None
    while time.monotonic()<deadline and not self.wp_stop.is_set():
     time.sleep(.09);q=self.read_position()
     if q:
      qts=float(q.get("timestamp",0))
      if qts and time.time()-qts<=3:
       after=(int(q["x"]),int(q["y"]),int(q["z"]))
       if after[:2]!=before:changed=True;break
    steps+=1
    if changed:
     stalled=0
     # A multi-tile jump/overshoot is handled by recalculating nearest route point
     # next loop; never increment cursor based only on the keypress.
     if after and after[2]!=z0:raise RuntimeError("Mudou de andar durante o movimento.")
    else:
     stalled+=1
     if stalled>=4:raise RuntimeError("Sem deslocamento após 4 tentativas. Verifique bloqueio, lag ou tecla de movimento.")
    if steps%25==0:self.ui(lambda s=steps:self.status.set(f"Percurso auto-corrigindo/alinhando… {s} passos confirmados."))
   if steps>=10000:raise RuntimeError("Limite de segurança de 10.000 passos atingido.")
   msg="Percurso interrompido." if self.wp_stop.is_set() else "Percurso de waypoints concluído."
   self.ui(lambda:self.status.set(msg))
  except Exception as ex:self.ui(lambda ex=ex:messagebox.showwarning("Percurso interrompido",str(ex)))
  finally:self.wp_playing=False;self.ui(self.wp_refresh)
 def advanced(self):
  try:
   from advanced import AdvancedPanel
   AdvancedPanel(self)
  except Exception as e:messagebox.showerror("Ferramentas avançadas",str(e))
 def refresh_windows(self):
  try:
   self.windows=[w for w in gw.getAllWindows() if w.title and w.width>120 and w.height>100]
   labels=[f"{w.title}  [{w.left},{w.top} {w.width}x{w.height}]" for w in self.windows]
   self.winbox["values"]=labels
   if labels and self.winbox.current()<0:self.winbox.current(0)
   self.status.set(f"{len(labels)} janelas detectadas. Selecione a do jogo.")
  except Exception as e:self.status.set("Falha ao listar janelas: "+str(e))
 def choose_window(self):
  i=self.winbox.current()
  if i<0 or i>=len(self.windows):self.status.set("Modo global: nenhuma janela vinculada.");self.target_index=None;return
  self.target_index=i;self.status.set("Janela vinculada: "+self.windows[i].title)
 def get_target(self):
  i=getattr(self,"target_index",None)
  if i is None:return None
  if i>=len(self.windows):return None
  return self.windows[i]
 def rect(self):
  w=self.get_target()
  if not w:return None
  try:return (int(w.left),int(w.top),int(w.width),int(w.height))
  except:return None
 def inside_target(self,x,y):
  r=self.rect()
  return not r or (r[0]<=x<r[0]+r[2] and r[1]<=y<r[1]+r[3])
 def foreground_matches(self):
  w=self.get_target()
  if not w or not win32gui:return True
  try:
   title=win32gui.GetWindowText(win32gui.GetForegroundWindow())
   return title==w.title
  except:return True
 def focus_target(self):
  w=self.get_target()
  if not w:return True
  try:
   if w.isMinimized:w.restore()
   w.activate();time.sleep(.25);return True
  except Exception as e:
   self.ui(lambda:self.status.set("Não consegui ativar a janela selecionada: "+str(e)));return False
 def ui(self,fn):
  try:self.root.after(0,fn)
  except tk.TclError:pass
 def hotkey(self,k):
  if k==Key.f8:self.ui(self.start_record)
  elif k==Key.f9:self.ui(self.stop_record)
  elif k==Key.f10:self.ui(self.play)
  elif k==Key.f12:self.ui(self.stop_play)
 def keyname(self,k):
  try:return k.char if k.char else str(k).replace("Key.","")
  except:return str(k).replace("Key.","")
 def add_event(self,e):
  if not self.recording:return
  now=time.monotonic();e["dt"]=max(0,now-self.last);self.last=now
  with self.lock:self.events.append(e);idx=len(self.events)
  self.ui(lambda:self.list.insert("end",f"{idx:04d}  {e}"))
 def start_record(self):
  if self.recording or self.playing:return
  with self.lock:self.events=[]
  self.list.delete(0,"end");self.recording=True;self.last=time.monotonic()
  self.kl=keyboard.Listener(on_press=self.kdown,on_release=self.kup);self.ml=mouse.Listener(on_click=self.click);self.kl.start();self.ml.start()
  self.status.set("GRAVANDO. Com janela selecionada, registra cliques dentro dela; teclado só quando jogo está em foco.")
 def kdown(self,k):
  if k in RESERVED:return
  if self.get_target() and not self.foreground_matches():return
  self.add_event({"type":"down","key":self.keyname(k)})
 def kup(self,k):
  if k in RESERVED:return
  if self.get_target() and not self.foreground_matches():return
  self.add_event({"type":"up","key":self.keyname(k)})
 def click(self,x,y,b,pressed):
  if not pressed or not self.inside_target(x,y):return
  r=self.rect()
  ev={"type":"click","button":str(b).split(".")[-1]}
  if r:ev.update({"rx":(x-r[0])/max(1,r[2]),"ry":(y-r[1])/max(1,r[3]),"relative":True})
  else:ev.update({"x":int(x),"y":int(y)})
  self.add_event(ev)
 def stop_record(self):
  if not self.recording:return
  self.recording=False
  for o in (getattr(self,"kl",None),getattr(self,"ml",None)):
   try:o.stop()
   except:pass
  self.status.set(f"Gravação finalizada — {len(self.events)} eventos.")
 def add_manual(self):
  typ=self.kind.get();dur=max(.05,float(self.duration.get()))
  if typ=="Esperar":e={"type":"wait","seconds":dur,"dt":0}
  elif typ.startswith("Tecla"):
   key=self.keyvar.get().strip().lower()
   if not key:messagebox.showwarning("Ação","Informe tecla/direção.");return
   e={"type":"hold","key":key,"seconds":dur,"dt":0}
  else:e={"type":"click_manual","button":"left" if "esquerdo" in typ else "right","seconds":dur,"dt":0}
  self.events.append(e);self.refresh();self.status.set("Ação inserida.")
 def refresh(self):
  self.list.delete(0,"end")
  for i,e in enumerate(self.events):self.list.insert("end",f"{i+1:04d}  {e}")
 def remove(self):
  for i in reversed(self.list.curselection()):del self.events[i]
  self.refresh()
 def move(self,d):
  sel=self.list.curselection()
  if len(sel)!=1:return
  i=sel[0];j=i+d
  if 0<=j<len(self.events):self.events[i],self.events[j]=self.events[j],self.events[i];self.refresh();self.list.selection_set(j)
 def play(self):
  if self.recording:self.stop_record()
  if self.playing or not self.events:return
  try:n=max(0,int(self.repeat.get()));speed=max(.2,min(5,float(self.speed.get())));safe=bool(self.safe.get())
  except Exception:messagebox.showerror("Configuração","Valores inválidos.");return
  route=[dict(e) for e in self.events];self.playing=True;self.stop_event.clear()
  self.status.set("Executando. F12 ou botão EMERGÊNCIA interrompe.")
  threading.Thread(target=self.worker,args=(route,n,speed,safe),daemon=True).start()
 def wait(self,s):return self.stop_event.wait(max(0,s))
 def click_event(self,e):
  r=self.rect()
  if e.get("relative") and r:x=int(r[0]+e["rx"]*r[2]);y=int(r[1]+e["ry"]*r[3])
  else:x=int(e.get("x",0));y=int(e.get("y",0))
  self.mctl.position=(x,y);btn={"left":Button.left,"right":Button.right,"middle":Button.middle}.get(e.get("button"),Button.left);self.mctl.click(btn)
 def worker(self,route,n,speed,safe):
  try:
   if not self.focus_target():return
   loops=0
   while not self.stop_event.is_set() and (n==0 or loops<n):
    for e in route:
     if self.stop_event.is_set():break
     if self.wait(min(10,max(0,e.get("dt",0))*speed)):break
     typ=e.get("type")
     if typ in ("down","up"):
      key=self.resolve(e["key"])
      if key is not None:(self.kctl.press if typ=="down" else self.kctl.release)(key)
     elif typ=="click":self.click_event(e)
     elif typ=="wait":self.wait(float(e.get("seconds",1))*speed)
     elif typ=="hold":
      key=self.resolve(e["key"])
      if key is not None:self.kctl.press(key);self.wait(float(e.get("seconds",.5))*speed);self.kctl.release(key)
     elif typ=="click_manual":
      self.mctl.click(Button.left if e.get("button")=="left" else Button.right);self.wait(float(e.get("seconds",.2))*speed)
     if safe and self.stop_event.wait(.025):break
    loops+=1
   msg="Interrompido." if self.stop_event.is_set() else "Rota concluída."
   self.ui(lambda:self.status.set(msg))
  except Exception as ex:self.ui(lambda:messagebox.showerror("Erro na execução",str(ex)))
  finally:
   self.playing=False
   for k in ("up","down","left","right","w","a","s","d"):
    try:self.kctl.release(self.resolve(k))
    except:pass
 def resolve(self,s):
  s=str(s).lower()
  if s in SPECIAL:return SPECIAL[s]
  if len(s)==1:return s
  return getattr(Key,s,None)
 def stop_play(self):
  # Emergency/F12 stops every automation subsystem and releases held movement keys.
  self.stop_event.set();self.nav_stop.set();self.wp_stop.set()
  self.wp_recording=False
  self.status.set("Parada de emergência solicitada — macros, navegação e waypoints.")
  try:
   for key in ("up","down","left","right","w","a","s","d"):
    self.kctl.release(self.resolve(key))
  except Exception:pass
 def save(self):
  p=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("Rotas PokeCave","*.json")])
  if p:
   with open(p,"w",encoding="utf-8") as f:json.dump({"app":APP,"version":VERSION,"events":self.events},f,ensure_ascii=False,indent=2)
   self.status.set("Rota salva em JSON.")
 def load(self):
  p=filedialog.askopenfilename(filetypes=[("Rotas PokeCave","*.json")])
  if not p:return
  try:
   with open(p,encoding="utf-8") as f:d=json.load(f)
   self.events=d if isinstance(d,list) else d.get("events",[])
   if not isinstance(self.events,list):raise ValueError("Formato inválido")
   self.refresh();self.status.set(f"Rota carregada: {len(self.events)} ações.")
  except Exception as ex:messagebox.showerror("Falha ao abrir",str(ex))
 def clear(self):
  if self.recording or self.playing:return
  self.events=[];self.refresh();self.status.set("Rota limpa.")
 def close(self):
  # Safe shutdown: signal workers and release keys that might remain held.
  self.stop_event.set();self.nav_stop.set();self.wp_stop.set();self.wp_recording=False
  if self.recording:self.stop_record()
  try:
   for key in ("up","down","left","right","w","a","s","d"):
    self.kctl.release(self.resolve(key))
  except Exception:pass
  try:self.hot.stop()
  except:pass
  self.root.destroy()
if __name__=="__main__":
 root=tk.Tk();app=CaveApp(root);root.mainloop()
