"""SNI 探针：只听不改，验证「游戏流量能不能被改道到宿主机」。

用途：抓包路线的可行性判定。透明代理在 Windows 上要装 WinDivert 驱动（权限不够
就报 WinError 5），所以先用这个最小件回答一个问题——把访客机的 443 改道到本机
某个端口后，**能不能收到游戏的 TLS 握手、握手里的 SNI 是什么**。

收到并打印出 SNI ⇒ 改道链路通，TLS 层可被我们接管（下一步才谈证书）。
收不到 ⇒ 改道没生效或游戏不走这段，抓包路线直接判死。

它自己不解密：读 ClientHello 拿到 SNI 后，按 SNI 连真实服务器，然后纯字节转发。
所以跑起来之后游戏仍然能正常联网。

用法：
    python tools/sni_probe.py --listen 8443
访客机侧：
    iptables -t nat -A OUTPUT -p tcp --dport 443 -j DNAT --to-destination 10.0.2.2:8443
"""

from __future__ import annotations

import argparse
import socket
import threading
import time


def parse_sni(data: bytes) -> str | None:
    """从 TLS ClientHello 里取 SNI。data 至少覆盖整个握手头。"""
    try:
        if len(data) < 5 or data[0] != 0x16:      # 0x16 = handshake
            return None
        if data[5] != 0x01:                        # 0x01 = ClientHello
            return None
        p = 5 + 4 + 2 + 32                         # 记录头 + 握手头 + legacy_version + random
        sid_len = data[p]
        p += 1 + sid_len
        cs_len = int.from_bytes(data[p:p + 2], "big")
        p += 2 + cs_len
        cm_len = data[p]
        p += 1 + cm_len
        ext_total = int.from_bytes(data[p:p + 2], "big")
        p += 2
        end = p + ext_total
        while p + 4 <= min(end, len(data)):
            etype = int.from_bytes(data[p:p + 2], "big")
            elen = int.from_bytes(data[p + 2:p + 4], "big")
            p += 4
            if etype == 0x0000:                    # server_name
                body = data[p:p + elen]
                if len(body) >= 5:
                    nlen = int.from_bytes(body[3:5], "big")
                    return body[5:5 + nlen].decode("ascii", "ignore")
                return None
            p += elen
    except Exception:
        return None
    return None


def pipe(a: socket.socket, b: socket.socket):
    try:
        while True:
            chunk = a.recv(65536)
            if not chunk:
                break
            b.sendall(chunk)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def handle(conn: socket.socket, addr, tag: str = ""):
    conn.settimeout(6.0)
    try:
        head = conn.recv(4096)
    except OSError:
        conn.close()
        return
    if not head:
        conn.close()
        return
    sni = parse_sni(head)
    print(f"[{time.strftime('%H:%M:%S')}] {tag}{addr[0]}:{addr[1]} -> SNI={sni!r}", flush=True)
    if not sni:
        print(f"    head[{len(head)}]={head[:24].hex()}", flush=True)
        try:
            from pathlib import Path
            d = Path("artifacts/mitm")
            d.mkdir(parents=True, exist_ok=True)
            (d / f"hs_{addr[1]}.bin").write_bytes(head)
        except Exception:
            pass
        conn.close()
        return
    try:
        up = socket.create_connection((sni, 443), timeout=8.0)
    except OSError as exc:
        print(f"    上游连不上 {sni}: {exc}", flush=True)
        conn.close()
        return
    up.sendall(head)
    t1 = threading.Thread(target=pipe, args=(conn, up), daemon=True)
    t2 = threading.Thread(target=pipe, args=(up, conn), daemon=True)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    conn.close()
    up.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", type=int, default=8443)
    ap.add_argument("--seconds", type=float, default=60.0, help="跑多久就退出")
    args = ap.parse_args()
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", args.listen))
    srv.listen(64)
    srv.settimeout(1.0)
    print(f"SNI 探针已在 0.0.0.0:{args.listen} 监听，{args.seconds:.0f}s 后自行退出", flush=True)
    deadline = time.time() + args.seconds
    while time.time() < deadline:
        try:
            conn, addr = srv.accept()
        except socket.timeout:
            continue
        threading.Thread(target=handle, args=(conn, addr), daemon=True).start()
    print("探针结束", flush=True)


if __name__ == "__main__":
    main()
