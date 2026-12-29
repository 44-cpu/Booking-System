import os
from pathlib import Path

folder = (
    Path(__file__).parent / "node_modules/@embedded-postgres/windows-x64/native/bin"
)
if folder.exists():
    os.environ["PATH"] = str(folder) + os.pathsep + os.environ["PATH"]
    os.environ.setdefault("PSYCOPG_IMPL", "python")
