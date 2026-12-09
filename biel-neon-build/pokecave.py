import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import json, threading, time, os, sys
from navigation import TileMap

try:
 import pygetwindow as gw
 import pyautogui
 from pynput import keyboard
except Exception:
 gw=pyautogui=keyboard=None

APP='Biel Hazzard • PokeCave External'
BG='#050b18'; PANEL='#081426'; EDGE='#087cff'; CYAN='#19baff'; TXT='#d8eaff'; MUTED='#8aa9c9'; GREEN='#18e65c'; RED='#ff4565'
class App:
 def __init__(self,root):
  self.root=root;root.title(APP);root.geometry(f'{min(1040,root.winfo_screenwidth()-40)}x{min(720,root.winfo_screenheight()-100)}');root.minsize(800,480);root.configure(bg=BG)
  self.worker=None;self.closing=False;self.background=False;self.target=None;self.route=[];self.recording=False;self.running=False;self.paused=False;self.stop_event=threading.Event();self.pause_event=threading.Event();self.pause_event.set()
  self.delay=tk.IntVar(value=50);self.repeat=tk.BooleanVar(value=True);self.auto_save=tk.BooleanVar(value=True);self.correct=tk.BooleanVar(value=True);self.window_var=tk.StringVar();self.status=tk.StringVar(value='Pronto — atualize e selecione a janela do game.')
  self.lure_enabled=tk.BooleanVar(value=False);self.lure_limit=tk.IntVar(value=5);self.lure_count=None;self.lure_hold=threading.Event();self.lure_hold.set()
  self.lure_template=None;self.lure_display=tk.StringVar(value='Sem referência visual');self.lure_pending=False;self.lure_geometry=None;self.lure_streak=0
  self.load_lure_profile()
  self.lure_limit.trace_add('write',lambda *_:self.refresh_lure())
  self.root.after(500,self.poll_lure)
  self.tilemap=TileMap();self.tracker=None;self.origin_reference=None;self.visual_refs={}
  self._style();self._build();self.refresh_windows();root.protocol('WM_DELETE_WINDOW',self.close)
  if keyboard:self.listener=keyboard.Listener(on_press=self.on_key,on_release=self.on_release);self.listener.daemon=True;self.listener.start()
  else:self.listener=None
 def _style(self):
  s=ttk.Style();s.theme_use('clam');s.configure('Treeview',background='#030914',foreground='#d8edff',fieldbackground='#030914',rowheight=27,borderwidth=0,font=('Segoe UI',10));s.configure('Treeview.Heading',background='#061c35',foreground='#18baff',font=('Segoe UI',10,'bold'),relief='flat');s.map('Treeview',background=[('selected','#064c8b')])
 def panel(self,parent,title):return tk.LabelFrame(parent,text='  '+title+'  ',bg='#030b17',fg='#16baff',bd=1,relief='solid',font=('Segoe UI',12,'bold'),highlightbackground='#00aaff')
 def btn(self,parent,text,cmd,color='#19baff'):return tk.Button(parent,text=text,command=cmd,bg='#07172b',fg=color,activebackground='#073a63',activeforeground='white',relief='solid',bd=1,font=('Segoe UI',10,'bold'),padx=6,pady=3,cursor='hand2')
 def _build(self):
  if self.build_art_interface():return
  self.build_fallback()
 def build_art_interface(self):
  from PIL import Image,ImageTk
  base=getattr(sys,'_MEIPASS',os.path.dirname(os.path.abspath(__file__)))
  path=os.path.join(base,'biel_interface.webp')
  if not os.path.isfile(path):return False
  scale=min(.80,(self.root.winfo_screenwidth()-60)/1536,(self.root.winfo_screenheight()-190)/1024)
  W,H=int(1536*scale),int(1024*scale)
  self.root.minsize(1,1)
  self.root.geometry(f'{W}x{H}');self.root.minsize(W,H)
  self.root.resizable(False,False)
  with Image.open(path) as source:
   self.art=ImageTk.PhotoImage(source.resize((W,H),Image.Resampling.LANCZOS))
  canvas=tk.Canvas(self.root,width=W,height=H,highlightthickness=0,bg=BG);canvas.pack()
  canvas.create_image(0,0,image=self.art,anchor='nw')
  def hit(rect,cmd):
   x,y,x2,y2=rect
   # Single coordinate dispatcher avoids duplicate button activation.
   # Transparent rectangles only receive events on their outlines; use coordinate dispatch below.
   regions.append((rect,cmd))
  regions=[]
  def click(e):
   x,y=e.x*1536/W,e.y*1024/H
   for (a,b,d,g),cmd in regions:
    if a<=x<=d and b<=y<=g:cmd();break
  canvas.bind('<Button-1>',click)
  self.interval=tk.IntVar(value=1);self.manual_stand=tk.BooleanVar(value=True)
  self.repeat.set(True)
  self.count=tk.StringVar(value='Total de Waypoints: 0')
  def dynamic(x,y,w,h,var,fg=TXT):
   label=tk.Label(canvas,textvariable=var,bg='#030914',fg=fg,font=('Segoe UI',max(8,int(20*scale)),'bold'),wraplength=max(1,int(w*scale)-6))
   canvas.create_window(x*W/1536,y*H/1024,window=label,anchor='nw',width=max(1,round(w*W/1536)),height=max(1,round(h*H/1024)))
   label.bind('<Button-1>',lambda e:click(type('Point',(),{'x':x*W/1536+e.x,'y':y*H/1024+e.y})()))
  dynamic(360,692,50,36,self.interval)
  dynamic(360,867,50,36,self.delay)
  dynamic(1069,695,390,35,self.count,CYAN)
  dynamic(1170,850,305,58,self.status,GREEN)
  for y,var in [(756,self.auto_save),(797,self.manual_stand),(838,self.correct)]:
   mark=tk.StringVar(value='✓' if var.get() else ' ')
   var.trace_add('write',lambda *_,v=var,m=mark:m.set('✓' if v.get() else ' '))
   dynamic(60,y-13,24,26,mark,CYAN)
   canvas.bind('<Button-1>',click)
   hit((55,y-18,510,y+18),lambda v=var:v.set(not v.get()))
  for rect,cmd in [
   ((320,690,358,731),lambda:self.interval.set(max(1,self.interval.get()-1))),
   ((412,690,450,731),lambda:self.interval.set(min(100,self.interval.get()+1))),
   ((320,866,358,905),lambda:self.delay.set(max(0,self.delay.get()-10))),
   ((412,866,450,905),lambda:self.delay.set(min(1000,self.delay.get()+10))),
   ((572,696,774,787),self.start),((797,696,1006,787),self.stop),
   ((563,817,729,882),self.toggle_record),((743,817,879,882),self.add_stand),
   ((893,817,1018,882),self.clear),((1071,745,1278,809),self.load),
   ((1292,745,1480,809),self.save),((1367,32,1423,82),self.root.iconify),
   ((1436,32,1490,82),self.close)]:hit(rect,cmd)
  auxiliary=tk.Toplevel(self.root);auxiliary.title('Biel Hazzard — Ferramentas');auxiliary.configure(bg=BG);auxiliary.withdraw();auxiliary.protocol('WM_DELETE_WINDOW',auxiliary.withdraw)
  def show_tools(event=None):
   auxiliary.deiconify();auxiliary.lift()
  canvas.bind('<Button-3>',show_tools)
  self.root.bind('<F6>',show_tools)
  extra=tk.Frame(auxiliary,bg='#030914',highlightbackground=EDGE,highlightthickness=1);extra.pack(fill='x',padx=2,pady=(2,0))
  self.combo=ttk.Combobox(extra,textvariable=self.window_var,state='readonly',width=22);self.combo.pack(side='left',padx=3,fill='x',expand=True)
  for label,cmd in [('Atualizar',self.refresh_windows),('Game',self.select_window)]:
   self.btn(extra,label,cmd).pack(side='left',padx=2)
  tools=tk.Frame(auxiliary,bg='#030914',highlightbackground=EDGE,highlightthickness=1);tools.pack(fill='x',padx=2,pady=(2,0))
  for label,cmd in [('SQM',self.open_sqm),('Lure',self.open_conditions),('Segundo plano',self.toggle_background),('Localizar',self.restore_origin)]:
   self.btn(tools,label,cmd).pack(side='left',expand=True,fill='x',padx=2)
  routewin=tk.Toplevel(self.root);routewin.title('Detalhes da rota');routewin.withdraw();routewin.protocol('WM_DELETE_WINDOW',routewin.withdraw)
  self.tree=ttk.Treeview(routewin,columns=('n','kind','detail','delay'),show='headings')
  for col in ('n','kind','detail','delay'):self.tree.heading(col,text=col)
  self.tree.pack(fill='both',expand=True)
  self.btn(routewin,'Remover',self.remove).pack()
  bar=tk.Frame(auxiliary,bg='#030914',highlightbackground=EDGE,highlightthickness=1);bar.pack(fill='x',padx=2,pady=(2,0))
  self.btn(bar,'Detalhes da rota',routewin.deiconify).pack(side='left')
  self.btn(bar,'Mapa da rota',self.open_route_map).pack(side='left')
  tk.Checkbutton(bar,text='Repetir rota',variable=self.repeat,bg=BG,fg=TXT,selectcolor=PANEL).pack(side='left')
  self.btn(bar,'Pausa / Retomar',self.pause_toggle).pack(side='left')
  return True
 def build_fallback(self):
  outer=tk.Frame(self.root,bg='#020711');outer.pack(fill='both',expand=True,padx=12,pady=10);head=tk.Frame(outer,bg='#020711',height=105);head.pack(fill='x');head.pack_propagate(False)
  self.brand_image=None
  try:
   from PIL import Image,ImageTk
   base=getattr(sys,'_MEIPASS',os.path.dirname(os.path.abspath(__file__)))
   path=os.path.join(base,'biel_interface.webp')
   with Image.open(path) as source:
    art=source.crop((0,0,1536,628))
    art.thumbnail((1000,410))
    self.brand_image=ImageTk.PhotoImage(art)
   head.configure(height=self.brand_image.height())
   tk.Label(head,image=self.brand_image,bg='#020711',bd=0).pack(fill='both',expand=True)
  except Exception:
   brand=tk.Frame(head,bg='#020711');brand.pack(side='left',fill='both',expand=True);tk.Label(brand,text='♛',font=('Segoe UI',16,'bold'),fg='#ffcf28',bg='#020711').pack();tk.Label(brand,text='BIEL',font=('Segoe UI Black',22,'bold'),fg='#eaf6ff',bg='#020711').pack();tk.Label(brand,text='HAZZARD',font=('Segoe UI Black',22,'bold'),fg='#008cff',bg='#020711').pack();tk.Label(brand,text='P O K E C A V E   E X T E R N A L',font=('Segoe UI',11,'bold'),fg='#b8d9ff',bg='#020711').pack()
   slogan=tk.Frame(head,bg='#020711');slogan.pack(side='right',anchor='ne',padx=18,pady=25);tk.Label(slogan,text='Automatize',font=('Segoe UI',23,'italic'),fg='#dceaff',bg='#020711').pack(anchor='e');tk.Label(slogan,text='suas ROTAS!',font=('Segoe UI',24,'italic','bold'),fg='#18baff',bg='#020711').pack(anchor='e')
  select=self.panel(outer,'CLIENTE / JANELA DO GAME');select.pack(fill='x',pady=(4,10));self.combo=ttk.Combobox(select,textvariable=self.window_var,state='readonly');self.combo.pack(side='left',fill='x',expand=True,padx=8,pady=7);self.btn(select,'⟳ Atualizar',self.refresh_windows).pack(side='left',padx=4);self.btn(select,'Selecionar game',self.select_window,'#18e65c').pack(side='left',padx=4)
  cols=tk.Frame(outer,bg='#020711');cols.pack(fill='both',expand=True);left=self.panel(cols,'⚙ Configurações');left.pack(side='left',fill='both',expand=True,padx=(0,8));center=self.panel(cols,'▶ Controle');center.pack(side='left',fill='both',expand=True,padx=(0,8));right=self.panel(cols,'▤ Rota');right.pack(side='left',fill='both',expand=True)
  self.interval=tk.IntVar(value=1);tk.Label(left,text='Intervalo de Waypoints:',bg='#030b17',fg='#d8edff').pack(anchor='w',padx=10,pady=(12,3));ir=tk.Frame(left,bg='#030b17');ir.pack(fill='x',padx=8);self.btn(ir,'−',lambda:self.interval.set(max(1,self.interval.get()-1))).pack(side='left');tk.Label(ir,textvariable=self.interval,bg='#030914',fg='#19baff',width=5,font=('Consolas',14,'bold')).pack(side='left',padx=7);self.btn(ir,'+',lambda:self.interval.set(min(100,self.interval.get()+1))).pack(side='left');tk.Label(ir,text='SQMs',bg='#030b17',fg='#d8edff').pack(side='left',padx=6)
  self.auto_save=tk.BooleanVar(value=True);self.manual_stand=tk.BooleanVar(value=True);self.correct=tk.BooleanVar(value=True);self.repeat=tk.BooleanVar(value=False)
  for var,label in [(self.auto_save,'Salvar curvas automaticamente'),(self.manual_stand,'Adicionar ponto manual (Stand)'),(self.correct,'Corrigir desvios da rota'),(self.repeat,'Repetir rota continuamente')]:tk.Checkbutton(left,text=label,variable=var,bg='#030b17',fg='#d8edff',selectcolor='#062b4b',activebackground='#030b17',activeforeground='white',wraplength=230,justify='left').pack(anchor='w',padx=9,pady=5)
  tk.Label(left,text='Delay entre movimentos:',bg='#030b17',fg='#d8edff').pack(anchor='w',padx=10,pady=(9,2));dr=tk.Frame(left,bg='#030b17');dr.pack(fill='x',padx=8);self.delay=tk.IntVar(value=50);self.btn(dr,'−',lambda:self.delay.set(max(0,self.delay.get()-10))).pack(side='left');tk.Label(dr,textvariable=self.delay,bg='#030914',fg='#19baff',width=5,font=('Consolas',13,'bold')).pack(side='left',padx=7);self.btn(dr,'+',lambda:self.delay.set(min(1000,self.delay.get()+10))).pack(side='left');tk.Label(dr,text='ms',bg='#030b17',fg='#d8edff').pack(side='left',padx=6);tk.Label(left,text='F7 Stand • F8 gravar • F9 iniciar • F10 parar • F11 pausa',bg='#030b17',fg='#7399bd',wraplength=245).pack(anchor='w',padx=10,pady=12)
  self.btn(center,'Reconhecer origem',self.restore_origin).pack(fill='x',padx=12,pady=4)
  self.mode_button=self.btn(center,'Modo: Normal',self.toggle_background);self.mode_button.pack(fill='x',padx=12,pady=4)
  self.btn(center,'Condições — Lure',self.open_conditions).pack(fill='x',padx=12,pady=4)
  self.btn(center,'▶  Iniciar',self.start,'#18e65c').pack(fill='x',padx=12,pady=(18,7))
  self.btn(center,'Mapa da rota',self.open_route_map).pack(fill='x',padx=12,pady=5)
  self.btn(center,'⌖ Leitura visual de SQM',self.open_sqm,'#ffd45b').pack(fill='x',padx=12,pady=5);self.btn(center,'■  Parar',self.stop,'#8a9ab5').pack(fill='x',padx=12,pady=5);cr=tk.Frame(center,bg='#030b17');cr.pack(fill='x',padx=8,pady=12);self.btn(cr,'⌖ Gravar rota',self.toggle_record).pack(side='left',fill='x',expand=True,padx=3);self.btn(cr,'⚑ Stand',self.add_stand,'#ffd45b').pack(side='left',fill='x',expand=True,padx=3);self.btn(cr,'⌫ Limpar',self.clear,'#ff4565').pack(side='left',fill='x',expand=True,padx=3);tk.Label(center,text='F8 alterna gravação; a visão registra os passos. Stand registra SQM.',bg='#030b17',fg='#8aa9c9',justify='center',wraplength=260).pack(pady=8)
  self.count=tk.StringVar(value='Total de Waypoints: 0');tk.Label(right,textvariable=self.count,bg='#030b17',fg='#19baff',font=('Segoe UI',11,'bold')).pack(anchor='w',padx=10,pady=8);self.tree=ttk.Treeview(right,columns=('n','kind','detail','delay'),show='headings',height=9)
  for col,title,width in [('n','#',30),('kind','Tipo',70),('detail','Passo / duração',120),('delay','Delay',55)]:self.tree.heading(col,text=title);self.tree.column(col,width=width,anchor='center')
  self.tree.pack(fill='both',expand=True,padx=7,pady=3);rr=tk.Frame(right,bg='#030b17');rr.pack(fill='x',padx=5,pady=7);self.btn(rr,'📂 Carregar',self.load).pack(side='left',expand=True,fill='x',padx=2);self.btn(rr,'💾 Salvar',self.save).pack(side='left',expand=True,fill='x',padx=2);self.btn(rr,'Remover',self.remove).pack(side='left',expand=True,fill='x',padx=2);self.status=tk.StringVar(value='✓ Pronto para usar!');tk.Label(right,textvariable=self.status,bg='#04170d',fg='#18e65c',font=('Segoe UI',11,'bold'),pady=10).pack(fill='x',padx=6,pady=(4,6));tk.Label(outer,text='BIEL HAZZARD  •  POKECAVE BOT',bg='#020711',fg='#8aa9c9',font=('Segoe UI',10,'bold')).pack(fill='x',pady=(8,0))
 def toggle_background(self):
  if self.running or self.recording or not self.tracker:
   messagebox.showwarning('Modo de execução','Pare a rota e configure a leitura SQM primeiro.');return
  if self.background:
   self.background=False;self.tracker.background=False;self.tracker.invalidate();self.status.set('Modo normal; confirme localização antes de executar.');
   if hasattr(self,'mode_button'):self.mode_button.configure(text='Modo: Normal')
   messagebox.showinfo('Modo de execução','Modo normal ativado.');return
  try:
   from window_io import capture_window
   capture_window(self.target)
   self.background=True;self.tracker.background=True
   self.tracker.invalidate()
   self.status.set('Segundo plano experimental; confirme localização antes de executar.')
   if hasattr(self,'mode_button'):self.mode_button.configure(text='Modo: Segundo plano')
   messagebox.showinfo('Modo de execução','Segundo plano ativado. Captura inicial aprovada; movimentos ainda precisam ser testados.')
  except Exception as e:messagebox.showwarning('Segundo plano',str(e))
 def window_ready(self):
  return bool(self.target and not self.target.isMinimized and (self.background or self.target.isActive))
 def open_conditions(self):
  w=tk.Toplevel(self.root);w.title('Condições — Lure');w.configure(bg=BG)
  tk.Checkbutton(w,text='Ativar Lure automático',variable=self.lure_enabled,bg=BG,fg=TXT,selectcolor=PANEL,command=lambda:self.update_lure_count(None)).pack(padx=16,pady=10)
  tk.Label(w,text='Quantidade de monstros para pausar',bg=BG,fg=TXT).pack(padx=16)
  tk.Spinbox(w,from_=1,to=100,textvariable=self.lure_limit,command=self.refresh_lure).pack(padx=16,pady=8)
  self.btn(w,'Selecionar barra de vida / referência',self.calibrate_lure).pack(padx=16,pady=8)
  tk.Label(w,textvariable=self.lure_display,bg=BG,fg=CYAN,wraplength=300).pack(padx=16,pady=10)
 def lure_profile_path(self):
  folder=os.path.join(os.getenv('LOCALAPPDATA') or os.path.expanduser('~'),'BielHazzard')
  os.makedirs(folder,exist_ok=True)
  return os.path.join(folder,'lure_profile.json')
 def load_lure_profile(self):
  try:
   import cv2,numpy as np,base64
   with open(self.lure_profile_path(),encoding='utf8') as f:d=json.load(f)
   self.lure_template=cv2.imdecode(np.frombuffer(base64.b64decode(d['template']),dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
   self.lure_geometry=d['geometry']
   self.lure_limit.set(max(1,min(100,int(d['limit']))))
   self.lure_display.set('Referência salva carregada; aguardando leitura')
  except Exception:self.lure_template=None
 def save_lure_profile(self):
  if self.lure_template is None:return
  import cv2,base64
  ok,buf=cv2.imencode('.png',self.lure_template)
  if not ok:raise ValueError('Falha ao codificar referência')
  p=self.lure_profile_path()
  with open(p+'.tmp','w',encoding='utf8') as f:json.dump({'template':base64.b64encode(buf.tobytes()).decode('ascii'),'geometry':self.lure_geometry,'limit':self.lure_limit.get()},f)
  os.replace(p+'.tmp',p)
 def calibrate_lure(self):
  if self.running or not self.tracker:
   messagebox.showwarning('Lure','Pare a rota e configure a área visual SQM primeiro.');return
  self.lure_template=None;self.update_lure_count(None)
  try:
   import cv2
   self.target.activate()
   self.root.after(600,self.capture_lure_template)
  except Exception as e:messagebox.showerror('Lure',str(e))
 def capture_lure_template(self):
  import cv2
  try:
   scene=self.tracker.crop()
   x,y,w,h=map(int,cv2.selectROI('Selecione uma referencia visual comum',scene,False,False))
   if min(w,h)>=5:
    import numpy as np
    template=scene[y:y+h,x:x+w].copy()
    if np.std(template)<5:raise ValueError('Referência sem contraste suficiente')
    self.lure_template=template;self.lure_geometry=list(scene.shape);self.save_lure_profile()
  except Exception as e:messagebox.showerror('Lure',str(e))
  finally:cv2.destroyAllWindows()
 def poll_lure(self):
  try:
   if self.lure_enabled.get():
    if not self.tracker or self.lure_template is None or not self.window_ready():
     self.update_lure_count(None)
    else:
     from lure_vision import count_matches
     scene=self.tracker.crop()
     if scene is None or list(scene.shape)!=self.lure_geometry:
      self.lure_cached=None;self.update_lure_count(None)
     else:
      import numpy as np
      cached=getattr(self,'lure_cached',None)
      if cached is not None and cached[0] is self.lure_template and np.array_equal(cached[1],scene):
       count=cached[2]
      else:
       count=count_matches(scene,self.lure_template)
       self.lure_cached=(self.lure_template,scene.copy(),count)
      self.update_lure_count(count)
   else:self.lure_cached=None
  except Exception:self.lure_cached=None;self.update_lure_count(None)
  finally:
   if not self.closing:self.root.after(500,self.poll_lure)

 def refresh_lure(self):
  if not self.lure_enabled.get():self.lure_streak=0;self.lure_hold.set();return
  try:limit=max(1,self.lure_limit.get())
  except (ValueError,tk.TclError):self.lure_hold.clear();return
  if self.lure_count is None or self.lure_count>=limit:self.lure_streak=0;self.lure_hold.clear()
  elif self.lure_streak>=2:self.lure_hold.set()
  else:self.lure_hold.clear()
 def update_lure_count(self,count):
  self.lure_count=count
  try:self.lure_streak=self.lure_streak+1 if count is not None and count<self.lure_limit.get() else 0
  except (ValueError,tk.TclError):self.lure_streak=0
  self.lure_display.set('Leitura indisponível — caminhada bloqueada' if count is None else f'Correspondências detectadas: {count}')
  self.refresh_lure()
 def open_route_map(self):
  existing=getattr(self,'route_map_window',None)
  if existing is not None and existing.winfo_exists():
   existing.deiconify()
   existing.lift()
   return
  window=tk.Toplevel(self.root)
  self.route_map_window=window
  window.title('Mapa da rota')
  window.geometry('660x460')
  canvas=tk.Canvas(window,bg=BG,highlightthickness=0)
  canvas.pack(fill='both',expand=True)
  legend=tk.Label(window,text='Azul: trajeto gravado   •   Verde: posição confirmada   •   Amarelo: próximo destino',bg=PANEL,fg=TXT,pady=8)
  legend.pack(fill='x')
  overlay=tk.BooleanVar(value=False)
  tk.Checkbutton(window,text='Pintar sobre a leitura (área centrada no +)',variable=overlay,
                 bg=PANEL,fg=TXT,selectcolor=BG,activebackground=PANEL,activeforeground=TXT).pack(fill='x')
  preview_source=None
  preview_size=None
  preview_image=None

  def draw():
   nonlocal preview_source,preview_size,preview_image
   if not window.winfo_exists():return
   canvas.delete('all')
   route=[tuple(action['position']) for action in list(self.route) if 'position' in action]
   tracker=self.tracker
   player=tuple(tracker.pos) if tracker and tracker.valid else None
   destination=getattr(self,'route_goal',None)
   points=set(route)
   if player is not None:points.add(player)
   width,height=canvas.winfo_width(),canvas.winfo_height()
   if not route:
    canvas.create_text(width/2,height/2,text='Grave ou carregue uma rota para ver o trajeto.',fill=TXT)
   else:
    frame=tracker.last if overlay.get() and player is not None else None
    if frame is not None and tracker.px_tile:
     from PIL import Image,ImageTk
     scene=tracker.primary_frame(frame)
     h,w=scene.shape
     zoom=min(max(1,width)/w,max(1,height)/h)
     size=(max(1,round(w*zoom)),max(1,round(h*zoom)))
     if preview_source is not frame or preview_size!=size:
      preview_image=ImageTk.PhotoImage(Image.fromarray(scene).resize(size,Image.Resampling.NEAREST))
      preview_source,preview_size=frame,size
     canvas.create_image(width/2,height/2,image=preview_image)
     center_x,center_y=player
     scale=tracker.px_tile*zoom
    else:
     min_x,min_y=map(min,zip(*points))
     max_x,max_y=map(max,zip(*points))
     center_x,center_y=(min_x+max_x)/2,(min_y+max_y)/2
     scale=min(40,max(1,width-48)/max(1,max_x-min_x),max(1,height-48)/max(1,max_y-min_y))

    def screen(point):
     return (width/2+(point[0]-center_x)*scale,
             height/2+(point[1]-center_y)*scale)

    for start,end in zip(route,route[1:]):
     if start==end:continue
     options={} if end in self.tilemap.edges.get(start,()) else {'dash':(4,3)}
     canvas.create_line(*screen(start),*screen(end),fill=CYAN,width=3,**options)
    radius=min(5,max(2,scale*.23))
    for point in set(route):
     x,y=screen(point)
     canvas.create_oval(x-radius,y-radius,x+radius,y+radius,fill=CYAN,outline='')
    if destination in points:
     x,y=screen(destination)
     size=radius+6
     canvas.create_oval(x-size,y-size,x+size,y+size,outline='#ffd45b',width=2)
    if player is not None:
     x,y=screen(player)
     size=radius+3
     canvas.create_oval(x-size,y-size,x+size,y+size,fill=GREEN,outline=BG,width=2)
   window.after(200,draw)

  draw()
 def open_sqm(self):
  try:
   from sqm_vision import SQMTracker
   if not self.target:
    messagebox.showinfo('Leitura SQM','Selecione a janela do game primeiro.')
    return
   if self.tracker and self.tracker.win.winfo_exists():self.tracker.win.deiconify();self.tracker.win.lift();return
   self.tracker=SQMTracker(self.root,self.target,lambda:not (self.running or self.recording or self.route))
   self.tracker.background=self.background
  except Exception as e:messagebox.showerror('Leitura SQM',str(e))
 def restore_origin(self):
  if self.running or self.recording or not self.tracker or not self.tracker.calibrated or not (self.visual_refs or self.origin_reference):
   messagebox.showwarning('Origem','Pare a rota e configure a leitura SQM com referências salvas.');return
  try:
   self.target.activate()
   self.root.after(600,self.compare_origin)
  except Exception as e:messagebox.showerror('Origem',str(e))
 def decode_reference(self,encoded):
  import cv2,numpy as np,base64,hashlib
  from collections import OrderedDict
  if not hasattr(self,'ref_cache'):self.ref_cache=OrderedDict();self.ref_cache_bytes=0
  key=hashlib.sha256(encoded.encode('ascii')).digest()
  if key in self.ref_cache:
   self.ref_cache.move_to_end(key);return self.ref_cache[key]
  ref=cv2.imdecode(np.frombuffer(base64.b64decode(encoded),dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
  if ref is None:return None
  limit=32*1024*1024
  if ref.nbytes<=limit:
   while self.ref_cache and self.ref_cache_bytes+ref.nbytes>limit:
    _,old=self.ref_cache.popitem(last=False);self.ref_cache_bytes-=old.nbytes
   self.ref_cache[key]=ref;self.ref_cache_bytes+=ref.nbytes
  return ref
 def reset_reference_cache(self):
  if hasattr(self,'ref_cache'):self.ref_cache.clear();self.ref_cache_bytes=0
 def match_location(self,scene=None):
  import numpy as np
  from sqm_vision import location_similarity,minimap_step
  now=self.tracker.crop() if scene is None else scene
  if np.std(now)<8:raise ValueError('Cenário sem textura suficiente.')
  refs=dict(self.visual_refs)
  if self.origin_reference:
   refs.setdefault(tuple(self.origin_reference['position']),self.origin_reference['image'])
  minimap=getattr(self.tracker,'minimap',False)
  current=self.tracker.primary_frame(now) if minimap else now
  scores=[]
  for p,variants in refs.items():
   if isinstance(variants,str):variants=[variants]
   best=-1.0
   for encoded in variants[:3]:
    ref=self.decode_reference(encoded)
    if ref is None or ref.shape!=now.shape or np.std(ref)<8:continue
    primary=self.tracker.primary_frame(ref) if minimap else ref
    score=location_similarity(primary,current)
    if minimap and (score<.90 or minimap_step(primary,current,self.tracker.px_tile)!=(0,0)):
     continue
    if np.isfinite(score):best=max(best,score)
   if best>=0:scores.append((best,p))
  scores.sort(reverse=True)
  if not scores or scores[0][0]<.90:raise ValueError('Nenhum SQM reconhecido com confiança.')
  score,p=scores[0]
  if len(scores)>1 and score-scores[1][0]<.04:raise ValueError('Cenários semelhantes: localização ambígua.')

  return score,p
 def compare_origin(self):
  try:
   score,p=self.match_location()
   if not messagebox.askyesno('Confirmar localização',f'SQM {p}, semelhança {score:.2f}. Confirme a posição.'):return
   self.target.activate();time.sleep(.25)
   scene=self.tracker.crop()
   score2,p2=self.match_location(scene)
   if p2!=p or score2<.90:raise ValueError('Posição mudou durante a confirmação.')
   self.tracker.anchor(p,scene)
   self.status.set('Localização confirmada: '+str(p))
  except Exception as e:messagebox.showwarning('Origem',str(e))
 def recover_location(self):
  tracker=self.tracker
  anchor=tracker.last if tracker.valid else None
  previous=tuple(tracker.pos)
  tracker.invalidate()
  deadline=time.monotonic()+15
  while not self.stop_event.is_set():
   try:
    if self.pause_event.is_set() and self.lure_hold.is_set() and self.window_ready():
     scene=tracker.crop()
     try:
      score,p=self.match_location(scene)
     except ValueError:
      score,p=0,None
     if score>=.96 and p in self.tilemap.edges:
      if self.stop_event.wait(.3):return False
      scene=tracker.crop()
      score2,p2=self.match_location(scene)
      if p2==p and score2>=.96:
       tracker.anchor(p,scene)
       return True
     elif anchor is not None:
      step=self.visual_delta_from_anchor(anchor,scene)
      if step is not None:
       if self.stop_event.wait(.15):return False
       if not self.pause_event.is_set() or not self.lure_hold.is_set():continue
       scene=tracker.crop()
       if self.visual_delta_from_anchor(anchor,scene)==step and self.anchor_observed_position(previous,step,scene):
        return True
    else:
     deadline=time.monotonic()+15
   except Exception:
    pass
   if time.monotonic()>=deadline or self.stop_event.wait(.25):return False
  return False
 def visual_delta_from_anchor(self,anchor,scene):
  if getattr(self.tracker,'minimap',False):
   return self.tracker.minimap_displacement(anchor,scene,span=3)
  return self.tracker.displacement(anchor,scene)
 def anchor_observed_position(self,previous,delta,scene):
  distance=max(map(abs,delta))
  position=tuple(value+step for value,step in zip(previous,delta))
  if distance==1:
   if not self.tilemap.observe(previous,position):return False
  elif distance>1:
   for axes in ((0,1),(1,0)):
    start=previous
    for axis in axes:
     direction=1 if delta[axis]>0 else -1
     for _ in range(abs(delta[axis])):
      end=tuple(value+direction if index==axis else value for index,value in enumerate(start))
      if not self.tilemap.suggest(start,end):return False
      start=end
  self.tracker.anchor(position,scene)
  self.remember_tile(position,scene)
  return True
 def find_minimap_return(self,scene):
  from sqm_vision import location_similarity,minimap_location_delta
  tracker=self.tracker
  current=tracker.primary_frame(scene)
  candidates=[]
  for position,variants in self.visual_refs.items():
   if position not in self.tilemap.edges:continue
   if isinstance(variants,str):variants=[variants]
   best=None
   for encoded in variants:
    ref=self.decode_reference(encoded)
    if ref is None or ref.shape!=scene.shape:continue
    primary=tracker.primary_frame(ref)
    score=location_similarity(primary,current)
    if score>=.72 and (best is None or score>best[0]):
     best=(score,primary)
   if best is not None:candidates.append((best[0],position,best[1]))
  candidates.sort(key=lambda candidate:candidate[0],reverse=True)
  readings={}
  for _,position,ref in candidates[:12]:
   step=minimap_location_delta(ref,current,tracker.px_tile)
   if step is None:continue
   destination=tuple(value+offset for value,offset in zip(position,step))
   readings.setdefault(destination,[]).append((position,step))
  ranked=sorted(readings.values(),key=len,reverse=True)
  if not ranked or len(ranked[0])<2 or (len(ranked)>1 and len(ranked[0])==len(ranked[1])):
   return False
  previous,delta=min(ranked[0],key=lambda reading:max(map(abs,reading[1])))
  return self.anchor_observed_position(previous,delta,scene)
 def capture_position(self,manual_index=None):
  tracker=self.tracker
  if not tracker or not tracker.calibrated:
   raise ValueError('Selecione a área visual e calibre 1 SQM.')
  if not self.background and not self.target.isActive:
   self.target.activate()
   time.sleep(.25)
  scene=tracker.crop()
  if not self.route:
   tracker.anchor((0,0),scene)
  elif not tracker.confirm_stationary(scene):
   try:
    _,position=self.match_location(scene)
   except ValueError:
    previous=tuple(tracker.pos)
    if tracker.valid and previous in self.tilemap.edges:
     delta=self.visual_delta_from_anchor(tracker.last,scene)
     if delta and delta!=(0,0) and self.anchor_observed_position(previous,delta,scene):
      return scene
    if getattr(tracker,'minimap',False) and self.find_minimap_return(scene):
     return scene
    if manual_index is None:raise
    position=tuple(self.route[manual_index]['position'])
    if position not in self.tilemap.edges:raise
    if not messagebox.askyesno(
     'Confirmar SQM manualmente',
     f'O bot não identificou o ponto pela imagem. O personagem está exatamente no ponto {manual_index+1} da rota (SQM {position})? Confirme apenas se estiver nesse ponto.',
     parent=self.root):
     raise ValueError('Localização não confirmada.') from None
    self.target.activate()
    time.sleep(.25)
    scene=tracker.crop()
    tracker.anchor(position,scene)
    self.remember_tile(position,scene)
    return scene
   tracker.anchor(position,scene)
  return scene
 def remember_tile(self,p,scene):
  if p not in self.visual_refs and len(self.visual_refs)>=500:return
  try:
   import cv2,base64,numpy as np
   if np.std(scene)<8:return
   variants=self.visual_refs.get(p,[])
   if isinstance(variants,str):variants=[variants]
   if len(variants)>=3:return
   for encoded in variants:
    ref=self.decode_reference(encoded)
    if ref is not None and ref.shape==scene.shape and cv2.matchTemplate(scene,ref,cv2.TM_CCOEFF_NORMED)[0,0]>=.97:return
   ok,buf=cv2.imencode('.png',scene)
   if ok:self.visual_refs[p]=variants+[base64.b64encode(buf.tobytes()).decode('ascii')]
  except Exception:pass
 def record_step(self,previous,current,scene):
  delta=tuple(b-a for a,b in zip(previous,current))
  distance=max(map(abs,delta))
  direction=tuple(value//distance for value in delta)
  if distance==1:
   self.tilemap.observe(previous,current)
  else:
   self.append_waypoint(previous)
   for index in range(distance):
    start=tuple(p+index*d for p,d in zip(previous,direction))
    end=tuple(p+d for p,d in zip(start,direction))
    self.tilemap.suggest(start,end)
   self.append_waypoint(current)
  self.remember_tile(current,scene)
  last=getattr(self,'record_direction',None)
  if last is not None and last!=direction and self.auto_save.get():
   self.append_waypoint(previous)
  self.record_direction=direction
  self.record_steps=getattr(self,'record_steps',0)+distance
  if self.record_steps>=max(1,self.interval.get()):
   self.append_waypoint(current)
   self.record_steps=0
 def append_waypoint(self,p):
  if self.route and tuple(self.route[-1].get('position',()))==tuple(p):return
  self.route.append({'type':'waypoint','position':list(p),'wait':0})
  self.render()
 def refresh_windows(self):
  if not gw:self.status.set('Dependências ausentes: instale pygetwindow, pyautogui e pynput.');return
  titles=sorted(set(t.strip() for t in gw.getAllTitles() if t and t.strip()));self.combo['values']=titles
  if titles and self.window_var.get() not in titles:self.window_var.set(titles[0])
  self.status.set(f'{len(titles)} janelas encontradas. Selecione o cliente/game.')
 def select_window(self):
  if self.running or self.recording:return
  title=self.window_var.get();found=gw.getWindowsWithTitle(title) if gw and title else []
  if not found:messagebox.showwarning('Game','Escolha uma janela válida e atualize a lista.');return
  if self.tracker:self.tracker.win.destroy();self.tracker=None
  self.target=found[0];self.status.set('Game selecionado: '+title)
 def prepare_recording_vision(self):
  created=self.tracker is None
  if created:
   from sqm_vision import SQMTracker
   self.tracker=SQMTracker(self.root,self.target,lambda:not (self.running or self.recording or self.route))
   self.tracker.background=self.background
   self.tracker.win.withdraw()
  if self.tracker.calibrated and not (created and not self.route):
   return
  self.target.activate()
  time.sleep(.25)
  try:
   self.tracker.auto_setup_minimap()
  except (RuntimeError,OSError) as automatic_error:
   if not self.tracker.calibrated:
    raise
   try:
    self.tracker.crop()
   except (RuntimeError,ValueError):
    raise automatic_error from None
 def toggle_record(self):
  if self.closing or self.running or (self.worker and self.worker.is_alive()):return
  if self.recording:
   self.finish_record()
   return
  if not self.target:messagebox.showinfo('Selecione o game','Selecione a janela do game antes de gravar.');return
  try:
   if not self.target.isActive:
    try:
     self.target.activate()
    except Exception:
     if not self.background:raise
   self.prepare_recording_vision()
   scene=self.capture_position()
  except Exception as e:
   messagebox.showwarning('SQM',str(e));return
  p=tuple(self.tracker.pos)
  self.tilemap.edges.setdefault(p,set())
  self.record_steps=0;self.record_total_steps=0;self.record_direction=None
  self.record_uncertain=None
  self.recording=True
  self.append_waypoint(p);self.remember_tile(p,scene)
  self.status.set('Gravando rota • 0 passos confirmados • F8 encerra')
  self.record_job=self.root.after(0,self.poll_recording)
 def poll_recording(self, reschedule=True):
  tracker=self.tracker
  started=time.monotonic()
  problem=None
  try:
   scene=tracker.crop()
   previous=tuple(tracker.pos)
   delta=tracker.recording_displacement(tracker.last,scene)
   if delta is None:
    problem='Volte ao último SQM confirmado para retomar.'
   elif delta!=(0,0):
    current=tuple(a+b for a,b in zip(previous,delta))
    self.record_step(previous,current,scene)
    tracker.anchor(current,scene)
    self.record_total_steps+=max(map(abs,delta))
  except Exception as e:
   problem=str(e)
  if problem is None:
   self.record_confirmed_frame=scene
   self.record_uncertain=None
   message=f'Gravando rota • {self.record_total_steps} passos • SQM {tuple(tracker.pos)}'
  else:
   if self.record_uncertain is None:self.record_uncertain=started
   if started-self.record_uncertain<.5:
    message='Aguardando confirmação visual do passo.'
   else:
    message=f'Gravação em espera no SQM {tuple(tracker.pos)}. {problem}'
  if self.status.get()!=message:self.status.set(message)
  if reschedule and self.recording:
   elapsed_ms=int((time.monotonic()-started)*1000)
   self.record_job=self.root.after(max(1,30-elapsed_ms),self.poll_recording)
  return problem is None
 def finish_record(self):
  self.root.after_cancel(self.record_job)
  confirmed=self.poll_recording(reschedule=False)
  self.recording=False
  self.append_waypoint(tuple(self.tracker.pos))
  if confirmed:self.status.set(f'Gravação finalizada — {len(self.route)} ações.')
  else:self.status.set('Gravação finalizada no último SQM confirmado.')
 def add_stand(self,hotkey=False):
  if self.running:return
  try:
   if self.recording:
    if not self.poll_recording(reschedule=False):
     self.status.set('Stand não registrado. Pare no SQM até a gravação confirmar a posição.')
     return
    scene=self.record_confirmed_frame
   elif self.route:
    selected=self.tree.selection()
    index=self.tree.index(selected[0]) if selected else len(self.route)-1
    scene=self.capture_position(manual_index=index)
   else:
    self.prepare_recording_vision()
    scene=self.capture_position()
  except Exception as e:
   self.status.set('Stand não registrado: '+str(e));return
  p=tuple(self.tracker.pos)
  if self.route and p not in self.tilemap.edges:
   messagebox.showwarning('Stand','Caminhe para registrar conexões do mapa primeiro.');return
  if self.origin_reference is None:
   try:
    import cv2,base64
    ok,img=cv2.imencode('.png',scene)
    if ok:self.origin_reference={'position':list(p),'image':base64.b64encode(img.tobytes()).decode('ascii')}
   except Exception as e:messagebox.showwarning('Referência',str(e));return
  wait=0 if hotkey else simpledialog.askfloat('Stand','Tempo de espera neste SQM (segundos):',initialvalue=0,minvalue=0,maxvalue=3600,parent=self.root)
  if wait is None:return
  self.tilemap.edges.setdefault(p,set())
  self.remember_tile(p,scene)
  self.route.append({'type':'stand','position':list(p),'wait':wait})
  self.render();self.status.set(f'Stand registrado no SQM {p}.')
 def on_key(self,key):
  try:
   if key in (keyboard.Key.f7,keyboard.Key.f8):
    if not hasattr(self,'hotkeys_down'):self.hotkeys_down=set()
    if key in self.hotkeys_down:return
    self.hotkeys_down.add(key)
    self.root.after(0,self.toggle_record if key==keyboard.Key.f8 else lambda:self.add_stand(True));return
   if key==keyboard.Key.f9:self.root.after(0,self.start);return
   if key==keyboard.Key.f10:self.root.after(0,self.stop);return
   if key==keyboard.Key.f11:self.root.after(0,self.pause_toggle);return
  except Exception:pass
 def on_release(self,key):
  if hasattr(self,'hotkeys_down'):self.hotkeys_down.discard(key)
 def render(self):
  self.tree.delete(*self.tree.get_children())
  for i,a in enumerate(self.route,1):
   typ=a['type'];detail=(a.get('direction','')+' • '+str(a.get('duration',''))+'s') if typ=='move' else str(a.get('position','Sem coordenada'));self.tree.insert('','end',values=(i,'Waypoint' if typ=='waypoint' else 'Stand',detail,round(a.get('wait',0),2)))
  self.count.set(f'Total de Waypoints: {len(self.route)}')
 def start(self):
  if not pyautogui or not self.target:messagebox.showwarning('Game','Selecione o game e confira dependências.');return
  if not self.route:messagebox.showwarning('Rota','Grave ou carregue uma rota primeiro.');return
  if self.closing or self.running or (self.worker and self.worker.is_alive()):return
  if self.recording:messagebox.showwarning('Rota','Finalize a gravação antes de iniciar.');return
  if any('position' not in a for a in self.route):messagebox.showwarning('SQM','A rota contém ações sem coordenadas.');return
  if len({tuple(a['position']) for a in self.route})<2 and all(a['type']=='waypoint' for a in self.route):
   messagebox.showwarning('Rota','A gravação só tem um SQM. Grave até que a lista mostre pelo menos dois destinos.');return
  try:
   self.capture_position(manual_index=0)
  except Exception as e:
   messagebox.showwarning('SQM',str(e));return
  self.recording=False
  tracker=getattr(self,'tracker',None)
  native_option=getattr(tracker,'native_walk',None)
  self.run_native=bool(getattr(tracker,'minimap',False) and native_option is not None and native_option.get() and not self.background)
  self.running=True;self.paused=False;self.stop_event.clear();self.pause_event.set();self.status.set('Executando rota… F10 interrompe.');self.run_delay=max(0,self.delay.get())/1000;self.run_repeat=bool(self.repeat.get());self.run_correct=bool(self.correct.get());self.worker=threading.Thread(target=self.play,daemon=True);self.worker.start()
 def verify_move(self,before):
  tracker=self.tracker
  deadline=time.monotonic()+1.5
  candidate=None
  tracker.recording_candidate=None
  while not self.stop_event.is_set():
   frame_started=time.monotonic()
   scene=tracker.crop()
   delta=tracker.recording_displacement(before,scene,allow_gap=False)
   now=time.monotonic()
   if delta is not None and candidate==delta:
    if delta!=(0,0) or now>=deadline:return delta,scene
   candidate=delta
   if now>=deadline:return None,scene
   # Count capture and analysis time toward the interval between observations.
   if self.stop_event.wait(max(0,min(deadline,frame_started+.025)-now)):
    break
  return None,None
 def send_step(self,direction):
  if self.target.isActive:
   pyautogui.keyDown(direction,_pause=False)
   try:self.stop_event.wait(.065)
   finally:pyautogui.keyUp(direction,_pause=False)
  else:
   from window_io import press_window
   press_window(self.target,direction)
 def native_waypoints(self,actions):
  result=[]
  for action in actions:
   if len(result)>=2 and all(item['type']=='waypoint' for item in (*result[-2:],action)):
    start,mid,end=(tuple(item['position']) for item in (*result[-2:],action))
    first=tuple(b-a for a,b in zip(start,mid))
    step=tuple(b-a for a,b in zip(mid,end))
    length=sum(map(abs,first))
    limit=8 if getattr(self,'visual_refs',{}).get(end) else 3
    if 1<=length<limit and sum(map(abs,step))==1 and first==tuple(d*length for d in step) and end in self.tilemap.edges.get(mid,()):
     if all(tuple(a+(i+1)*d for a,d in zip(start,step)) in self.tilemap.edges.get(tuple(a+i*d for a,d in zip(start,step)),()) for i in range(length)):
      result[-1]=action
      continue
   result.append(action)
  return result
 def native_click_position(self,start,end):
  tracker=self.tracker
  left,top,_,_=tracker.rect()
  x,y,w,h=getattr(tracker,'active_roi',None) or tracker.roi
  dx,dy=(b-a for a,b in zip(start,end))
  px,py=round(w/2+dx*tracker.px_tile),round(h/2+dy*tracker.px_tile)
  if not (0<=px<w and 0<=py<h):
   return None
  return left+x+px,top+y+py
 def native_segment_landmark(self,source,destination,before):
  from sqm_vision import location_similarity,minimap_step
  tracker=self.tracker
  expected=tuple(b-a for a,b in zip(source,destination))
  distance=sum(map(abs,expected))
  direction=tuple(value//distance for value in expected)
  primary=tracker.primary_frame(before)

  def references(position):
   variants=self.visual_refs.get(position,())
   if isinstance(variants,str):variants=[variants]
   for encoded in variants:
    ref=self.decode_reference(encoded)
    if ref is not None and ref.shape==before.shape:
     yield tracker.primary_frame(ref)

  def stationary_score(reference,scene):
   if location_similarity(reference,scene)<.94:
    return False
   return minimap_step(reference,scene,tracker.px_tile)

  earlier=[primary]
  for index in range(1,distance):
   position=tuple(value+index*delta for value,delta in zip(source,direction))
   variants=list(references(position))
   if not variants:return None
   earlier.extend(variants)
  for reference in references(destination):
   if not any(stationary_score(reference,scene) in (None,(0,0)) for scene in earlier):
    return lambda screen:stationary_score(reference,tracker.primary_frame(screen))==(0,0)
  return None
 def walk_native_segment(self,source,destination,before):
  tracker=self.tracker
  point=self.native_click_position(source,destination)
  if point is None or not self.target.isActive:return False
  expected=tuple(b-a for a,b in zip(source,destination))
  distance=sum(map(abs,expected))
  landmark=self.native_segment_landmark(source,destination,before) if distance>3 else None
  if distance>3 and landmark is None:return False
  reached=False
  previous_match=False
  pyautogui.click(*point,_pause=False)
  try:
   deadline=time.monotonic()+max(3,distance*.65)
   while time.monotonic()<deadline and not self.stop_event.wait(.05):
    if not self.pause_event.is_set() or not self.lure_hold.is_set() or not self.target.isActive:
     break
    scene=tracker.crop()
    matches=landmark(scene) if landmark else self.visual_delta_from_anchor(before,scene)==expected
    if matches and previous_match:
     tracker.anchor(destination,scene)
     self.remember_tile(destination,scene)
     reached=True
     break
    previous_match=matches
   return reached
  finally:
   if not reached:
    if not self.target.isActive:self.target.activate()
    if self.target.isActive:pyautogui.press('escape',_pause=False)
 def play(self):
  tracker=self.tracker
  try:
   actions=self.route
   next_move_at=0.0
   if self.run_correct:
    entry=self.tilemap.route_entry(tracker.pos,(action['position'] for action in self.route))
    if entry is not None:
     if entry+1<len(self.route) or self.run_repeat or tuple(tracker.pos)!=tuple(self.route[entry]['position']):
      actions=self.route[entry:]
      self.root.after(0,lambda i=entry:self.status.set(f'Retomando no ponto {i+1} da rota.'))
     else:
      self.root.after(0,lambda:self.status.set('No último ponto. Voltando ao início para executar a rota.'))
   native=getattr(self,'run_native',False)
   while not self.stop_event.is_set():
    for action in (self.native_waypoints(actions) if native else actions):
     goal=tuple(action['position'])
     self.route_goal=goal
     remaining=float(action.get('wait',0)) if action['type']=='stand' else 0
     explored=set();failures={};retry_until=None
     attempted_native=False
     while not self.stop_event.is_set():
      if not self.pause_event.is_set() or not self.lure_hold.is_set():
       retry_until=None
       self.stop_event.wait(.1);continue
      remaining_delay=next_move_at-time.monotonic()
      if remaining_delay>0:
       if self.stop_event.wait(remaining_delay):break
       continue
      before=None
      if self.window_ready():
       try:before=tracker.crop()
       except Exception:pass
      if before is None or not tracker.confirm_stationary(before):
       if not self.recover_location():
        if self.stop_event.is_set():break
        raise RuntimeError('Localização inconclusiva. Destino pendente: '+str(goal))
       explored.clear();failures.clear();retry_until=None
       continue
      p=tuple(tracker.pos)
      if p==goal:
       if remaining<=0:
        self.root.after(0,lambda g=goal:self.status.set('Destino alcançado: '+str(g)))
        break
       tick=min(.1,remaining)
       if not self.stop_event.wait(tick) and self.pause_event.is_set() and self.lure_hold.is_set():
        remaining-=tick
       continue
      path=self.tilemap.path(p,goal)
      probing=False
      if path and len(path)>1:
       distance=sum(abs(a-b) for a,b in zip(p,goal))
       if native and not attempted_native and 2<=distance<=8 and len(path)==distance+1 and (p[0]==goal[0] or p[1]==goal[1]):
        if all(end in self.tilemap.edges.get(start,()) for start,end in zip(path,path[1:])):
         if self.stop_event.is_set() or not self.pause_event.is_set() or not self.lure_hold.is_set():continue
         attempted_native=True
         self.walk_native_segment(p,goal,before)
         next_move_at=time.monotonic()+self.run_delay
         continue
       n=path[1]
       retry_until=None
      else:
       option=self.tilemap.exploration_step(p,goal,explored) if self.run_correct and len(explored)<24 else None
       if option is None:
        if retry_until is None:retry_until=time.monotonic()+20
        if time.monotonic()>=retry_until:raise RuntimeError('Sem caminho confirmado até '+str(goal))
        self.stop_event.wait(.5);continue
       n,probing=option
      delta=(n[0]-p[0],n[1]-p[1])
      direction={(1,0):'right',(-1,0):'left',(0,1):'down',(0,-1):'up',(-1,-1):'home',(1,-1):'pageup',(-1,1):'end',(1,1):'pagedown'}[delta]
      if self.stop_event.is_set() or not self.pause_event.is_set() or not self.lure_hold.is_set():continue
      if not self.window_ready():continue
      if probing:explored.add((p,n))
      sent_in_background=not self.target.isActive
      self.send_step(direction)
      next_move_at=time.monotonic()+self.run_delay
      try:actual,after=self.verify_move(before)
      except Exception:actual,after=None,None
      if actual==(0,0) and sent_in_background and not self.stop_event.is_set() and self.pause_event.is_set() and self.lure_hold.is_set():
       try:self.target.activate()
       except Exception:pass
       if self.target.isActive:
        try:
         retry_frame=tracker.crop()
         if tracker.confirm_stationary(retry_frame):
          self.root.after(0,lambda:self.status.set('Comando em segundo plano sem resposta. Tentando com o jogo em foco.'))
          self.send_step(direction)
          next_move_at=time.monotonic()+self.run_delay
          actual,after=self.verify_move(retry_frame)
         else:actual=None
        except Exception:actual=None
      if actual is None:
       if not self.recover_location():
        if self.stop_event.is_set():break
        raise RuntimeError('Não localizei o personagem perto da rota. Destino pendente: '+str(goal))
       continue
      if actual!=(0,0):
       position=(p[0]+actual[0],p[1]+actual[1])
       if not self.tilemap.observe(p,position):
        tracker.invalidate()
        continue
       tracker.anchor(position,after)
       self.remember_tile(position,after)
      if actual!=delta and self.pause_event.is_set() and self.lure_hold.is_set():
       edge=(p,n);failures[edge]=failures.get(edge,0)+1
       self.tilemap.block(p,n,seconds=120 if failures[edge]>=3 else 15)
     if self.stop_event.is_set():break
    if not self.run_repeat or self.stop_event.wait(.05):break
    actions=self.route
  except Exception as e:
   self.root.after(0,lambda m=str(e):self.status.set('Rota interrompida: '+m))
  finally:
   self.route_goal=None
   self.running=False;self.paused=False;self.pause_event.set()
 def pause_toggle(self):
  if not self.running:return
  self.paused=not self.paused
  if self.paused:self.pause_event.clear();self.status.set('Pausado — F11 retoma.')
  else:self.pause_event.set();self.status.set('Retomado.')
 def stop(self):
  if self.recording:
   self.finish_record()
   return
  self.stop_event.set();self.pause_event.set();self.status.set('Parada solicitada.')
 def clear(self):
  if self.running or self.recording:messagebox.showwarning('Rota','Pare antes de limpar.');return
  if self.tracker:self.tracker.invalidate()
  self.route=[]
  if self.tracker:self.tracker.reset()
  self.tilemap=TileMap();self.origin_reference=None;self.visual_refs={};self.reset_reference_cache();self.render();self.status.set('Rota limpa.')
 def remove(self):
  if self.running or self.recording:return
  s=self.tree.selection()
  if s:self.route.pop(self.tree.index(s[0]));self.render()
 def save(self):
  if self.running or self.recording:return
  p=filedialog.asksaveasfilename(defaultextension='.bielroute',filetypes=[('Rota Biel Hazzard','*.bielroute')])
  if not p:return
  try:
   with open(p+'.tmp','w',encoding='utf8') as f:json.dump({'format':'BielHazzardRoute','version':5,'actions':self.route,'map':self.tilemap.export(),'origin_reference':self.origin_reference,'visual_refs':[[list(p),img] for p,img in self.visual_refs.items()]},f,indent=2)
   os.replace(p+'.tmp',p)
   self.status.set('Rota e mapa salvos: '+os.path.basename(p))
  except Exception as e:messagebox.showerror('Salvar',str(e))
 def load(self):
  if self.running or self.recording:return
  p=filedialog.askopenfilename(filetypes=[('Rotas Biel Hazzard','*.bielroute')])
  if not p:return
  try:
   with open(p,encoding='utf8') as f:d=json.load(f)
   if d.get('format')!='BielHazzardRoute' or d.get('version')!=5:raise ValueError('Rota incompatível')
   graph=TileMap()
   for node in d['map'].get('nodes',[]):
    if len(node)!=2 or any(type(v) is not int for v in node):raise ValueError('SQM inválido')
    graph.edges.setdefault(tuple(node),set())
   for a,b in d['map']['edges']:
    if not graph.observe(a,b):raise ValueError('Conexão inválida')
   for a,b in d['map'].get('pending',[]):
    if not graph.suggest(a,b):raise ValueError('Conexão pendente inválida')
   checked=[]
   for a in d['actions']:
    pos=tuple(a['position'])
    if a['type'] not in ('stand','waypoint') or pos not in graph.edges:raise ValueError('Stand inválido')
    import math
    wait=float(a.get('wait',0))
    if not math.isfinite(wait) or not 0<=wait<=3600:raise ValueError('Tempo de espera inválido')
    checked.append({'type':a['type'],'position':list(pos),'wait':wait})
   self.reset_reference_cache();self.route=checked;self.tilemap=graph;self.origin_reference=d.get('origin_reference');self.visual_refs={tuple(p):([img] if isinstance(img,str) else img[:3]) for p,img in d.get('visual_refs',[])[:500] if tuple(p) in graph.edges and isinstance(img,(str,list))}
   if self.tracker:self.tracker.invalidate()
   self.render();self.status.set('Mapa carregado. Confirme a origem física antes de iniciar.')
  except Exception as e:messagebox.showerror('Carregar rota',str(e))
 def close(self):
  if self.closing:return
  self.closing=True
  try:self.save_lure_profile()
  except Exception:pass
  if self.recording:self.root.after_cancel(self.record_job)
  self.recording=False
  self.stop()
  if self.listener:
   try:self.listener.stop()
   except:pass
  self.finish_close()
 def finish_close(self):
  if (self.worker and self.worker.is_alive()):
   self.root.after(100,self.finish_close);return
  self.root.destroy()
if __name__=='__main__':
 root=tk.Tk();App(root);root.mainloop()
