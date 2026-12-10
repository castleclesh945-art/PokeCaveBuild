"""Record and repeat actions in the selected foreground client."""
import re
import threading
import time
import tkinter as tk

try:
    from pynput import mouse
except ImportError:
    mouse = None


RESERVED = {'f5','f6','f7','f8','f9','f10','f11'}
MOVEMENT = {'up','down','left','right','home','end','pageup','pagedown'}


class ActionWindow:
    def __init__(self,root,get_target,input_driver,status=None):
        self.root=root
        self.get_target=get_target
        self.input=input_driver
        self.window=tk.Toplevel(root)
        self.window.title('Ações')
        self.window.geometry('390x212')
        self.window.resizable(False,False)
        self.window.protocol('WM_DELETE_WINDOW',self.window.withdraw)
        self.status=status or tk.StringVar(value='Nenhuma sequência gravada.')
        self.recording=False
        self.closed=False
        self.events=[]
        self.keys_down=set()
        self.worker=None
        self.listener=None
        self.stop_event=threading.Event()
        tk.Label(self.window,textvariable=self.status,wraplength=318,justify='left').pack(fill='x',padx=10,pady=(10,6))
        row=tk.Frame(self.window)
        row.pack(fill='x',padx=10)
        tk.Button(row,text='Gravar / encerrar F6',command=self.toggle_record).pack(side='left',expand=True,fill='x')
        tk.Button(row,text='Rodar / parar F5',command=self.toggle_play).pack(side='left',expand=True,fill='x')
        editor=tk.Frame(self.window)
        editor.pack(fill='x',padx=10,pady=(8,0))
        self.commands=tk.StringVar()
        self.interval=tk.StringVar(value='1')
        tk.Label(editor,text='Teclas, ex.: F1 F2 F3').grid(row=0,column=0,sticky='w')
        tk.Label(editor,text='Intervalo (s)').grid(row=0,column=1,sticky='w')
        tk.Entry(editor,textvariable=self.commands,width=23).grid(row=1,column=0,sticky='ew',padx=(0,6))
        tk.Entry(editor,textvariable=self.interval,width=9).grid(row=1,column=1,sticky='w')
        tk.Button(editor,text='Usar teclas',command=self.use_keys).grid(row=1,column=2,padx=(6,0))
        editor.columnconfigure(0,weight=1)
        tk.Label(self.window,text='A repetição pausa quando o jogo perde o foco.',wraplength=318).pack(padx=10,pady=8)

    def use_keys(self):
        if self.recording or (self.worker and self.worker.is_alive()):
            self.status.set('Pare as ações antes de editar a sequência.')
            return
        target=self.get_target()
        if not target:
            self.status.set('Selecione o jogo primeiro.')
            return
        try:
            delay=float(self.interval.get().replace(',','.'))
            keys=[key.lower() for key in re.split(r'[\s,;]+',self.commands.get().strip()) if key]
            if not keys or len(keys)>100 or not .1<=delay<=60:
                raise ValueError('Informe as teclas e um intervalo de 0,1 a 60 segundos.')
            for key in keys:
                if key in RESERVED or key in MOVEMENT or key not in self.input.KEYBOARD_KEYS:
                    raise ValueError(f'Tecla indisponível para ações: {key.upper()}')
        except ValueError as error:
            self.status.set(str(error))
            return
        self.target=target
        self.events=[(index*delay,'key',key) for index,key in enumerate(keys)]
        self.length=len(keys)*delay
        self.status.set(f'{len(keys)} teclas prontas. F5 repete a sequência.')

    @staticmethod
    def name(key):
        name=getattr(key,'name',None)
        if name:
            return name.lower().replace('page_up','pageup').replace('page_down','pagedown')
        char=getattr(key,'char',None)
        return char.lower() if char and len(char)==1 and char.isascii() and char.isprintable() else None

    def show(self):
        self.window.deiconify()
        self.window.lift()

    def active(self):
        try:
            return self.target is self.get_target() and bool(self.target.isActive)
        except Exception:
            return False

    def toggle_record(self):
        if self.recording:
            self.recording=False
            if self.listener:
                self.listener.stop()
                self.listener=None
            self.length=max(.25,time.monotonic()-self.started)
            self.status.set(f'{len(self.events)} ações gravadas. F5 repete a sequência.')
            self.show()
            return
        if self.worker and self.worker.is_alive():
            self.status.set('Pare as ações antes de gravar uma nova sequência.')
            return
        self.target=self.get_target()
        if not self.target:
            self.status.set('Selecione o jogo primeiro.')
            return
        try:
            self.target.activate()
        except Exception:
            self.status.set('Não foi possível ativar a janela do jogo.')
            return
        self.events=[]
        self.keys_down.clear()
        self.started=time.monotonic()
        self.recording=True
        if mouse is not None:
            self.listener=mouse.Listener(on_click=self.on_click)
            self.listener.start()
        self.window.withdraw()

    def record_key(self,key,pressed):
        if not self.recording:
            return
        name=self.name(key)
        if name is None or name in RESERVED or name in MOVEMENT or name not in self.input.KEYBOARD_KEYS:
            return
        if not pressed:
            self.keys_down.discard(name)
        elif self.active() and name not in self.keys_down:
            self.keys_down.add(name)
            self.events.append((time.monotonic()-self.started,'key',name))

    def on_click(self,x,y,button,pressed):
        if pressed or not self.recording or not self.active():
            return
        name=getattr(button,'name',None)
        if name not in ('left','right'):
            return
        dx,dy=x-self.target.left,y-self.target.top
        if 0<=dx<self.target.width and 0<=dy<self.target.height:
            self.events.append((time.monotonic()-self.started,'click',(dx,dy,name)))

    def toggle_play(self):
        if self.worker and self.worker.is_alive():
            self.stop_event.set()
            self.status.set('Parando ações…')
            return
        if self.recording or not self.events:
            if not self.recording:
                self.status.set('Grave uma sequência antes de rodar.')
            return
        if self.target is not self.get_target():
            self.status.set('Selecione o jogo em que a sequência foi gravada.')
            return
        try:
            self.target.activate()
        except Exception:
            self.status.set('Não foi possível ativar a janela do jogo.')
            return
        self.window.withdraw()
        self.status.set('Ações: iniciando…')
        self.focus_notice=None
        self.stop_event.clear()
        self.worker=threading.Thread(target=self.replay,daemon=True)
        self.worker.start()

    def wait_active(self,seconds):
        # Pause the recording clock while another window has keyboard focus.
        remaining=max(0,seconds)
        while not self.stop_event.is_set():
            focused=self.active()
            if focused!=self.focus_notice:
                self.focus_notice=focused
                status='Ações em execução.' if focused else 'Ações aguardando o foco do jogo.'
                if not self.closed:
                    self.root.after(0,lambda text=status:self.status.set(text))
            if not focused:
                if self.stop_event.wait(.05):
                    break
                continue
            if remaining<=0:
                return True
            interval=min(.03,remaining)
            if self.stop_event.wait(interval):
                break
            remaining-=interval
        return False

    def replay(self):
        message='Ações paradas. F5 roda novamente.'
        try:
            while not self.stop_event.is_set():
                last=0
                for instant,kind,data in self.events:
                    if not self.wait_active(instant-last):
                        return
                    if not self.active():
                        if not self.wait_active(0):
                            return
                    if kind=='key':
                        self.input.keyDown(data,_pause=False)
                        try:
                            if self.stop_event.wait(.075):
                                return
                        finally:
                            self.input.keyUp(data,_pause=False)
                    else:
                        dx,dy,button=data
                        if dx<self.target.width and dy<self.target.height:
                            self.input.click(self.target.left+dx,self.target.top+dy,button=button,_pause=False)
                    last=instant
                if not self.wait_active(max(.15,self.length-last)):
                    return
        except Exception as error:
            message=f'Ações interrompidas: {error}'
        finally:
            if not self.closed:
                self.root.after(0,lambda: self.status.set(message))

    def close(self):
        self.closed=True
        self.recording=False
        self.stop_event.set()
        if self.listener:
            self.listener.stop()
            self.listener=None
