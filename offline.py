import tkinter as tk
from tkinter import ttk, filedialog
from PIL import Image, ImageTk
from replay import BASE,preview
from read_cards import RapidOCR,read_cards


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
    def load(path):
        if not path:
            return
        table.delete(*table.get_children())
        image.configure(image='')
        status.set('读取中…')
        app.update_idletasks()
        try:
            with Image.open(path) as im:
                shown,_=preview(im)
                rows=read_cards(im,ocr)
                shown.thumbnail((880,495))
                image.pic=ImageTk.PhotoImage(shown)
                image.configure(image=image.pic)
                status.set(f'{im.width} × {im.height}   ·   '+('请核对识别结果，未发送操作' if rows else '未确认四卡商店'))
                for c in rows:
                    table.insert('',tk.END,values=(c['idx']+1,c['name'],c['cost'],c['confidence'],str(c['point'])))
        except Exception as exc:
            status.set(str(exc)[:70])
    ttk.Button(bar,text='打开截图',command=lambda:load(filedialog.askopenfilename())).pack(side='left')
    ttk.Button(bar,text='示例',command=lambda:load(BASE/'sample.png')).pack(side='left')
    ttk.Label(bar,textvariable=status).pack(side='right')
    load(BASE/'sample.png')
    app.mainloop()

if __name__=='__main__':
    main()
