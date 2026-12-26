"""Refresh the live UI without embedding any obsolete reference runs."""
from pathlib import Path

root = Path(__file__).resolve().parent
(root / 'index.html').write_bytes((root / 'index_template.html').read_bytes())
