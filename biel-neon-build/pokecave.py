import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import json, threading, time, os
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
  self.root=root;root.title(APP);root.geometry('1040x720');root.minsize(900,650);root.configure(bg=BG)
  self.target=None;self.route=[];self.recording=False;self.running=False;self.paused=False;self.held={};self.stop_event=threading.Event();self.pause_event=threading.Event();self.pause_event.set()
  self.delay=tk.IntVar(value=50);self.repeat=tk.BooleanVar(value=False);self.auto_save=tk.BooleanVar(value=True);self.correct=tk.BooleanVar(value=True);self.window_var=tk.StringVar();self.status=tk.StringVar(value='Pronto — atualize e selecione a janela do game.')
  self.lure_enabled=tk.BooleanVar(value=False);self.lure_limit=tk.IntVar(value=5);self.lure_count=None;self.lure_hold=threading.Event();self.lure_hold.set()
  self.tilemap=TileMap();self.tracker=None
  self._style();self._build();self.refresh_windows();root.protocol('WM_DELETE_WINDOW',self.close)
  if keyboard:self.listener=keyboard.Listener(on_press=self.on_key,on_release=self.on_release);self.listener.daemon=True;self.listener.start()
  else:self.listener=None
 def _style(self):
  s=ttk.Style();s.theme_use('clam');s.configure('Treeview',background='#030914',foreground='#d8edff',fieldbackground='#030914',rowheight=27,borderwidth=0,font=('Segoe UI',10));s.configure('Treeview.Heading',background='#061c35',foreground='#18baff',font=('Segoe UI',10,'bold'),relief='flat');s.map('Treeview',background=[('selected','#064c8b')])
 def panel(self,parent,title):return tk.LabelFrame(parent,text='  '+title+'  ',bg='#030b17',fg='#16baff',bd=1,relief='solid',font=('Segoe UI',12,'bold'),highlightbackground='#00aaff')
 def btn(self,parent,text,cmd,color='#19baff'):return tk.Button(parent,text=text,command=cmd,bg='#07172b',fg=color,activebackground='#073a63',activeforeground='white',relief='solid',bd=1,font=('Segoe UI',10,'bold'),padx=8,pady=8,cursor='hand2')
 def _build(self):
  outer=tk.Frame(self.root,bg='#020711');outer.pack(fill='both',expand=True,padx=12,pady=10);head=tk.Frame(outer,bg='#020711',height=190);head.pack(fill='x');head.pack_propagate(False)
  brand=tk.Frame(head,bg='#020711');brand.pack(side='left',fill='both',expand=True);tk.Label(brand,text='♛',font=('Segoe UI',28,'bold'),fg='#ffcf28',bg='#020711').pack();tk.Label(brand,text='BIEL',font=('Segoe UI Black',43,'bold'),fg='#eaf6ff',bg='#020711').pack();tk.Label(brand,text='HAZZARD',font=('Segoe UI Black',42,'bold'),fg='#008cff',bg='#020711').pack();tk.Label(brand,text='P O K E C A V E   E X T E R N A L',font=('Segoe UI',11,'bold'),fg='#b8d9ff',bg='#020711').pack()
  slogan=tk.Frame(head,bg='#020711');slogan.pack(side='right',anchor='ne',padx=18,pady=25);tk.Label(slogan,text='Automatize',font=('Segoe UI',23,'italic'),fg='#dceaff',bg='#020711').pack(anchor='e');tk.Label(slogan,text='suas ROTAS!',font=('Segoe UI',24,'italic','bold'),fg='#18baff',bg='#020711').pack(anchor='e')
  select=self.panel(outer,'CLIENTE / JANELA DO GAME');select.pack(fill='x',pady=(4,10));self.combo=ttk.Combobox(select,textvariable=self.window_var,state='readonly');self.combo.pack(side='left',fill='x',expand=True,padx=8,pady=7);self.btn(select,'⟳ Atualizar',self.refresh_windows).pack(side='left',padx=4);self.btn(select,'Selecionar game',self.select_window,'#18e65c').pack(side='left',padx=4)
  cols=tk.Frame(outer,bg='#020711');cols.pack(fill='both',expand=True);left=self.panel(cols,'⚙ Configurações');left.pack(side='left',fill='both',expand=True,padx=(0,8));center=self.panel(cols,'▶ Controle');center.pack(side='left',fill='both',expand=True,padx=(0,8));right=self.panel(cols,'▤ Rota');right.pack(side='left',fill='both',expand=True)
  self.interval=tk.IntVar(value=5);tk.Label(left,text='Intervalo de Waypoints:',bg='#030b17',fg='#d8edff').pack(anchor='w',padx=10,pady=(12,3));ir=tk.Frame(left,bg='#030b17');ir.pack(fill='x',padx=8);self.btn(ir,'−',lambda:self.interval.set(max(1,self.interval.get()-1))).pack(side='left');tk.Label(ir,textvariable=self.interval,bg='#030914',fg='#19baff',width=5,font=('Consolas',14,'bold')).pack(side='left',padx=7);self.btn(ir,'+',lambda:self.interval.set(min(100,self.interval.get()+1))).pack(side='left');tk.Label(ir,text='SQMs',bg='#030b17',fg='#d8edff').pack(side='left',padx=6)
  self.auto_save=tk.BooleanVar(value=True);self.manual_stand=tk.BooleanVar(value=True);self.correct=tk.BooleanVar(value=True);self.repeat=tk.BooleanVar(value=False)
  for var,label in [(self.auto_save,'Salvar curvas automaticamente'),(self.manual_stand,'Adicionar ponto manual (Stand)'),(self.correct,'Corrigir desvios da rota'),(self.repeat,'Repetir rota continuamente')]:tk.Checkbutton(left,text=label,variable=var,bg='#030b17',fg='#d8edff',selectcolor='#062b4b',activebackground='#030b17',activeforeground='white',wraplength=230,justify='left').pack(anchor='w',padx=9,pady=5)
  tk.Label(left,text='Delay entre movimentos:',bg='#030b17',fg='#d8edff').pack(anchor='w',padx=10,pady=(9,2));dr=tk.Frame(left,bg='#030b17');dr.pack(fill='x',padx=8);self.delay=tk.IntVar(value=50);self.btn(dr,'−',lambda:self.delay.set(max(0,self.delay.get()-10))).pack(side='left');tk.Label(dr,textvariable=self.delay,bg='#030914',fg='#19baff',width=5,font=('Consolas',13,'bold')).pack(side='left',padx=7);self.btn(dr,'+',lambda:self.delay.set(min(1000,self.delay.get()+10))).pack(side='left');tk.Label(dr,text='ms',bg='#030b17',fg='#d8edff').pack(side='left',padx=6);tk.Label(left,text='F8 gravar • F9 iniciar • F10 parar • F11 pausa',bg='#030b17',fg='#7399bd',wraplength=245).pack(anchor='w',padx=10,pady=12)
  self.btn(center,'Condições — Lure',self.open_conditions).pack(fill='x',padx=12,pady=4)
  self.btn(center,'▶  Iniciar',self.start,'#18e65c').pack(fill='x',padx=12,pady=(18,7))
  self.btn(center,'⌖ Leitura visual de SQM',self.open_sqm,'#ffd45b').pack(fill='x',padx=12,pady=5);self.btn(center,'■  Parar',self.stop,'#8a9ab5').pack(fill='x',padx=12,pady=5);cr=tk.Frame(center,bg='#030b17');cr.pack(fill='x',padx=8,pady=12);self.btn(cr,'⌖ Gravar rota',self.toggle_record).pack(side='left',fill='x',expand=True,padx=3);self.btn(cr,'⚑ Stand',self.add_stand,'#ffd45b').pack(side='left',fill='x',expand=True,padx=3);self.btn(cr,'⌫ Limpar',self.clear,'#ff4565').pack(side='left',fill='x',expand=True,padx=3);tk.Label(center,text='F8 alterna gravação; setas capturam passos. Stand adiciona pausa.',bg='#030b17',fg='#8aa9c9',justify='center',wraplength=260).pack(pady=8)
  self.count=tk.StringVar(value='Total de Waypoints: 0');tk.Label(right,textvariable=self.count,bg='#030b17',fg='#19baff',font=('Segoe UI',11,'bold')).pack(anchor='w',padx=10,pady=8);self.tree=ttk.Treeview(right,columns=('n','kind','detail','delay'),show='headings',height=9)
  for col,title,width in [('n','#',30),('kind','Tipo',70),('detail','Passo / duração',120),('delay','Delay',55)]:self.tree.heading(col,text=title);self.tree.column(col,width=width,anchor='center')
  self.tree.pack(fill='both',expand=True,padx=7,pady=3);rr=tk.Frame(right,bg='#030b17');rr.pack(fill='x',padx=5,pady=7);self.btn(rr,'📂 Carregar',self.load).pack(side='left',expand=True,fill='x',padx=2);self.btn(rr,'💾 Salvar',self.save).pack(side='left',expand=True,fill='x',padx=2);self.btn(rr,'Remover',self.remove).pack(side='left',expand=True,fill='x',padx=2);self.status=tk.StringVar(value='✓ Pronto para usar!');tk.Label(right,textvariable=self.status,bg='#04170d',fg='#18e65c',font=('Segoe UI',11,'bold'),pady=10).pack(fill='x',padx=6,pady=(4,6));tk.Label(outer,text='BIEL HAZZARD  •  POKECAVE BOT',bg='#020711',fg='#8aa9c9',font=('Segoe UI',10,'bold')).pack(fill='x',pady=(8,0))
 def open_conditions(self):
  w=tk.Toplevel(self.root);w.title('Condições — Lure');w.configure(bg=BG)
  tk.Checkbutton(w,text='Ativar Lure automático',variable=self.lure_enabled,bg=BG,fg=TXT,selectcolor=PANEL,command=self.refresh_lure).pack(padx=16,pady=10)
  tk.Label(w,text='Quantidade de monstros para pausar',bg=BG,fg=TXT).pack(padx=16)
  tk.Spinbox(w,from_=1,to=100,textvariable=self.lure_limit,command=self.refresh_lure).pack(padx=16,pady=8)
  tk.Label(w,text='Detector visual ainda não conectado. Lure ativo aguarda leitura válida.',bg=BG,fg=CYAN,wraplength=300).pack(padx=16,pady=10)
 def refresh_lure(self):
  if not self.lure_enabled.get():self.lure_hold.set();return
  if self.lure_count is None or self.lure_count>=max(1,self.lure_limit.get()):self.lure_hold.clear()
  else:self.lure_hold.set()
 def update_lure_count(self,count):
  self.lure_count=count
  self.refresh_lure()
 def open_sqm(self):
  try:
   from sqm_vision import SQMTracker
   if not self.target:
    messagebox.showinfo('Leitura SQM','Selecione a janela do game primeiro.')
    return
   if self.tracker and self.tracker.win.winfo_exists():self.tracker.win.lift();return
   self.tracker=SQMTracker(self.root,self.target,self.observe_tile)
  except Exception as e:messagebox.showerror('Leitura SQM',str(e))
 def observe_tile(self,previous,current):
  if self.recording:self.tilemap.observe(previous,current)
 def refresh_windows(self):
  if not gw:self.status.set('Dependências ausentes: instale pygetwindow, pyautogui e pynput.');return
  titles=sorted(set(t.strip() for t in gw.getAllTitles() if t and t.strip()));self.combo['values']=titles
  if titles and self.window_var.get() not in titles:self.window_var.set(titles[0])
  self.status.set(f'{len(titles)} janelas encontradas. Selecione o cliente/game.')
 def select_window(self):
  title=self.window_var.get();found=gw.getWindowsWithTitle(title) if gw and title else []
  if not found:messagebox.showwarning('Game','Escolha uma janela válida e atualize a lista.');return
  self.target=found[0];self.status.set('Game selecionado: '+title)
 def toggle_record(self):
  if not keyboard:return
  if self.recording:self.recording=False;self.held.clear();self.status.set(f'Gravação finalizada — {len(self.route)} ações.');return
  if not self.target:messagebox.showinfo('Selecione o game','Selecione a janela do game antes de gravar.');return
  self.recording=True;self.held.clear();self.status.set('GRAVANDO: setas; F8 encerra. Stand insere pausa.')
 def add_stand(self):
  if self.running:
   messagebox.showinfo('Stand','Pare a rota antes de editar os waypoints.')
   return
  seconds=simpledialog.askinteger('Adicionar Stand','Quantos segundos o personagem deve aguardar neste ponto?',parent=self.root,minvalue=1,maxvalue=600,initialvalue=5)
  if seconds is None:return
  action={'type':'stand','wait':float(seconds)}
  sel=self.tree.selection()
  index=self.tree.index(sel[0])+1 if sel else len(self.route)
  self.route.insert(index,action)
  self.render()
  children=self.tree.get_children()
  if children:
   self.tree.selection_set(children[min(index,len(children)-1)])
   self.tree.see(children[min(index,len(children)-1)])
  self.status.set(f'Stand inserido na posição {index+1}: espera de {seconds}s durante a execução.')
 def on_key(self,key):
  try:
   if key==keyboard.Key.f8:self.root.after(0,self.toggle_record);return
   if key==keyboard.Key.f9:self.root.after(0,self.start);return
   if key==keyboard.Key.f10:self.root.after(0,self.stop);return
   if key==keyboard.Key.f11:self.root.after(0,self.pause_toggle);return
   if not self.recording:return
   d={keyboard.Key.up:'up',keyboard.Key.down:'down',keyboard.Key.left:'left',keyboard.Key.right:'right'}.get(key)
   if d and d not in self.held:self.held[d]=time.monotonic()
  except Exception:pass
 def on_release(self,key):
  try:
   d={keyboard.Key.up:'up',keyboard.Key.down:'down',keyboard.Key.left:'left',keyboard.Key.right:'right'}.get(key)
   if d and self.recording and d in self.held:
    dur=max(.06,min(3.0,time.monotonic()-self.held.pop(d)));self.route.append({'type':'move','direction':d,'duration':round(dur,3),'wait':self.delay.get()/1000});self.root.after(0,self.render)
  except Exception:pass
 def render(self):
  self.tree.delete(*self.tree.get_children())
  for i,a in enumerate(self.route,1):
   typ=a['type'];detail=(a.get('direction','')+' • '+str(a.get('duration',''))+'s') if typ=='move' else 'aguardar '+str(a.get('wait',5))+'s';self.tree.insert('','end',values=(i,'Movimento' if typ=='move' else 'Stand',detail,round(a.get('wait',0),2)))
  self.count.set(f'Total de Waypoints: {len(self.route)}')
 def start(self):
  if not pyautogui or not self.target:messagebox.showwarning('Game','Selecione o game e confira dependências.');return
  if not self.route:messagebox.showwarning('Rota','Grave ou carregue uma rota primeiro.');return
  if self.running:return
  self.running=True;self.paused=False;self.stop_event.clear();self.pause_event.set();self.status.set('Executando rota… F10 interrompe.');threading.Thread(target=self.play,daemon=True).start()
 def play(self):
  try:
   while not self.stop_event.is_set():
    for a in list(self.route):
     if self.stop_event.is_set():break
     self.pause_event.wait()
     while not self.lure_hold.wait(.1):
      if self.stop_event.is_set():break
     if self.stop_event.is_set():break
     try:
      if self.correct.get():self.target.activate();time.sleep(.08)
      if a['type']=='move':
       pyautogui.keyDown(a['direction'])
       try:
        until=time.monotonic()+max(.06,min(3,float(a['duration'])))
        while time.monotonic()<until and not self.stop_event.is_set() and self.lure_hold.is_set():self.stop_event.wait(.03)
       finally:pyautogui.keyUp(a['direction'])
      else:
       seconds=max(1.0,float(a.get('wait',5)))
       self.root.after(0,lambda s=seconds:self.status.set(f'STAND: aguardando {s:g} segundos neste waypoint…'))
       self.stop_event.wait(seconds)
      self.stop_event.wait(max(0,self.delay.get()/1000))
     except Exception as e:self.root.after(0,lambda m=str(e):self.status.set('Falha: '+m));self.stop_event.set();break
    if not self.repeat.get():break
  finally:self.running=False;self.paused=False;self.pause_event.set();self.root.after(0,lambda:self.status.set('Rota concluída/parada.'))
 def pause_toggle(self):
  if not self.running:return
  self.paused=not self.paused
  if self.paused:self.pause_event.clear();self.status.set('Pausado — F11 retoma.')
  else:self.pause_event.set();self.status.set('Retomado.')
 def stop(self):self.stop_event.set();self.pause_event.set();self.status.set('Parada solicitada.')
 def clear(self):
  if self.running:messagebox.showwarning('Rota','Pare antes de limpar.');return
  self.route=[];self.render();self.status.set('Rota limpa.')
 def remove(self):
  s=self.tree.selection()
  if s:self.route.pop(self.tree.index(s[0]));self.render()
 def save(self):
  p=filedialog.asksaveasfilename(defaultextension='.json',filetypes=[('Rota Biel Hazzard','*.json')])
  if p:
   try:
    with open(p,'w',encoding='utf8') as f:json.dump({'format':'BielHazzardRoute','version':4,'actions':self.route},f,indent=2)
    self.status.set('Rota salva: '+os.path.basename(p))
   except Exception as e:messagebox.showerror('Salvar',str(e))
 def load(self):
  p=filedialog.askopenfilename(filetypes=[('Rotas','*.json')])
  if not p:return
  try:
   with open(p,encoding='utf8') as f:d=json.load(f)
   arr=d.get('actions',d) if isinstance(d,dict) else d
   if not isinstance(arr,list):raise ValueError('Formato inválido')
   checked=[]
   for a in arr:
    if a.get('type')=='move' and a.get('direction') in ('up','down','left','right'):checked.append({'type':'move','direction':a['direction'],'duration':max(.06,min(3,float(a.get('duration',.2)))),'wait':max(0,float(a.get('wait',.05)))})
    elif a.get('type')=='stand':checked.append({'type':'stand','wait':max(.1,float(a.get('wait',.1)))})
   self.route=checked;self.render();self.status.set(f'{len(checked)} ações carregadas.')
  except Exception as e:messagebox.showerror('Carregar rota',str(e))
 def close(self):
  self.stop();self.recording=False
  if self.listener:
   try:self.listener.stop()
   except:pass
  self.root.destroy()
if __name__=='__main__':
 root=tk.Tk();App(root);root.mainloop()
