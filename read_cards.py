from replay import BASE, normalized, shop
import numpy as np
import json
from PIL import Image
from rapidocr_onnxruntime import RapidOCR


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
