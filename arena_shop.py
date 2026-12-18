"""Offline shop translation only, for StrongholdAI's 28/56-action policies."""
from numbers import Integral


def translate(action, model_mask, primary_mask, *, slots):
    """slots maps observed source slots to matched Gym slots, never compacted indices."""
    if len(model_mask) not in (28, 56) or len(primary_mask) != 128:
        raise ValueError("Unexpected mask size")
    if not isinstance(action, Integral) or isinstance(action, bool) or not 0 <= action <= 8:
        raise ValueError("Not a supported shop action")
    if not model_mask[action]:
        raise ValueError("Masked by StrongholdAI")
    if action < 6:
        if any(type(k) is not int or not 0 <= k < 6 or
               type(v) is not int or not 0 <= v < 5 for k, v in slots.items()):
            raise ValueError("Invalid shop slots")
        if action not in slots or len(set(slots.values())) != len(slots):
            raise ValueError("Missing or ambiguous shop slot")
        primary = slots[action]
    else:
        primary = {6: 6, 7: 5, 8: 7}[action]  # upgrade, refresh, freeze
    if not primary_mask[primary]:
        raise ValueError("Masked by Gym")
    return primary, 0, 0
