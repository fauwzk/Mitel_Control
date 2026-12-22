"""Copie dans le module FreePBX ce qu'il partage avec la version Docker : schémas et interface.

À lancer après toute modification de phone_schemas.py ou de static/app.js.
Avec --check, ne modifie rien et échoue si le module n'est pas à jour.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODULE = HERE / "mitelconfig"
sys.path.insert(0, str(ROOT))
from phone_schemas import builtin_schemas  # noqa: E402

files = {MODULE / "assets" / "ui" / "app.js": (ROOT / "static" / "app.js").read_text(encoding="utf-8")}
for name, schema in builtin_schemas().items():
    # Dans le module, les images sont préfixées par l'adresse du PBX et non par l'hôte SFTP
    text = json.dumps(schema, ensure_ascii=False, indent=1).replace("<SFTP host>", "<PBX address>")
    files[MODULE / "schemas" / f"{name}.json"] = text + "\n"

stale = [p for p, text in files.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
if "--check" in sys.argv:
    for p in stale:
        print(f"obsolète : {p.relative_to(ROOT)}")
    sys.exit(1 if stale else 0)
for p in stale:
    p.write_text(files[p], encoding="utf-8", newline="\n")
    print(f"mis à jour : {p.relative_to(ROOT)}")
