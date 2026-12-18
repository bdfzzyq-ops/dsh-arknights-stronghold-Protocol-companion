from replay import BASE, normalized, shop
import numpy as np
import json
from PIL import Image
from rapidocr_onnxruntime import RapidOCR


def read_funds(im, ocr):
    # Only the two single-digit full-shop examples have been checked.
    if not shop(im):
        return None
    frame = normalized(im)
    values = []
    for rect in [(1176, 513, 1220, 544), (1180, 516, 1216, 541)]:
        tile = frame.crop(rect)
        tile = tile.resize((tile.width * 3, tile.height * 3))
        rows, _ = ocr(np.asarray(tile)[:, :, ::-1].copy(), use_det=False, use_cls=False)
        if not rows or len(rows) != 1:
            return None
        value, score = rows[0]
        value = value.strip()
        if not score >= 0.7 or len(value) != 1 or value not in '0123456789':
            return None
        values.append(int(value))
    return values[0] if values[0] == values[1] else None


def read_cards(im,ocr):
    points=shop(im)
    if not points:
        return []
    tasks=json.loads((BASE/'maa.json').read_text(encoding='utf8'))
    _,ny,_,nh=tasks['StrongholdProtocol@ShopCardNamesOcr']['roi']
    _,cy,_,ch=tasks['StrongholdProtocol@Roi@ShopCostY']['roi']
    frame=normalized(im)
    def read(rect):
        tile=frame.crop(rect)
        tile=tile.resize((tile.width*3,tile.height*3))
        rows,_=ocr(np.asarray(tile)[:,:,::-1].copy(),use_det=False,use_cls=False)
        return rows[0] if rows else ("",0.0)
    cards=[]
    for idx,(x,y) in enumerate(points):
        cx=round(x*1280/im.width)
        name=read((cx-49,ny+7,cx+49,ny+nh-6))
        cost=read((cx-11,cy-7,cx+11,cy+ch+7))
        cards.append(dict(idx=idx,name=name[0].rstrip("·"),cost=cost[0],confidence=round(float(min(name[1],cost[1])),3),point=(x,y)))
    return cards

if __name__=='__main__':
    import sys
    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
    for p in sys.argv[1:] or [BASE/'sample.png']:
        print(read_cards(Image.open(p),ocr))
