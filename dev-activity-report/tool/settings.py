"""The settings: config.json (generic, published with the scripts) with config.private.json laid over it (your own names and folders, never published).
Objects are merged key by key; any other value in the local file replaces the generic one."""
import copy
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
GENERIC = os.path.join(HERE, "config.json")
OWN = os.path.join(HERE, "config.private.json")


def merge(base, over):
    res = copy.deepcopy(base)
    for k, v in over.items():
        res[k] = merge(res[k], v) if isinstance(v, dict) and isinstance(res.get(k), dict) else copy.deepcopy(v)
    return res


def load(path=None, local=OWN):
    """path: one complete settings file, used alone. Otherwise the generic file plus `local`, when that file exists (None: generic only)."""
    with open(path or GENERIC) as f:
        cfg = json.load(f)
    cfg.setdefault("sources", [os.path.join("~", ".claude", "projects")])  # where Claude Code keeps its transcripts
    if path or not local or not os.path.exists(local):
        return cfg
    with open(local) as f:
        return merge(cfg, json.load(f))
