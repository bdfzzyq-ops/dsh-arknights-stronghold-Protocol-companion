import unittest,shutil,subprocess,json
from prepare import BASE
from pathlib import Path

@unittest.skipUnless((BASE/'sample.png').exists(),'run python prepare.py first')
class Offline(unittest.TestCase):
    def test_resolution(self):
        from replay import Image,preview,shop
        with Image.open(BASE/'sample.png') as im:
            for w,h in [(1920,1080),(2560,1440),(1280,720)]:
                _,p=preview(im.resize((w,h)),{'kind':'buy','idx':2})
                self.assertEqual(len(p),4)
                self.assertAlmostEqual(p[2][0],852*w/1280,delta=3)
                self.assertEqual(p[2][1],round(610*h/720))
            with self.assertRaises(ValueError):
                preview(im,{'kind':'buy','idx':-1})
            self.assertEqual(shop(Image.new('RGB',(1280,720))),[])
            grey = im.resize((1280,720)).convert('RGB')
            grey.paste('gray', (360,510,414,552))
            self.assertEqual(len(shop(grey)),4)
            grey.paste('gray', (500,510,555,552))
            self.assertEqual(shop(grey),[])
            with self.assertRaises(ValueError):
                shop(Image.new('RGB',(800,600)))

    def test_funds_and_stock(self):
        from read_cards import read_cards, read_funds, RapidOCR, Image
        from unittest.mock import Mock
        ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        with Image.open(BASE/'stock.png') as im:
            cards = read_cards(im, ocr)
            self.assertEqual([c['name'] for c in cards], ['盟约之币','灰喉','慕斯','角峰'])
            self.assertEqual([c['cost'] for c in cards], list('1222'))
            self.assertEqual(read_funds(im, ocr), 9)
            for text, score in [('8', .99), ('?9', .99), ('9', .3), ('19', .99)]:
                fake = Mock(side_effect=[([['9', .99]], None), ([[text, score]], None)])
                self.assertIsNone(read_funds(im, fake))
        with Image.open(BASE/'sample.png') as im:
            self.assertEqual(read_funds(im, ocr), 6)
        self.assertIsNone(read_funds(Image.new('RGB', (1280,720)), Mock()))

    def test_ocr(self):
        from read_cards import read_cards,RapidOCR,Image
        with Image.open(BASE/'sample.png') as im:
            cards=read_cards(im,RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1))
            self.assertEqual([c['cost'] for c in cards],list('1222'))
            self.assertEqual([c['name'] for c in cards[1:]],['角峰','摆渡人','褐果'])

    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_policy(self):
        output=subprocess.check_output(['node',str(Path(__file__).with_name('policy.mjs')),'--smoke'])
        data=json.loads(output)
        self.assertTrue(data['synthetic'])
        self.assertEqual(len(data['logits']),2)
