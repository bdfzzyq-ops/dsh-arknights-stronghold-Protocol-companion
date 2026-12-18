"""Verify local upstream installations without connecting to any device."""
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent / ".runtime" / "upstream"
SOLO = "StrongholdAI-Solo-AlphaArk-Portable"
ARCHIVES = {
    SOLO + "-win64.zip": "d055c46d33ffea669bb7eec5ce12c65280ee3abf35b840b70468209e98bb3c6c",
    "models_coop_wave22.zip": "22e891ec669894fd1184e2b48912a158cbea0440e3607a86ee62becd7cb463bf",
    "models_solo_v8_2801.zip": "7acd6f3d08d3f6be91356bb04334756186b6a93315b5b2c0fd2e3a67a267e03c",
}
REVISIONS = {
    "live": "cac8e81e3c73ca9e0bd115129727954f91d5cc0e",
    "gym": "ac70cf038290efa5dd0e59ae49080d96633726c6",
    "gym/third_party/stronghold-protocol": "f25db97670dc3562e12d36600449f99dc8d8e020",
    "gym/third_party/stronghold-protocol-solo": "ca1fe23db016241a3b4d79bbec52c14f433d9a8b",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify():
    for name, expected in REVISIONS.items():
        rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT / name, text=True)
        if rev.strip() != expected:
            raise ValueError(f"Revision mismatch: {name}")
    for name, expected in ARCHIVES.items():
        if digest(ROOT / name) != expected:
            raise ValueError(f"Checksum mismatch: {name}")
    app = ROOT / "pkg0" / SOLO
    coop = Path("stronghold_maa/models/coop")
    weights = list((ROOT / "pkg1" / coop).glob("*.onnx"))
    if len(weights) != 10 or any(digest(p) != digest(app / coop / p.name) for p in weights):
        raise ValueError("Wave 22 installation mismatch")
    print("Verified revisions, archives and 10 Wave 22 model copies", flush=True)
    subprocess.run([app / "runtime/python/python.exe", "-B", "-X", "utf8", "-s", "-E",
                    "stronghold_maa/alphaark_selfcheck.py"], cwd=app, check=True)


def arena():
    gym = ROOT / "gym"
    script = [gym / ".venv/Scripts/python.exe", "-X", "utf8", "arena/team.py"]
    path = f"runs/companion-{time.time_ns()}.jsonl"
    subprocess.run([*script, "--policy", "custom", "--smoke", "--out", path], cwd=gym, check=True)
    # Upstream --verify requires all 32 seeds. Replay this one smoke game only.
    subprocess.run([*script[:3], Path(__file__).resolve(), "--replay", path], cwd=gym, check=True)


def replay(path):
    sys.path.insert(0, str(ROOT / "gym/arena"))
    import team
    record = json.loads(Path(path).read_text(encoding="utf8"))
    with team.instrumented("fast") as runtime:
        game = team.play(runtime, record["seed"], actions=record["actions"], protocol=record["protocol"])
    if json.dumps(game, sort_keys=True, allow_nan=False) != json.dumps(record, sort_keys=True, allow_nan=False):
        raise ValueError("Arena smoke replay mismatch")
    print("Matched one game including rules, encoding and actions")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--replay"]:
        replay(sys.argv[2])
        sys.exit(0)
    verify()
    if "--arena" in sys.argv:
        arena()
