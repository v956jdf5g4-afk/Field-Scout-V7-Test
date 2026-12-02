import json,re
from pathlib import Path
from mission_manifest import MANIFEST
s=Path(__file__).with_name('index.html').read_text();root=Path(__file__).resolve().parent
assert json.loads(re.search(r'const MANIFEST=(.*);\nconst FIELDS=',s).group(1))==MANIFEST==json.loads((root/'demo_manifest.json').read_text())
assert (root/'mission_engine.js').read_text() in s and (root/'engine.js').read_text() in s
print('PASS: exact browser/server manifest and embedded engines match')
