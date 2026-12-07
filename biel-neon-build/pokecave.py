import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import json, threading, time, os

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
  self._style();self._build();self.refresh_windows();root.protocol('WM_DELETE_WINDOW',self.close)
  if keyboard:self.listener=keyboard.Listener(on_press=self.on_key,on_release=self.on_release);self.listener.daemon=True;self.listener.start()
  else:self.listener=None
 def _style(self):
  s=ttk.Style();s.theme_use('clam');s.configure('Treeview',background='#06101f',foreground=TXT,fieldbackground='#06101f',rowheight=28);s.configure('Treeview.Heading',background='#0a2340',foreground=CYAN,font=('Segoe UI',10,'bold'));s.map('Treeview',background=[('selected','#114b85')])
 def panel(self,parent,title):return tk.LabelFrame(parent,text='  '+title+'  ',bg=PANEL,fg=CYAN,bd=2,relief='groove',font=('Segoe UI',12,'bold'),highlightbackground=EDGE)
 def btn(self,parent,text,cmd,color=CYAN):return tk.Button(parent,text=text,command=cmd,bg='#0b1b32',fg=color,activebackground='#123b68',activeforeground='white',relief='ridge',bd=2,font=('Segoe UI',10,'bold'),padx=8,pady=8,cursor='hand2')
 def _build(self):
  outer=tk.Frame(self.root,bg=BG);outer.pack(fill='both',expand=True,padx=12,pady=10);head=tk.Frame(outer,bg=BG);head.pack(fill='x')
  tk.Label(head,text='BIEL',font=('Segoe UI Black',35,'bold'),fg='#eaf6ff',bg=BG).pack(side='left');tk.Label(head,text='HAZZARD',font=('Segoe UI Black',35,'bold'),fg='#00aaff',bg=BG).pack(side='left',padx=5);tk.Label(head,text='POKECAVE EXTERNAL  •  ROUTE CONTROL',font=('Segoe UI',10,'bold'),fg=CYAN,bg=BG).pack(side='right',anchor='s')
  select=self.panel(outer,'GAME / CLIENTE');select.pack(fill='x',pady=(8,10));self.combo=ttk.Combobox(select,textvariable=self.window_var,state='readonly');self.combo.pack(side='left',fill='x',expand=True,padx=8,pady=8);self.btn(select,'⟳ Atualizar',self.refresh_windows).pack(side='left',padx=4);self.btn(select,'Selecionar game',self.select_window,GREEN).pack(side='left',padx=4)
  cols=tk.Frame(outer,bg=BG);cols.pack(fill='both',expand=True);left=self.panel(cols,'⚙ CONFIGURAÇÕES');left.pack(side='left',fill='y',padx=(0,8));left.configure(width=280);left.pack_propagate(False);tk.Label(left,text='Delay entre ações',bg=PANEL,fg=TXT).pack(anchor='w',padx=12,pady=(12,2));row=tk.Frame(left,bg=PANEL);row.pack(fill='x',padx=10)
  self.btn(row,'−',lambda:self.delay.set(max(0,self.delay.get()-10))).pack(side='left');tk.Label(row,textvariable=self.delay,bg='#06101f',fg=CYAN,width=7,font=('Consolas',14,'bold')).pack(side='left',padx=8);self.btn(row,'+',lambda:self.delay.set(min(1000,self.delay.get()+10))).pack(side='left');tk.Label(row,text='milissegundos',bg=PANEL,fg=MUTED).pack(side='left',padx=5)
  for var,label in [(self.auto_save,'Salvar rota ao exportar'),(self.repeat,'Repetir rota continuamente'),(self.correct,'Reativar janela do game por ação')]:tk.Checkbutton(left,text=label,variable=var,bg=PANEL,fg=TXT,selectcolor='#092b4c',activebackground=PANEL,activeforeground=TXT,wraplength=245,justify='left').pack(anchor='w',padx=10,pady=6)
  tk.Label(left,text='GRAVAÇÃO',bg=PANEL,fg=CYAN,font=('Segoe UI',10,'bold')).pack(anchor='w',padx=12,pady=(14,4));tk.Label(left,text='F8 inicia/finaliza • setas capturam passos\nStand insere uma espera configurável na rota\nF9 iniciar • F10 parar • F11 pausa',bg=PANEL,fg=MUTED,justify='left').pack(anchor='w',padx=12)
  center=self.panel(cols,'▶ CONTROLE');center.pack(side='left',fill='both',expand=True,padx=(0,8));self.btn(center,'▶  INICIAR ROTA',self.start,GREEN).pack(fill='x',padx=15,pady=(20,8));self.btn(center,'■  PARAR',self.stop,RED).pack(fill='x',padx=15,pady=5);row2=tk.Frame(center,bg=PANEL);row2.pack(fill='x',padx=10,pady=12);self.btn(row2,'● Gravar rota',self.toggle_record).pack(side='left',fill='x',expand=True,padx=3);self.btn(row2,'⚑ Stand',self.add_stand,'#ffd45b').pack(side='left',fill='x',expand=True,padx=3);self.btn(row2,'⌫ Limpar',self.clear,RED).pack(side='left',fill='x',expand=True,padx=3);tk.Label(center,text='Stand = pausa temporizada no fluxo da rota.\nSelecione uma linha para inserir após ela.',bg=PANEL,fg=MUTED,justify='center').pack(pady=6)
  right=self.panel(cols,'▤ ROTA');right.pack(side='left',fill='both',expand=True);self.count=tk.StringVar(value='Waypoints/ações: 0');tk.Label(right,textvariable=self.count,bg=PANEL,fg=CYAN,font=('Segoe UI',11,'bold')).pack(anchor='w',padx=10,pady=8);self.tree=ttk.Treeview(right,columns=('n','kind','detail','delay'),show='headings',height=14)
  for c,t,w in [('n','#',38),('kind','Tipo',90),('detail','Passo / duração',140),('delay','Delay',70)]:self.tree.heading(c,text=t);self.tree.column(c,width=w,anchor='center')
  self.tree.pack(fill='both',expand=True,padx=8,pady=4);row3=tk.Frame(right,bg=PANEL);row3.pack(fill='x',padx=6,pady=8)
  for text,fn in [('Carregar rota',self.load),('Salvar rota',self.save),('Remover',self.remove)]:self.btn(row3,text,fn).pack(side='left',expand=True,fill='x',padx=3)
  tk.Label(outer,textvariable=self.status,bg='#06101f',fg=GREEN,anchor='w',font=('Segoe UI',10)).pack(fill='x',pady=(10,0));tk.Label(outer,text='Nota: passos são relativos (tecla + tempo), não coordenadas absolutas X/Y/Z do mapa.',bg=BG,fg=MUTED).pack(anchor='w',pady=4)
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
   typ=a['type'];detail=(a.get('direction','')+' • '+str(a.get('duration',''))+'s') if typ=='move' else f'aguardar {a.get(\"wait\",5):g}s';self.tree.insert('','end',values=(i,'Movimento' if typ=='move' else 'Stand',detail,round(a.get('wait',0),2)))
  self.count.set(f'Waypoints/ações: {len(self.route)}')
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
     if self.stop_event.is_set():break
     try:
      if self.correct:self.target.activate();time.sleep(.08)
      if a['type']=='move':
       pyautogui.keyDown(a['direction'])
       try:self.stop_event.wait(max(.06,min(3,float(a['duration']))))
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
