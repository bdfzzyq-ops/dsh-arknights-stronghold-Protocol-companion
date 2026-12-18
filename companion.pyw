import os, shutil, subprocess, time, zipfile, threading, queue
from pathlib import Path
from tkinter import Tk, StringVar, ttk, PhotoImage
from tkinter.filedialog import askopenfilename, asksaveasfilename

def discover():
    for drive in 'CDEFGHI':
        for base in ('Program Files/Netease','Program Files','Netease',''):
            for folder in ('MuMuPlayer/nx_main','MuMuPlayer/nx_device/*/shell','MuMu/nx_main','MuMu Player 12/shell','MuMuPlayer-12.0/shell','MuMu/nx_device/*/shell','MuMu/emulator/nemu/vmonitor/bin'):
                for file in Path(drive+':/',base).glob(folder+'/adb.exe'):
                    return str(file)
    return shutil.which('adb') or ''

def capture(exe, port):
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError('请填写 MuMu 的 ADB 端口')
    device = '127.0.0.1:'+port
    def run(*args):
        return subprocess.run([exe,*args],capture_output=True,timeout=12,check=True,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).stdout
    run('connect',device)
    def read(*args):
        return run('-s',device,*args)
    if read('get-state').strip()!=b'device':
        raise ValueError('设备未就绪')
    windows=read('shell','dumpsys','window').splitlines()
    if not any(b'mCurrentFocus=' in line and b'com.hypergryph.arknights/' in line for line in windows):
        raise ValueError('请将官服明日方舟切到 MuMu 前台')
    data=read('exec-out','screencap','-p')
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('截图格式异常')
    return data

def export(path, shots):
    with zipfile.ZipFile(path,'w') as out:
        for i,(label,data) in enumerate(shots,1):
            out.writestr(f'{i:02d}-{label}.png',data)

def main():
    app=Tk()
    app.title('卫戍协议  /  MuMu 只读采集')
    frame=ttk.Frame(app,padding=18)
    frame.pack()
    exe=StringVar(value=discover())
    port=StringVar(value='16384')
    status=StringVar(value='请在 MuMu 前台打开官服游戏。截图可能包含昵称与 UID，分享前请检查。')
    def row():
        f=ttk.Frame(frame)
        f.pack(fill='x',pady=5)
        return f
    f=row()
    ttk.Label(f,text='ADB').pack(side='left')
    ttk.Entry(f,textvariable=exe,width=54).pack(side='left',padx=8)
    def browse():
        p=askopenfilename(filetypes=[('ADB','*adb.exe')])
        if p: exe.set(p)
    ttk.Button(f,text='选择文件',command=browse).pack(side='left')
    f=row()
    ttk.Label(f,text='本机端口').pack(side='left')
    ttk.Entry(f,textvariable=port,width=7).pack(side='left',padx=6)
    kind=ttk.Combobox(f,state='readonly',values=['活动主页','好友邀请','房间待准备','策略选择','商店','部署','队友信息','结算','其他'])
    kind.current(0)
    kind.pack(side='left')
    shots=[]
    results=queue.Queue()
    preview=ttk.Label(frame)
    preview.pack()
    def poll():
        if results.empty():
            app.after(80,poll)
            return
        button.configure(state='normal')
        label,data=results.get()
        if isinstance(data,Exception):
            status.set(str(data)[:100] if isinstance(data,ValueError) else '连接失败，请检查 ADB 路径、端口和 MuMu 的调试授权')
            return
        try:
            pic=PhotoImage(data=data)
            preview.image=pic.subsample(max(1,(pic.width()+599)//600))
            preview.configure(image=preview.image)
        except Exception:
            status.set('截图解码失败')
            return
        shots.append((label,data))
        status.set(f'已收集 {len(shots)} 张 · {label} · {pic.width()} × {pic.height()} · 关闭前请导出')
    def take():
        path,num,label=exe.get(),port.get(),kind.get()
        def worker():
            try: data=capture(path,num)
            except Exception as e: data=e
            results.put((label,data))
        button.configure(state='disabled')
        status.set('正在读取 MuMu 画面…')
        threading.Thread(target=worker,daemon=True).start()
        app.after(80,poll)
    button=ttk.Button(f,text='连接并截图',command=take)
    button.pack(side='right')
    ttk.Label(frame,textvariable=status,wraplength=530).pack(pady=10)
    def save():
        if not shots:
            status.set('请先采集画面')
            return
        path=asksaveasfilename(defaultextension='.zip',initialfile='MuMu-'+time.strftime('%H%M%S')+'.zip')
        if path:
            try: export(path,shots)
            except OSError: status.set('无法写入，请换一个保存位置')
            else: status.set('已导出原图，请检查隐私后再分享')
    ttk.Button(frame,text='导出截图 ZIP',command=save).pack()
    app.mainloop()

if __name__=='__main__': main()
