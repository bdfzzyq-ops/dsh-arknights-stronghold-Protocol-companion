"""点四个角记录格子坐标；格子编号自己输入，底图可滚轮缩放、中键拖动。

    python tools/pick4.py --src shots/grid10_clean.png \
        --out docs/maps/M_sand01_dev/picks_ground.jsonl --layer ground --k 1 --j 1

操作：
    左键        加一个角；点满 4 个自动存盘
    右键        撤销当前格最后一个角
    滚轮        以光标为中心缩放
    中键拖动    平移底图
    Tab         切换性质
    Enter       用当前 k/j 存盘（4 点齐了才生效）
    Backspace   删除上一个已存格
    Esc         退出
"""
import argparse
import json
import math
import os
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

NATURES = ["ground", "high", "obstacle", "gate_red", "gate_blue",
           "bench_unit", "bench_equip", "none"]
COLORS = {
    "ground": "#5cd6a4",
    "high": "#5cc8ff",
    "obstacle": "#ffb347",
    "gate_red": "#ff5c5c",
    "gate_blue": "#38e1ff",
    "bench_unit": "#ffe14d",
    "bench_equip": "#c77dff",
    "none": "#969696",
}
LABELS = {
    "ground": "地面",
    "high": "高台",
    "obstacle": "障碍",
    "gate_red": "红门",
    "gate_blue": "蓝门",
    "bench_unit": "干员整备区",
    "bench_equip": "装备整备区",
    "none": "无",
}
VIEW_W, VIEW_H = 1500, 820
FIT_SCALE = min(VIEW_W / 1920, VIEW_H / 1080)


def order_quad(pts):
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return sorted(pts, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))


class Picker:
    def __init__(self, root, src, out, layer, k, j, nature):
        self.root = root
        self.out = out
        self.layer = layer
        self.saved = []
        self.pending = []
        self.img = Image.open(src).convert("RGB")
        self.iw, self.ih = self.img.size
        self.zoom = FIT_SCALE
        self.off = [ (self.iw * self.zoom - VIEW_W) / 2, (self.ih * self.zoom - VIEW_H) / 2 ]

        bar = tk.Frame(root)
        bar.pack(side="top", fill="x", padx=6, pady=4)
        tk.Label(bar, text="k").pack(side="left")
        self.e_k = tk.Entry(bar, width=4)
        self.e_k.insert(0, str(k))
        self.e_k.pack(side="left")
        tk.Label(bar, text="j").pack(side="left")
        self.e_j = tk.Entry(bar, width=4)
        self.e_j.insert(0, str(j))
        self.e_j.pack(side="left")
        tk.Label(bar, text="性质").pack(side="left")
        self.v_nat = tk.StringVar(value=LABELS.get(nature, nature))
        ttk.Combobox(bar, textvariable=self.v_nat, values=list(LABELS.values()), width=12,
                     state="readonly").pack(side="left")
        self.autonext = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="存完 k+1", variable=self.autonext).pack(side="left", padx=6)

        self.canvas = tk.Canvas(root, width=VIEW_W, height=VIEW_H, bg="#101010",
                                highlightthickness=0)
        self.canvas.pack(side="top")
        self.status = tk.Label(root, anchor="w", font=("Consolas", 11), justify="left")
        self.status.pack(side="bottom", fill="x")

        self.canvas.bind("<Button-1>", self.on_click)
        self.canvas.bind("<Button-3>", self.on_right)
        self.canvas.bind("<Button-2>", self.pan_start)
        self.canvas.bind("<B2-Motion>", self.pan_move)
        self.canvas.bind("<MouseWheel>", self.on_wheel)
        self.canvas.bind("<Motion>", self.on_move)
        root.bind("<Tab>", self.focus_next)
        root.bind("<Return>", lambda e: self.commit())
        root.bind("<BackSpace>", self.drop_last)
        root.bind("<Escape>", lambda e: root.destroy())

        self.render()

    # ---------- 坐标 ----------
    def c2i(self, cx, cy):
        return ((cx + self.off[0]) / self.zoom, (cy + self.off[1]) / self.zoom)

    def i2c(self, ix, iy):
        return (ix * self.zoom - self.off[0], iy * self.zoom - self.off[1])

    # ---------- 绘制 ----------
    def render(self):
        crop = self.img.crop((
            self.off[0] / self.zoom, self.off[1] / self.zoom,
            (self.off[0] + VIEW_W) / self.zoom, (self.off[1] + VIEW_H) / self.zoom,
        ))
        shown = crop.resize((VIEW_W, VIEW_H), Image.LANCZOS)
        draw = ImageDraw.Draw(shown)
        for item in self.saved:
            pts = [self.i2c(x, y) for x, y in item["pts"]]
            if len(pts) >= 4:
                draw.polygon(pts, outline=COLORS.get(item["nature"], "#969696"))
                cx = sum(p[0] for p in pts) / len(pts)
                cy = sum(p[1] for p in pts) / len(pts)
                draw.text((cx - 12, cy - 6), f"{item['k']},{item['j']}",
                          fill="#ffffff")
        for x, y in self.pending:
            cx, cy = self.i2c(x, y)
            draw.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill="#ff00ff")
        self.tk_img = ImageTk.PhotoImage(shown)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_img)
        self.refresh()

    def refresh(self, msg="", cursor=None):
        cur = ""
        if cursor:
            cur = f"   光标所在 图坐标 ({cursor[0]:.1f},{cursor[1]:.1f})"
        self.status.config(
            text=(f"层 {self.layer}   k={self.e_k.get()} j={self.e_j.get()} "
                  f"性质 {self.v_nat.get()}   已存 {len(self.saved)} 格   "
                  f"当前点 {len(self.pending)}/4   缩放 {self.zoom:.2f}{cur}\n"
                  f"左键加点 / 右键撤销 / 滚轮缩放 / 中键拖动 / Tab 换输入框 / "
                  f"Enter 存盘 / Backspace 删上一格 / Esc 退出")
        )

    # ---------- 事件 ----------
    def on_move(self, event):
        self.refresh(cursor=self.c2i(event.x, event.y))

    def on_click(self, event):
        self.pending.append(self.c2i(event.x, event.y))
        if len(self.pending) >= 4:
            self.commit()
        else:
            self.render()

    def on_right(self, event):
        if self.pending:
            self.pending.pop()
        self.render()

    def on_wheel(self, event):
        ix, iy = self.c2i(event.x, event.y)
        factor = 1.25 if event.delta > 0 else 0.8
        self.zoom = max(0.2, min(8.0, self.zoom * factor))
        self.off = [ix * self.zoom - event.x, iy * self.zoom - event.y]
        self.render()

    def pan_start(self, event):
        self._pan = (event.x, event.y, self.off[0], self.off[1])

    def pan_move(self, event):
        dx = event.x - self._pan[0]
        dy = event.y - self._pan[1]
        self.off = [self._pan[2] - dx, self._pan[3] - dy]
        self.render()

    def focus_next(self, event):
        (self.e_j if self.root.focus_get() is self.e_k else self.e_k).focus_set()
        return "break"

    def commit(self):
        if len(self.pending) < 4:
            self.refresh("还差角点，先点满 4 个")
            return
        try:
            k = int(self.e_k.get())
            j = int(self.e_j.get())
        except ValueError:
            self.refresh("k / j 必须是整数")
            return
        NAT = next((kk for kk, vv in LABELS.items() if vv == self.v_nat.get()), "ground")
        quad = order_quad(self.pending[:])
        item = {"k": k, "j": j, "nature": NAT, "layer": self.layer,
                "pts": [[round(x, 1), round(y, 1)] for x, y in quad]}
        self.saved.append(item)
        os.makedirs(os.path.dirname(self.out) or ".", exist_ok=True)
        with open(self.out, "a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
        self.pending = []
        if self.autonext.get():
            self.e_k.delete(0, "end")
            self.e_k.insert(0, str(k + 1))
        self.render()

    def drop_last(self, event=None):
        if not self.saved:
            return
        self.saved.pop()
        with open(self.out, "w", encoding="utf-8") as f:
            for it in self.saved:
                f.write(json.dumps(it, ensure_ascii=False) + "\n")
        self.render()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="shots/grid10_clean.png")
    ap.add_argument("--out", default="docs/maps/M_sand01_dev/picks_ground.jsonl")
    ap.add_argument("--layer", default="ground")
    ap.add_argument("--k", type=int, default=1)
    ap.add_argument("--j", type=int, default=1)
    ap.add_argument("--nature", default="ground")
    args = ap.parse_args()
    if not os.path.exists(args.src):
        raise SystemExit(f"底图不存在：{args.src}")

    root = tk.Tk()
    root.title(f"点四角 — {args.layer}")
    picker = Picker(root, args.src, args.out, args.layer, args.k, args.j, args.nature)
    if os.path.exists(args.out):
        keep = []
        with open(args.out, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    keep.append(json.loads(line))
        picker.saved = keep
        picker.render()
    root.mainloop()
    print(f"共 {len(picker.saved)} 格 -> {args.out}")


if __name__ == "__main__":
    main()
