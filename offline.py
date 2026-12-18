import io
import runpy
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import ttk, filedialog
from PIL import Image, ImageTk
from replay import BASE,preview
from read_cards import RapidOCR,read_cards,read_funds


def capture_frame():
    api = runpy.run_path(str(Path(__file__).with_name('companion.pyw')))
    exe = api['discover']()
    if not exe:
        raise ValueError('未找到 MuMu ADB，请使用独立采集工具选择路径')
    return io.BytesIO(api['capture'](exe, '16384'))


def main():
    app=tk.Tk()
    app.title('卫戍协议 · 离线回放')
    app.configure(bg='#102029')
    bar=ttk.Frame(app,padding=10)
    bar.pack(fill='x')
    status=tk.StringVar(value='只读预览')
    image=ttk.Label(app)
    image.pack()
    table=ttk.Treeview(app,columns=('slot','name','cost','score','point'),show='headings',height=4)
    for key,label in zip(table['columns'],['卡位','文字识别','费用','最低置信度','原图坐标']):
        table.heading(key,text=label)
        table.column(key,width=170,anchor='center')
    table.pack(fill='x')
    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
    worker = ThreadPoolExecutor(max_workers=1)
    def clear():
        table.delete(*table.get_children())
        image.configure(image='')
        image.pic = None

    def take():
        clear()
        status.set('正在读取 MuMu 前台…')
        buttons = [w for w in bar.winfo_children() if isinstance(w, ttk.Button)]
        for button in buttons:
            button.state(['disabled'])
        future = worker.submit(capture_frame)
        def finish():
            if not future.done():
                app.after(100, finish)
                return
            try:
                with future.result() as frame:
                    load(frame)
            except ValueError as exc:
                status.set(str(exc))
            except Exception:
                status.set('读取失败，请检查 MuMu 端口 16384 和调试授权')
            finally:
                for button in buttons:
                    button.state(['!disabled'])
        app.after(100, finish)

    def load(path):
        if not path:
            return
        clear()
        status.set('读取中…')
        app.update_idletasks()
        try:
            with Image.open(path) as im:
                shown,_=preview(im)
                rows=read_cards(im,ocr)
                funds = read_funds(im, ocr) if rows else None
                balance = str(funds) if funds is not None else '未知'
                shown.thumbnail((880,495))
                image.pic=ImageTk.PhotoImage(shown)
                image.configure(image=image.pic)
                status.set(f'{im.width} × {im.height}   ·   资金估读 {balance}   ·   '+('请核对识别结果，未发送操作' if rows else '未确认四卡商店'))
                for c in rows:
                    table.insert('',tk.END,values=(c['idx']+1,c['name'],c['cost'],c['confidence'],str(c['point'])))
        except Exception as exc:
            status.set(str(exc)[:70])
    ttk.Button(bar,text='打开截图',command=lambda:load(filedialog.askopenfilename())).pack(side='left')
    ttk.Button(bar,text='示例',command=lambda:load(BASE/'sample.png')).pack(side='left')
    ttk.Button(bar,text='独立样例',command=lambda:load(BASE/'stock.png')).pack(side='left')
    ttk.Button(bar,text='读取 MuMu',command=take).pack(side='left')
    ttk.Label(bar,textvariable=status).pack(side='right')
    load(BASE/'sample.png')
    try:
        app.mainloop()
    finally:
        worker.shutdown(wait=False, cancel_futures=True)

if __name__=='__main__':
    main()
