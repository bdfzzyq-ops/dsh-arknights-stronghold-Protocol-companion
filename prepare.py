"""Fetch pinned upstream files for personal offline tests."""
import hashlib
from pathlib import Path
from urllib.request import urlopen

BASE = Path(__file__).resolve().parent / '.runtime'
RELEASE = 'https://github.com/Archettto/alpha-ark/releases/download/v0.3.0/'
RAW = 'https://raw.githubusercontent.com/'
FILES = {
    'stock.png': (RAW+'bdfzzyq-ops/dsh-arknights-stronghold-Protocol-companion/ca384c0130301dcf6dd248c938fe511491f1405f/shots/_stock_test.png','e77e8d64b38a1401288f36ad86139ece9b22ce4ab66748b5898997ca8b785fd9'),
    'attn.mjs': (RAW+'Archettto/alpha-ark/832e8b46e581e0ad26911746934d6c0d6ba3df75/training/econ/full/attn/attn.mjs','07b4c92f5e2d1b36628cfb871dbf753cab483ad2a20e8f60f3699d283ee9ef50'),
    'maa.json': (RAW+'MaaAssistantArknights/MaaAssistantArknights/6d2cdf46ec28e371bcb6d00ffe50110cbaf7c19e/resource/tasks/StrongholdProtocol/StrongholdProtocol.json','6b022b2f38511fa641c72f3686736b4b9977983092d379540dbc5a20279ebbe6'),
    'econ-v0.3.0': (RELEASE+'econ-v0.3.0','ada427681431824c859ba67b968232b29745b1d8f49114aec7ba2be34098b131'),
    'econ-v0.3.0.json': (RELEASE+'econ-v0.3.0.json','b64b91aad4e715c2234b2abe6691124f7758ac757077980a92ee06dbd1fc7de6'),
    'sample.png': (RAW+'bdfzzyq-ops/dsh-arknights-stronghold-Protocol-companion/ca384c0130301dcf6dd248c938fe511491f1405f/shots/s26.png','8eb4e31ec686471d82f485cee74012eab517573392248b5862815850609839b2')
}

if __name__ == '__main__':
    BASE.mkdir(exist_ok=True)
    for name,(url,digest) in FILES.items():
        dest = BASE/name
        if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest()!=digest:
            with urlopen(url,timeout=60) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest()!=digest:
                raise ValueError('SHA256 mismatch: '+name)
            dest.write_bytes(data)
        print('Verified',name)
