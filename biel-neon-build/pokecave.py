import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import json, threading, time, os, sys
from navigation import TileMap
from movement_trace import DIRECTIONS, confirmed_holds, load_holds
from route_recovery import nearest_checkpoint, confirmed_path, confirmed_transition
from action_window import ActionWindow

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
  self.action_window=None
  self.route_holds={}
  self.tilemap=TileMap();self.tracker=None;self.origin_reference=None;self.visual_refs={}
  self._style();self._build();self.refresh_windows();root.protocol('WM_DELETE_WINDOW',self.close)
  if keyboard:self.listener=keyboard.Listener(on_press=self.on_key,on_release=self.on_release);self.listener.daemon=True;self.listener.start()
  else:self.listener=None
 def _style(self):
  s=ttk.Style();s.theme_use('clam');s.configure('Treeview',background='#030914',foreground='#d8edff',fieldbackground='#030914',rowheight=27,borderwidth=0,font=('Segoe UI',10));s.configure('Treeview.Heading',background='#061c35',foreground='#18baff',font=('Segoe UI',10,'bold'),relief='flat');s.map('Treeview',background=[('selected','#064c8b')])
 def panel(self,parent,title):return tk.LabelFrame(parent,text='  '+title+'  ',bg='#030b17',fg='#16baff',bd=1,relief='solid',font=('Segoe UI',12,'bold'),highlightbackground='#00aaff')
 def btn(self,parent,text,cmd,color='#19baff'):return tk.Button(parent,text=text,command=cmd,bg='#07172b',fg=color,activebackground='#073a63',activeforeground='white',relief='solid',bd=1,font=('Segoe UI',10,'bold'),padx=6,pady=3,cursor='hand2')
 def _build(self):
  self.interval=tk.IntVar(value=1)
  self.count=tk.StringVar(value='0 pontos')
  self.actions_status=tk.StringVar(value='')
  body=tk.Frame(self.root,bg=BG)
  body.pack(fill='both',expand=True,padx=24,pady=20)
  game=self.panel(body,'Jogo')
  game.pack(fill='x',pady=(0,12))
  self.combo=ttk.Combobox(game,textvariable=self.window_var,state='readonly')
  self.combo.pack(side='left',fill='x',expand=True,padx=10,pady=8)
  self.combo.bind('<<ComboboxSelected>>',lambda event:self.select_window())
  self.btn(game,'Atualizar lista',self.refresh_windows).pack(side='left',padx=(0,10))

  route=self.panel(body,'Cavebot')
  route.pack(fill='both',expand=True)
  actions=tk.Frame(route,bg=PANEL)
  actions.pack(fill='x',padx=10,pady=(10,6))
  for label,command,color in (
   ('Gravar / encerrar  F8',self.toggle_record,CYAN),
   ('Stand  F7',self.add_stand,'#ffd45b'),
   ('Rodar  F9',self.start,GREEN),
   ('Parar  F10',self.stop,RED),
   ('Ações',self.open_actions,CYAN),
  ):
   self.btn(actions,label,command,color).pack(side='left',padx=(0,6))

  self.tree=ttk.Treeview(route,columns=('n','kind','detail','delay'),show='headings')
  for column,label,width in (('n','Ordem',68),('kind','Ação',120),('detail','Posição',160),('delay','Espera (s)',92)):
   self.tree.heading(column,text=label)
   self.tree.column(column,width=width,stretch=column=='detail',anchor='center')
  self.tree.pack(fill='both',expand=True,padx=10,pady=5)

  files=tk.Frame(route,bg=PANEL)
  files.pack(fill='x',padx=10,pady=(4,10))
  for label,command in (('Salvar',self.save),('Carregar',self.load),('Mapa',self.open_route_map),('Remover ponto',self.remove),('Limpar rota',self.clear)):
   self.btn(files,label,command).pack(side='left',padx=(0,5))
  tk.Label(files,textvariable=self.count,bg=PANEL,fg=MUTED).pack(side='right')
  tk.Label(body,textvariable=self.status,bg=BG,fg=TXT,anchor='w',justify='left',wraplength=680).pack(fill='x',pady=(10,0))
  tk.Label(body,textvariable=self.actions_status,bg=BG,fg=MUTED,anchor='w').pack(fill='x')
 def open_actions(self):
  if not pyautogui or not keyboard:
   messagebox.showwarning('Ações','Dependências de teclado e mouse indisponíveis.')
   return
  if self.action_window is None:
   self.action_window=ActionWindow(self.root,lambda:self.target,pyautogui,self.actions_status)
  else:
   self.action_window.show()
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
  # Count only adjacent image-confirmed displacement, not input attempts.
  if confirmed_transition(previous,current):
   self.record_total_steps=getattr(self,'record_total_steps',0)+1
   self.confirmed_since_stand=getattr(self,'confirmed_since_stand',0)+1
   if self.confirmed_since_stand>=4:
    self.append_waypoint(current)
    self.route.append({'type':'stand','position':list(current),'wait':0})
    self.confirmed_since_stand=0
    self.render()
    return
   self.record_steps=getattr(self,'record_steps',0)+1
  if getattr(self,'record_steps',0)>=max(1,self.interval.get()):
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
  if self.tracker.calibrated and not created:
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
  self.record_steps=0;self.record_total_steps=0;self.confirmed_since_stand=0;self.record_direction=None
  self.record_uncertain=None
  self.motion_events=[]
  self.motion_positions=[]
  self.recording=True
  self.status.set('Gravando movimentos • buscando posição no mapa • F8 encerra')
  self.acquire_record_origin()
  self.record_job=self.root.after(0,self.poll_recording)
 def acquire_record_origin(self):
  try:
   if not self.target.isActive and not self.background:
    self.target.activate()
   self.prepare_recording_vision()
   scene=self.capture_position()
  except Exception as error:
   self.status.set(f'Gravando movimentos • aguardando mapa: {error}')
   return False
  position=tuple(self.tracker.pos)
  self.tilemap.edges.setdefault(position,set())
  self.motion_positions.append((time.monotonic(),position))
  self.append_waypoint(position)
  self.remember_tile(position,scene)
  self.record_confirmed_frame=scene
  return True
 def poll_recording(self, reschedule=True):
  if not self.motion_positions:
   located=self.acquire_record_origin()
   if reschedule and self.recording:
    self.record_job=self.root.after(30 if located else 250,self.poll_recording)
   return located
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
    self.motion_positions.append((started,current))
    # record_step counted confirmed adjacent movement.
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
  if not hasattr(self,'route_holds'):
   self.route_holds={}
  self.route_holds.update(confirmed_holds(self.motion_events,self.motion_positions,self.tilemap))
  if not self.motion_positions:
   self.status.set('Movimentos registrados, mas o mapa não confirmou a origem da rota.')
   return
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
  if self.recording:self.confirmed_since_stand=0
  self.render();self.status.set(f'Stand registrado no SQM {p}.')
 def capture_motion_key(self,key,pressed):
  name=(getattr(key,'name',None) or getattr(key,'char',None) or '').lower()
  if self.recording and name in DIRECTIONS and (not pressed or (self.target and self.target.isActive)):
   # Capture the raw input immediately, independent of map confidence.
   self.motion_events.append((time.monotonic(),name,pressed))
 def on_key(self,key):
  self.capture_motion_key(key,True)
  actions=getattr(self,'action_window',None)
  if actions:
   actions.record_key(key,True)
   if key in (keyboard.Key.f5,keyboard.Key.f6):
    if not hasattr(self,'hotkeys_down'):self.hotkeys_down=set()
    if key not in self.hotkeys_down:
     self.hotkeys_down.add(key)
     self.root.after(0,actions.toggle_play if key==keyboard.Key.f5 else actions.toggle_record)
    return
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
  self.capture_motion_key(key,False)
  actions=getattr(self,'action_window',None)
  if actions:actions.record_key(key,False)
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
   self.prepare_recording_vision()
   self.capture_position(manual_index=0)
  except Exception as e:
   messagebox.showwarning('SQM',str(e));return
  self.recording=False
  tracker=getattr(self,'tracker',None)
  native_option=getattr(tracker,'native_walk',None)
  auto_minimap=getattr(tracker,'auto_icons',None) is not None
  use_native=auto_minimap or (native_option is not None and native_option.get())
  self.run_native=bool(getattr(tracker,'minimap',False) and use_native and not self.background)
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
  protected={point for segment in getattr(self,'route_holds',{}) for point in segment}
  for action in actions:
   if len(result)>=2 and all(item['type']=='waypoint' for item in (*result[-2:],action)):
    start,mid,end=(tuple(item['position']) for item in (*result[-2:],action))
    first=tuple(b-a for a,b in zip(start,mid))
    step=tuple(b-a for a,b in zip(mid,end))
    length=sum(map(abs,first))
    limit=8 if getattr(self,'visual_refs',{}).get(end) else 3
    if mid not in protected and 1<=length<limit and sum(map(abs,step))==1 and first==tuple(d*length for d in step) and end in self.tilemap.edges.get(mid,()):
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
 def walk_native_segment(self,source,destination,before,hold=None):
  tracker=self.tracker
  point=self.native_click_position(source,destination)
  if (point is None and hold is None) or not self.target.isActive:return False
  expected=tuple(b-a for a,b in zip(source,destination))
  distance=sum(map(abs,expected))
  landmark=self.native_segment_landmark(source,destination,before) if distance>3 else None
  if distance>3 and landmark is None:return False
  reached=False
  previous_match=False
  previous_deviation=None
  axis=0 if expected[0] else 1
  key=('right' if expected[0]>0 else 'left') if axis==0 else ('down' if expected[1]>0 else 'up')
  key_held=hold is not None
  if key_held:pyautogui.keyDown(key,_pause=False)
  else:pyautogui.click(*point,_pause=False)
  try:
   started=time.monotonic()
   deadline=started+max(3,distance*.65, (hold or 0)+1)
   release_at=started+(hold or 0)
   while time.monotonic()<deadline and not self.stop_event.wait(.05):
    if not self.pause_event.is_set() or not self.lure_hold.is_set() or not self.target.isActive:
     break
    if key_held and time.monotonic()>=release_at:
     pyautogui.keyUp(key,_pause=False)
     key_held=False
    scene=tracker.crop()
    step=self.visual_delta_from_anchor(before,scene)
    matches=landmark(scene) if landmark else step==expected
    if not matches and step is not None:
     off_segment=step[1-axis]!=0 or not 0<=step[axis]*(1 if expected[axis]>0 else -1)<=distance
     if off_segment and previous_deviation==step:
      self.anchor_observed_position(source,step,scene)
      break
     previous_deviation=step if off_segment else None
    else:
     previous_deviation=None
    if matches and key_held:
     pyautogui.keyUp(key,_pause=False)
     key_held=False
    if matches and previous_match:
     tracker.anchor(destination,scene)
     self.remember_tile(destination,scene)
     reached=True
     break
    previous_match=matches
   return reached
  finally:
   if key_held:pyautogui.keyUp(key,_pause=False)
   if not reached and hold is None:
    if not self.target.isActive:self.target.activate()
    if self.target.isActive:pyautogui.press('escape',_pause=False)
 def play(self):
  """Run indexed actions. A recovery retargets both position and action cursor."""
  tracker=self.tracker
  directions={(1,0):'right',(-1,0):'left',(0,1):'down',(0,-1):'up',
              (-1,-1):'home',(1,-1):'pageup',(-1,1):'end',(1,1):'pagedown'}
  native=getattr(self,'run_native',False)
  holds=getattr(self,'route_holds',{})
  index=0
  recovery=None
  next_move_at=0.0
  remaining=None
  attempted_native=False
  retry_until=None
  failures={}
  def announce(message):
   self.root.after(0,lambda m=message:self.status.set(m))
  def checkpoint_from(position,progress):
   found=nearest_checkpoint(self.tilemap,position,self.route,progress)
   if found is None:
    # Legacy hunts may contain only waypoints. Preserve the old route-entry
    # recovery until the user records a Stand checkpoint.
    if any(item['type']=='stand' for item in self.route):
     raise RuntimeError('Sem Stand alcançável por arestas SQM confirmadas.')
    candidates=[]
    for i,action in enumerate(self.route):
     legacy_path=self.tilemap.path(position,action['position'])
     if legacy_path:
      candidates.append((len(legacy_path)-1,abs(i-progress),-i,i,legacy_path))
    if not candidates:
     raise RuntimeError('Caminho bloqueado: nenhum waypoint alcançável.')
    _,_,_,nearest,legacy_path=min(candidates)
    found=(nearest,legacy_path)
   target,path=found
   announce(f'Gravação pausada: voltando ao ponto {target+1} por {len(path)-1} SQMs.')
   return target,tuple(self.route[target]['position'])
  try:
   if self.run_correct and self.route and tuple(tracker.pos)!=tuple(self.route[0]['position']):
    if (not self.run_repeat and tuple(tracker.pos)==tuple(self.route[-1]['position'])
        and not any(item['type']=='stand' for item in self.route)):
     # Legacy one-shot at last waypoint must return to route origin before replay.
     recovery=(0,tuple(self.route[0]['position']))
    else:
     recovery=checkpoint_from(tuple(tracker.pos),index)
   # Legacy native runs may combine consecutive recorded waypoints for a
   # single click only if every intermediate SQM connection was confirmed.
   actions=self.native_waypoints(self.route) if native or holds else self.route
   if len(actions)!=len(self.route) and not any(a['type']=='stand' for a in self.route):
    self.route_goal=None
    for target in actions:
     if self.stop_event.is_set():break
     destination=tuple(target['position'])
     while tuple(tracker.pos)!=destination and not self.stop_event.is_set():
      if not self.pause_event.is_set() or not self.lure_hold.is_set():
       self.stop_event.wait(.1);continue
      before=tracker.crop()
      if not tracker.confirm_stationary(before):
       if not self.recover_location():raise RuntimeError('Posição visual perdida.')
       continue
      current=tuple(tracker.pos)
      path=self.tilemap.path(current,destination)
      distance=sum(abs(x-y) for x,y in zip(current,destination))
      if not path or len(path)<2:raise RuntimeError('Caminho bloqueado.')
      if (distance>=2 and distance<=8 and (current[0]==destination[0] or current[1]==destination[1])
          and all(v in self.tilemap.edges.get(u,()) for u,v in zip(path,path[1:]))
          and self.walk_native_segment(current,destination,before)):
       continue
      break
    if not self.run_repeat:
     announce('Rota encerrada.')
     return
   # Preserve one-shot replay when character starts on the last waypoint.
   if (not self.run_repeat and self.run_correct and recovery is None
       and tuple(tracker.pos)==tuple(self.route[-1]['position'])
       and not any(action['type']=='stand' for action in self.route)):
    recovery=(0,tuple(self.route[0]['position']))
   # Checkpoint-aware routes always retain the original action indices.
   while not self.stop_event.is_set():
    if not self.pause_event.is_set() or not self.lure_hold.is_set():
     retry_until=None
     self.stop_event.wait(.1)
     continue
    if recovery is None and index>=len(self.route):
     if not self.run_repeat:break
     index=0
     remaining=None
     attempted_native=False
     continue
    goal=recovery[1] if recovery else tuple(self.route[index]['position'])
    self.route_goal=goal
    if recovery is None and remaining is None:
     action=self.route[index]
     remaining=float(action.get('wait',0)) if action['type']=='stand' else 0.0
     attempted_native=False
    if next_move_at>time.monotonic():
     self.stop_event.wait(min(.1,next_move_at-time.monotonic()))
     continue
    if not self.window_ready():
     self.stop_event.wait(.1)
     continue
    try:before=tracker.crop()
    except Exception:before=None
    if before is None or not tracker.confirm_stationary(before):
     if not self.recover_location():
      if self.stop_event.is_set():break
      raise RuntimeError('Posição visual perdida. Comandos interrompidos.')
     if recovery is None and self.run_correct:
      recovery=checkpoint_from(tuple(tracker.pos),index)
      remaining=None
     failures.clear()
     retry_until=None
     continue
    p=tuple(tracker.pos)
    if p==goal:
     if recovery is not None:
      checkpoint_index=recovery[0]
      # Only a fresh, stationary visual position can unlock the saved cursor.
      index=checkpoint_index+1
      recovery=None
      remaining=None
      attempted_native=False
      next_move_at=time.monotonic()+self.run_delay
      retry_until=None
      failures.clear()
      announce(f'Stand {checkpoint_index+1} confirmado; retomando ação {index+1}.')
      continue
     if remaining>0:
      tick=min(.1,remaining)
      started=time.monotonic()
      if not self.stop_event.wait(tick) and self.pause_event.is_set() and self.lure_hold.is_set():
       remaining=max(0.0,remaining-(time.monotonic()-started))
      continue
     index+=1
     remaining=None
     attempted_native=False
     retry_until=None
     failures.clear()
     continue
    # Never use pending/unverified map edges during checkpoint recovery.
    strict=recovery is not None and self.route[recovery[0]]['type']=='stand'
    path=confirmed_path(self.tilemap,p,goal) if strict else self.tilemap.path(p,goal)
    if not path or len(path)<2:
     if recovery is None and self.run_correct:
      recovery=checkpoint_from(p,index)
      remaining=None
      retry_until=None
      continue
     if strict:
      # A newly blocked edge can make the selected Stand unreachable.
      # Re-evaluate from the confirmed position, retaining original progress.
      alternative=nearest_checkpoint(self.tilemap,p,self.route,index)
      if alternative is not None and alternative[0]!=recovery[0]:
       recovery=checkpoint_from(p,index)
       remaining=None
       attempted_native=False
       retry_until=None
       continue
     if retry_until is None:
      retry_until=time.monotonic()+20
      announce('Caminho bloqueado; aguardando passagem até '+str(goal))
     if time.monotonic()>=retry_until:
      raise RuntimeError('Stand inacessível no mapa confirmado: '+str(goal))
     self.stop_event.wait(.35)
     continue
    retry_until=None
    distance=sum(abs(a-b) for a,b in zip(p,goal))
    hold=holds.get((p,goal)) if recovery is None else None
    minimum=1 if hold is not None else 2
    if (recovery is None and (native or hold is not None) and not attempted_native
        and minimum<=distance<=8 and len(path)==distance+1
        and (p[0]==goal[0] or p[1]==goal[1])
        and all(b in self.tilemap.edges.get(a,()) for a,b in zip(path,path[1:]))):
     attempted_native=True
     self.walk_native_segment(p,goal,before,hold=hold)
     next_move_at=time.monotonic()+self.run_delay
     continue
    n=path[1]
    delta=(n[0]-p[0],n[1]-p[1])
    direction=directions.get(delta)
    if direction is None:
     raise RuntimeError('Passo inválido no mapa: '+str(delta))
    sent_in_background=not self.target.isActive
    self.send_step(direction)
    next_move_at=time.monotonic()+self.run_delay
    try:actual,after=self.verify_move(before)
    except Exception:actual,after=None,None
    if (actual==(0,0) and sent_in_background and not self.stop_event.is_set()
        and self.pause_event.is_set() and self.lure_hold.is_set()):
     try:self.target.activate()
     except Exception:pass
     if self.target.isActive:
      try:
       retry_frame=tracker.crop()
       if tracker.confirm_stationary(retry_frame):
        announce('Comando em segundo plano sem resposta; testando com jogo em foco.')
        self.send_step(direction)
        next_move_at=time.monotonic()+self.run_delay
        actual,after=self.verify_move(retry_frame)
       else:actual=None
      except Exception:actual=None
    if actual is None:
     if not self.recover_location():
      if self.stop_event.is_set():break
      raise RuntimeError('Movimento não confirmado; localização indisponível.')
     if recovery is None and self.run_correct:
      recovery=checkpoint_from(tuple(tracker.pos),index)
      remaining=None
     continue
    if actual!=(0,0):
     new_position=tuple(a+b for a,b in zip(p,actual))
     if not confirmed_transition(p,new_position):
      tracker.invalidate()
      continue
     if not self.tilemap.observe(p,new_position):
      tracker.invalidate()
      continue
     tracker.anchor(new_position,after)
     self.remember_tile(new_position,after)
    if actual!=delta:
     edge=p,n
     failures[edge]=failures.get(edge,0)+1
     if actual==(0,0):
      self.tilemap.block(p,n,seconds=120 if failures[edge]>=3 else 15)
     elif recovery is None and self.run_correct:
      recovery=checkpoint_from(tuple(tracker.pos),index)
      remaining=None
      attempted_native=False
   announce('Rota encerrada.')
  except Exception as error:
   announce('Rota interrompida: '+str(error))
  finally:
   self.route_goal=None
   self.running=False
   self.paused=False
   self.pause_event.set()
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
   with open(p+'.tmp','w',encoding='utf8') as f:json.dump({'format':'BielHazzardRoute','version':5,'actions':self.route,'holds':[[list(a),list(b),duration] for (a,b),duration in self.route_holds.items()],'map':self.tilemap.export(),'origin_reference':self.origin_reference,'visual_refs':[[list(p),img] for p,img in self.visual_refs.items()]},f,indent=2)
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
   raw_holds=d.get('holds',[])
   self.route_holds=load_holds(raw_holds,graph) if isinstance(raw_holds,list) else {}
   self.reset_reference_cache();self.route=checked;self.tilemap=graph;self.origin_reference=d.get('origin_reference');self.visual_refs={tuple(p):([img] if isinstance(img,str) else img[:3]) for p,img in d.get('visual_refs',[])[:500] if tuple(p) in graph.edges and isinstance(img,(str,list))}
   if self.tracker:self.tracker.invalidate()
   self.render();self.status.set('Mapa carregado. Confirme a origem física antes de iniciar.')
  except Exception as e:messagebox.showerror('Carregar rota',str(e))
 def close(self):
  if self.closing:return
  self.closing=True
  if self.action_window:self.action_window.close()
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
