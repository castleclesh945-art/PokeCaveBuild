import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import json, time, threading
from pynput import keyboard, mouse
from pynput.keyboard import Controller as KeyController, Key
from pynput.mouse import Controller as MouseController, Button

APP = "PokeCave External"
VERSION = "3.0"

SPECIAL = {"space":Key.space,"enter":Key.enter,"tab":Key.tab,"esc":Key.esc,
           "shift":Key.shift,"ctrl":Key.ctrl,"alt":Key.alt,"left":Key.left,
           "right":Key.right,"up":Key.up,"down":Key.down,"backspace":Key.backspace,
           "delete":Key.delete,"home":Key.home,"end":Key.end}

class CaveApp:
    def __init__(self, root):
        self.root=root
        root.title(f"{APP} v{VERSION}")
        root.geometry("850x650")
        root.minsize(780,590)
        self.events=[]; self.recording=False; self.playing=False
        self.last=0.0; self.stop_event=threading.Event()
        self.kctl=KeyController(); self.mctl=MouseController()
        self.lock=threading.RLock()
        self.repeat=tk.IntVar(value=0); self.speed=tk.DoubleVar(value=1.0)
        self.safe=tk.BooleanVar(value=True); self.status=tk.StringVar(value="Pronto — configure ou grave uma rota.")
        self._build()
        self.hot=keyboard.Listener(on_press=self.hotkey); self.hot.start()
        root.protocol("WM_DELETE_WINDOW",self.close)

    def _build(self):
        ttk.Label(self.root,text=APP,font=("Segoe UI",20,"bold")).pack(pady=(10,2))
        ttk.Label(self.root,text="Automação externa por eventos/waypoints; não injeta código nem lê memória do cliente.").pack()
        bar=ttk.Frame(self.root); bar.pack(pady=10)
        for text,cmd in [("● Gravar",self.start_record),("■ Parar gravação",self.stop_record),
                          ("▶ Executar rota",self.play),("■ Parada de emergência",self.stop_play)]:
            ttk.Button(bar,text=text,command=cmd).pack(side="left",padx=4)
        editor=ttk.LabelFrame(self.root,text="Adicionar waypoint / ação manual"); editor.pack(fill="x",padx=14,pady=5)
        ttk.Label(editor,text="Tipo").grid(row=0,column=0,padx=5,pady=5)
        self.kind=ttk.Combobox(editor,state="readonly",width=18,values=["Tecla por tempo","Esperar","Clique esquerdo","Clique direito"])
        self.kind.current(0); self.kind.grid(row=0,column=1,padx=5)
        ttk.Label(editor,text="Tecla/direção").grid(row=0,column=2,padx=5)
        self.keyvar=tk.StringVar(value="up")
        ttk.Combobox(editor,textvariable=self.keyvar,width=12,values=["up","down","left","right","w","a","s","d","space","enter"]).grid(row=0,column=3,padx=5)
        ttk.Label(editor,text="Duração (s)").grid(row=0,column=4,padx=5)
        self.duration=tk.DoubleVar(value=0.5)
        ttk.Spinbox(editor,from_=0.05,to=120,increment=0.05,width=8,textvariable=self.duration).grid(row=0,column=5,padx=5)
        ttk.Button(editor,text="＋ Inserir ação",command=self.add_manual).grid(row=0,column=6,padx=5)
        route=ttk.Frame(self.root); route.pack(fill="x",padx=14,pady=4)
        ttk.Button(route,text="Salvar rota",command=self.save).pack(side="left",padx=4)
        ttk.Button(route,text="Abrir rota",command=self.load).pack(side="left",padx=4)
        ttk.Button(route,text="Remover selecionado",command=self.remove).pack(side="left",padx=4)
        ttk.Button(route,text="Mover ↑",command=lambda:self.move(-1)).pack(side="left",padx=4)
        ttk.Button(route,text="Mover ↓",command=lambda:self.move(1)).pack(side="left",padx=4)
        ttk.Button(route,text="Limpar tudo",command=self.clear).pack(side="left",padx=4)
        opts=ttk.LabelFrame(self.root,text="Execução"); opts.pack(fill="x",padx=14,pady=6)
        ttk.Label(opts,text="Repetições (0 = infinito)").grid(row=0,column=0,padx=8,pady=6)
        ttk.Spinbox(opts,from_=0,to=9999,width=9,textvariable=self.repeat).grid(row=0,column=1)
        ttk.Label(opts,text="Multiplicador de tempo").grid(row=0,column=2,padx=8)
        ttk.Spinbox(opts,from_=0.2,to=5.0,increment=0.1,width=9,textvariable=self.speed).grid(row=0,column=3)
        ttk.Checkbutton(opts,text="Intervalo de segurança",variable=self.safe).grid(row=0,column=4,padx=8)
        ttk.Label(self.root,textvariable=self.status,wraplength=810).pack(pady=5)
        self.list=tk.Listbox(self.root,height=17,selectmode="extended",font=("Consolas",9))
        self.list.pack(fill="both",expand=True,padx=14,pady=5)
        ttk.Label(self.root,text="Atalhos globais: F8 gravar • F9 parar gravação • F10 executar • F12 parar execução").pack(pady=7)

    def ui(self,fn):
        try:self.root.after(0,fn)
        except tk.TclError:pass
    def hotkey(self,key):
        if key==Key.f8:self.ui(self.start_record)
        elif key==Key.f9:self.ui(self.stop_record)
        elif key==Key.f10:self.ui(self.play)
        elif key==Key.f12:self.ui(self.stop_play)
    def keyname(self,k):
        try:return k.char if k.char else str(k).replace("Key.","")
        except:return str(k).replace("Key.","")
    def add_event(self,e):
        if not self.recording:return
        now=time.monotonic()
        e["dt"]=max(0,now-self.last); self.last=now
        with self.lock:self.events.append(e); idx=len(self.events)
        self.ui(lambda:self.list.insert("end",f"{idx:04d}  {e}"))
    def start_record(self):
        if self.recording or self.playing:return
        with self.lock:self.events=[]
        self.list.delete(0,"end"); self.recording=True; self.last=time.monotonic()
        self.kl=keyboard.Listener(on_press=self.kdown,on_release=self.kup)
        self.ml=mouse.Listener(on_click=self.click); self.kl.start(); self.ml.start()
        self.status.set("GRAVANDO. F9 ou botão encerra; teclas F8/F9/F10/F12 são reservadas.")
    def kdown(self,k):
        if k in (Key.f8,Key.f9,Key.f10,Key.f12):return
        self.add_event({"type":"down","key":self.keyname(k)})
    def kup(self,k):
        if k in (Key.f8,Key.f9,Key.f10,Key.f12):return
        self.add_event({"type":"up","key":self.keyname(k)})
    def click(self,x,y,b,pressed):
        if pressed:self.add_event({"type":"click","x":int(x),"y":int(y),"button":str(b).split(".")[-1]})
    def stop_record(self):
        if not self.recording:return
        self.recording=False
        for obj in (getattr(self,"kl",None),getattr(self,"ml",None)):
            try:obj.stop()
            except:pass
        self.status.set(f"Gravação finalizada — {len(self.events)} eventos.")
    def add_manual(self):
        typ=self.kind.get(); dur=max(.05,float(self.duration.get()))
        if typ=="Esperar": e={"type":"wait","seconds":dur,"dt":0}
        elif typ.startswith("Tecla"):
            key=self.keyvar.get().strip().lower()
            if not key:messagebox.showwarning("Waypoint","Informe uma tecla/direção.");return
            e={"type":"hold","key":key,"seconds":dur,"dt":0}
        else:
            e={"type":"click_manual","button":"left" if "esquerdo" in typ else "right","seconds":dur,"dt":0}
        self.events.append(e); self.refresh(); self.status.set("Waypoint inserido. Clique em Executar para testar.")
    def refresh(self):
        self.list.delete(0,"end")
        for i,e in enumerate(self.events):self.list.insert("end",f"{i+1:04d}  {e}")
    def remove(self):
        sel=list(self.list.curselection())
        if not sel:return
        for i in reversed(sel):del self.events[i]
        self.refresh()
    def move(self,delta):
        sel=self.list.curselection()
        if len(sel)!=1:return
        i=sel[0]; j=i+delta
        if 0<=j<len(self.events):
            self.events[i],self.events[j]=self.events[j],self.events[i]
            self.refresh();self.list.selection_set(j)
    def play(self):
        if self.recording:self.stop_record()
        if self.playing or not self.events:return
        try:n=max(0,int(self.repeat.get())); speed=max(.2,min(5.0,float(self.speed.get()))); safe=bool(self.safe.get())
        except Exception:messagebox.showerror("Configuração","Repetições ou velocidade inválidas.");return
        with self.lock: route=[dict(e) for e in self.events]
        self.playing=True;self.stop_event.clear()
        self.status.set("Executando rota — F12 interrompe imediatamente.")
        threading.Thread(target=self.worker,args=(route,n,speed,safe),daemon=True).start()
    def wait(self,seconds):
        return self.stop_event.wait(max(0,seconds))
    def worker(self,route,n,speed,safe):
        try:
            loops=0
            while not self.stop_event.is_set() and (n==0 or loops<n):
                for e in route:
                    if self.stop_event.is_set():break
                    self.wait(min(10,max(0,e.get("dt",0))*speed))
                    typ=e.get("type")
                    if typ in ("down","up"):
                        key=self.resolve(e["key"])
                        if key is not None:(self.kctl.press if typ=="down" else self.kctl.release)(key)
                    elif typ=="click":
                        self.mctl.position=(e["x"],e["y"])
                        btn={"left":Button.left,"right":Button.right,"middle":Button.middle}.get(e.get("button"),Button.left)
                        self.mctl.click(btn)
                    elif typ=="wait":self.wait(float(e.get("seconds",1))*speed)
                    elif typ=="hold":
                        key=self.resolve(e["key"])
                        if key is not None:
                            self.kctl.press(key);self.wait(float(e.get("seconds",.5))*speed);self.kctl.release(key)
                    elif typ=="click_manual":
                        btn=Button.left if e.get("button")=="left" else Button.right
                        self.mctl.click(btn)
                        self.wait(float(e.get("seconds",.2))*speed)
                    if safe and self.stop_event.wait(.025):break
                loops+=1
            msg="Execução parada pelo usuário." if self.stop_event.is_set() else "Rota concluída."
            self.ui(lambda:self.status.set(msg))
        except Exception as ex:self.ui(lambda:messagebox.showerror("Erro na execução",str(ex)))
        finally:
            self.playing=False
            # Release common movement keys to avoid stuck input if stopped mid-route.
            for k in ("up","down","left","right","w","a","s","d"):
                try:self.kctl.release(self.resolve(k))
                except:pass
    def resolve(self,s):
        s=str(s).lower()
        if s in SPECIAL:return SPECIAL[s]
        if len(s)==1:return s
        return getattr(Key,s,None)
    def stop_play(self):
        self.stop_event.set();self.status.set("Parada solicitada…")
    def save(self):
        p=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("Rotas PokeCave","*.json")])
        if p:
            with open(p,"w",encoding="utf-8") as f:json.dump({"app":APP,"version":VERSION,"events":self.events},f,ensure_ascii=False,indent=2)
            self.status.set("Rota exportada em JSON.")
    def load(self):
        p=filedialog.askopenfilename(filetypes=[("Rotas PokeCave","*.json"),("JSON legado","*.json")])
        if not p:return
        try:
            with open(p,encoding="utf-8") as f:d=json.load(f)
            self.events=d if isinstance(d,list) else d.get("events",[])
            if not isinstance(self.events,list):raise ValueError("Formato de rota inválido")
            self.refresh();self.status.set(f"Rota importada: {len(self.events)} ações.")
        except Exception as ex:messagebox.showerror("Falha ao abrir rota",str(ex))
    def clear(self):
        if self.recording or self.playing:return
        self.events=[];self.refresh();self.status.set("Rota limpa.")
    def close(self):
        self.stop_event.set()
        if self.recording:self.stop_record()
        try:self.hot.stop()
        except:pass
        self.root.destroy()

if __name__=="__main__":
    root=tk.Tk(); app=CaveApp(root); root.mainloop()
