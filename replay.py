"""Offline previews only. No ADB access."""
import json
import numpy as np
from PIL import Image, ImageDraw
from prepare import BASE


def normalized(im):
    if im.width*9 != im.height*16:
        raise ValueError('需要横屏 16:9 原图，不支持黑边')
    return im.convert('RGB').resize((1280,720))


def shop(im):
    tasks=json.loads((BASE/'maa.json').read_text(encoding='utf8'))
    def roi(name):
        return tasks['StrongholdProtocol@'+name]['roi']
    x,y,w,h=roi('ShopCardsOcr')
    cy=roi('Roi@ShopCostY')[1]+roi('Roi@ShopCostY')[3]//2
    click_y=roi('Roi@ShopCardY')[1]
    # Compare only the gold rim, ignoring the price glyph and card art.
    def band(frame):
        rgb=np.asarray(frame,dtype=np.float32)
        return (rgb[cy-14:cy+15,:,0]-rgb[cy-14:cy+15,:,2]).clip(0,255)
    with Image.open(BASE/'sample.png') as ref:
        reference=band(normalized(ref))
        templates=[reference[:,x0-19:x0+20] for x0 in (528,690)]
    frame=normalized(im)
    stripe=band(frame)
    windows=np.lib.stride_tricks.sliding_window_view(stripe,39,axis=1)
    mask=np.abs(np.arange(-19,20))>=8
    errors=np.minimum.reduce([np.abs(windows-t[:,None,:])[:,:,mask].mean(axis=(0,2)) for t in templates])
    centers=[]
    for offset in errors.argsort():
        if errors[offset]>46:
            break
        cx=int(offset)+19
        # Exclude the leftmost upgrade button, which has the same badge.
        if x<cx<x+w and all(abs(cx-old)>60 for old in centers):
            centers.append(cx)
    centers.sort()
    # The upgrade badge turns grey when funds are below its cost.
    if len(centers)==5 and abs(centers[0]-387)<=6:
        centers=centers[1:]
    if len(centers)!=4 or any(abs(b-a-162)>5 for a,b in zip(centers,centers[1:])):
        return []
    if any(abs(cx-expected)>6 for cx,expected in zip(centers,(528,690,852,1014))):
        return []
    return [(round(cx*im.width/1280),round(click_y*im.height/720)) for cx in centers]


def preview(im,act=None):
    points=shop(im)
    result=im.convert('RGB')
    draw=ImageDraw.Draw(result)
    selected=None
    if act and act.get('kind')=='buy':
        idx=act.get('idx')
        if type(idx)!=int or not 0<=idx<len(points):
            raise ValueError('卡位无法确认')
        selected=idx
    for i,(x,y) in enumerate(points):
        r=im.width//50
        draw.ellipse((x-r,y-r,x+r,y+r),outline='yellow' if i==selected else 'cyan',width=4)
        draw.text((x,y),str(i+1),anchor='mm',font_size=r)
    return result,points


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('image',nargs='?',default=BASE/'sample.png')
    parser.add_argument('--decision',help='JSON output of policy.mjs')
    args=parser.parse_args()
    act=None
    if args.decision:
        with open(args.decision,encoding='utf-8-sig') as source:
            act=json.load(source)['act']
    result,points=preview(Image.open(args.image),act)
    print(points or 'unknown')
    result.save(BASE/'preview.png')
