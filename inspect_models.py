"""Check loadability and report model signatures. Does not infer a game action."""
from collections import defaultdict
import json

import onnxruntime as ort

from verify_v3 import ROOT


def inspect():
    base = ROOT / "live/stronghold_maa/models"
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    signatures = defaultdict(list)
    for group, count in (("coop", 10), ("", 13)):
        paths = sorted((base / group).glob("*.onnx"))
        if len(paths) != count:
            raise ValueError(f"{group or 'solo'}: expected {count}, found {len(paths)}")
        for path in paths:
            model = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
            signature = {key: {item.name: [item.type, item.shape] for item in tensors}
                         for key, tensors in (("inputs", model.get_inputs()), ("outputs", model.get_outputs()))}
            signatures[json.dumps(signature, sort_keys=True)].append(path.relative_to(base).as_posix())
            del model
    return [dict(json.loads(key), files=files) for key, files in signatures.items()]


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2))
