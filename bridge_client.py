"""Read-only, single-worker MuMu diagnostic queue."""
import argparse
import base64
import json
from pathlib import Path
import runpy
import struct
import subprocess
import time

API = 'repos/bdfzzyq-ops/dsh-arknights-stronghold-Protocol-companion/contents/bridge/exchange.json'
BRANCH = 'companion-v2'
capture = runpy.run_path(str(Path(__file__).with_name('companion.pyw')))['capture']


def github(*args):
    return subprocess.run(['gh','api','--hostname','github.com',*args],
                          capture_output=True,check=True,timeout=30).stdout


def check(adb, port):
    try:
        data = capture(adb, port)
        width, height = struct.unpack('>II', data[16:24])
        if data[12:16] != b'IHDR' or not data.endswith(b'IEND\xaeB`\x82'):
            return {'status':'invalid_png'}
        return {'status':'ok','width':width,'height':height}
    except ValueError as error:
        return {'status':'check_foreground' if '前台' in str(error) else 'check_device'}
    except (OSError, subprocess.SubprocessError, struct.error):
        return {'status':'adb_error'}


def poll(adb, port):
    obj = json.loads(github(API+'?ref='+BRANCH))
    job = json.loads(base64.b64decode(obj['content']))
    if not isinstance(job,dict) or 'result' in job:
        return 'idle'
    if (set(job) != {'id','task'} or job['task'] != 'check_mumu'
            or type(job['id']) is not int or not 0 < job['id'] < 1000000000):
        return 'rejected'
    job['result'] = check(adb,port)
    print('Local test',job,flush=True)
    content = base64.b64encode(json.dumps(job).encode()).decode()
    github('--method','PUT',API,'-f','branch='+BRANCH,'-f','sha='+obj['sha'],
           '-f','message=Report MuMu diagnostic','-f','content='+content)
    return 'submitted'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--adb',required=True,type=Path)
    parser.add_argument('--port',type=int,default=16384)
    parser.add_argument('--watch',action='store_true')
    args = parser.parse_args()
    if not args.adb.is_file() or not 1 <= args.port <= 65535:
        parser.error('Invalid adb path or port')
    while True:
        try:
            print(poll(str(args.adb.resolve()),str(args.port)),flush=True)
        except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError):
            print('Check gh auth, repository permissions and network.',flush=True)
            if not args.watch:
                raise SystemExit(1)
        if not args.watch:
            break
        time.sleep(120)
