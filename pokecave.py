import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import json, time, threading
from pynput import keyboard, mouse
from pynput.keyboard import Controller as KeyController, Key
from pynput.mouse import Controller as MouseController, Button

APP = "PokeCave External"
VERSION = "2.0"
class Bot:
    def __init__(self, root):
        self.root=root; root.title(f"{APP} v{VERSION}"); root.geometry("610x510"); root.resizable(False,False)
        self.events=[]; self.recording=False; self.playing=False; self.last=0; self.kctl=KeyController(); self.mctl=MouseController()
        self.stop_event=threading.Event(); self.kmap={}
        ttk.Label(root,text=APP,font=("Segoe UI",18,"bold")).pack(pady=8)
        ttk.Label(root,text="Gravador/reprodutor externo de rotas e teclas (não injeta no cliente nem lê memória).").pack()
        f=ttk.Frame(root); f.pack(pady=8)
        ttk.Button(f,text="● Gravar",command=self.start_record).grid(row=0,column=0,padx=5)
        ttk.Button(f,text="■ Parar gravação",command=self.stop_record).grid(row=0,column=1,padx=5)
        ttk.Button(f,text="▶ Executar",command=self.play).grid(row=0,column=2,padx=5)
        ttk.Button(f,text="Parar bot",command=self.stop_play).grid(row=0,column=3,padx=5)
        f2=ttk.Frame(root); f2.pack(pady=4)
        ttk.Button(f2,text="Salvar rota",command=self.save).grid(row=0,column=0,padx=5)
        ttk.Button(f2,text="Carregar rota",command=self.load).grid(row=0,column=1,padx=5)
        ttk.Button(f2,text="Limpar",command=self.clear).grid(row=0,column=2,padx=5)
        opts=ttk.LabelFrame(root,text="Configuração"); opts.pack(fill="x",padx=18,pady=8)
        self.repeat=tk.IntVar(value=1); self.delay=tk.DoubleVar(value=1.0); self.safe=tk.BooleanVar(value=True)
        ttk.Label(opts,text="Repetições (0 = infinito):").grid(row=0,column=0,padx=8,pady=6)
        ttk.Spinbox(opts,from_=0,to=999,width=8,textvariable=self.repeat).grid(row=0,column=1)
        ttk.Label(opts,text="Velocidade (multiplicador):").grid(row=0,column=2,padx=8)
        ttk.Spinbox(opts,from_=0.2,to=5.0,increment=0.1,width=8,textvariable=self.delay).grid(row=0,column=3)
        ttk.Checkbutton(opts,text="Pausas de segurança entre ações",variable=self.safe).grid(row=1,column=0,columnspan=3,sticky="w",padx=8)
        self.status=tk.StringVar(value="Pronto. Clique Gravar e use as setas/teclas no jogo.")
        ttk.Label(root,textvariable=self.status,wraplength=560).pack(pady=6)
        self.list=tk.Listbox(root,height=12,width=78); self.list.pack(padx=15,pady=5)
        ttk.Label(root,text="F8 inicia gravação • F9 encerra • F10 executa • F12 interrompe").pack(pady=5)
        self.hot=keyboard.Listener(on_press=self.hotkey); self.hot.start()
        self.root.protocol("WM_DELETE_WINDOW",self.close)
    def hotkey(self,key):
        try:
            if key==Key.f8: self.root.after(0,self.start_record)
            elif key==Key.f9: self.root.after(0,self.stop_record)
            elif key==Key.f10: self.root.after(0,self.play)
            elif key==Key.f12: self.root.after(0,self.stop_play)
        except: pass
    def add(self,e):
        if not self.recording:return
        now=time.monotonic(); e["dt"]=max(0,now-self.last); self.last=now; self.events.append(e)
        self.root.after(0,lambda:self.list.insert("end",str(e)))
    def start_record(self):
        if self.recording or self.playing:return
        self.events=[]; self.list.delete(0,"end"); self.recording=True; self.last=time.monotonic()
        self.kl=keyboard.Listener(on_press=self.kdown,on_release=self.kup); self.ml=mouse.Listener(on_click=self.click)
        self.kl.start(); self.ml.start(); self.status.set("GRAVANDO — F9 ou botão para parar.")
    def kdown(self,k):
        if k in (Key.f8,Key.f9,Key.f10,Key.f12): return
        name=self.keyname(k); self.add({"type":"down","key":name})
    def kup(self,k):
        if k in (Key.f8,Key.f9,Key.f10,Key.f12): return
        self.add({"type":"up","key":self.keyname(k)})
    def keyname(self,k):
        try:return k.char if k.char else str(k).replace("Key.","")
        except:return str(k).replace("Key.","")
    def click(self,x,y,b,pressed):
        if pressed:self.add({"type":"click","x":x,"y":y,"button":str(b).split(".")[-1]})
    def stop_record(self):
        if not self.recording:return
        self.recording=False
        try:self.kl.stop(); self.ml.stop()
        except:pass
        self.status.set(f"Gravação concluída: {len(self.events)} ações.")
    def play(self):
        if self.recording:self.stop_record()
        if self.playing or not self.events:return
        self.playing=True; self.stop_event.clear(); threading.Thread(target=self.worker,daemon=True).start()
    def worker(self):
        n=self.repeat.get()
        try:
            loops=0
            while not self.stop_event.is_set() and (n==0 or loops<n):
                for e in self.events:
                    if self.stop_event.is_set():break
                    time.sleep(min(5,e.get("dt",0))*max(.1,self.delay.get()))
                    typ=e["type"]
                    if typ in ("down","up"):
                        k=self.resolve(e["key"])
                        if k is not None:
                            (self.kctl.press if typ=="down" else self.kctl.release)(k)
                    elif typ=="click":
                        self.mctl.position=(e["x"],e["y"])
                        btn={"left":Button.left,"right":Button.right,"middle":Button.middle}.get(e["button"],Button.left)
                        self.mctl.click(btn)
                    if self.safe.get():time.sleep(.03)
                loops+=1
            self.root.after(0,lambda:self.status.set("Execução interrompida." if self.stop_event.is_set() else "Execução concluída."))
        except Exception as ex:self.root.after(0,lambda:messagebox.showerror("Erro",str(ex)))
        finally:self.playing=False
    def resolve(self,s):
        specials={"space":Key.space,"enter":Key.enter,"tab":Key.tab,"esc":Key.esc,"shift":Key.shift,"ctrl":Key.ctrl,"alt":Key.alt,"left":Key.left,"right":Key.right,"up":Key.up,"down":Key.down,"backspace":Key.backspace}
        return specials.get(s.lower(),s if len(s)==1 else getattr(Key,s.lower(),None))
    def stop_play(self):self.stop_event.set(); self.status.set("Solicitando parada…")
    def save(self):
        p=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("Rotas JSON","*.json")])
        if p:
            with open(p,"w",encoding="utf-8") as f:json.dump({"app":APP,"version":VERSION,"events":self.events},f,ensure_ascii=False,indent=2)
            self.status.set("Rota salva.")
    def load(self):
        p=filedialog.askopenfilename(filetypes=[("Rotas JSON","*.json")])
        if p:
            try:
                d=json.load(open(p,encoding="utf-8")); self.events=d.get("events",d if isinstance(d,list) else [])
                self.list.delete(0,"end")
                for e in self.events:self.list.insert("end",str(e))
                self.status.set(f"Rota carregada: {len(self.events)} ações.")
            except Exception as ex:messagebox.showerror("Falha ao carregar",str(ex))
    def clear(self):
        if self.recording or self.playing:return
        self.events=[];self.list.delete(0,"end");self.status.set("Rota limpa.")
    def close(self):
        self.stop_event.set()
        try:self.hot.stop()
        except:pass
        self.root.destroy()
if __name__=="__main__":
    r=tk.Tk(); Bot(r); r.mainloop()
