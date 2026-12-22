"""Vérifie que la version Docker (Python) donne les résultats attendus dans compat.json."""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
with tempfile.TemporaryDirectory() as tmp:
    os.environ["DATA_DIR"] = tmp
    import mitel_core as core
    core.initialize_comprehensive_models()
    cases = json.loads((HERE / "compat.json").read_text(encoding="utf-8"))
    for c in cases["parse"]:
        data, model, warnings = core.parse_cfg_text(c["text"], c["name"])
        assert (data, model, len(warnings)) == (c["data"], c["model"], c["warnings"]), (c, data, model, warnings)
    for c in cases["generate"]:
        text = core.generate_cfg_string(c["values"], c["raw"], c["host"])
        assert text == c["text"], (c, text)
print("Compatibilité : OK (Python)")
