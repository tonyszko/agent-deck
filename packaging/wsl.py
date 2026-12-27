"""Bootstrap an isolated Linux build in WSL, without changing system packages."""
import hashlib
import json
import os
import subprocess
import tempfile
import urllib.request
import zipfile
import io
from pathlib import Path

root=Path(tempfile.mkdtemp(prefix="agentdeck-"))
print(root,flush=True)
meta=json.load(urllib.request.urlopen("https://pypi.org/pypi/uv/json"))
wheel=next(x for x in meta["urls"] if "manylinux" in x["filename"] and x["filename"].endswith("x86_64.whl"))
data=urllib.request.urlopen(wheel["url"]).read()
if hashlib.sha256(data).hexdigest()!=wheel["digests"]["sha256"]:raise RuntimeError()
archive=zipfile.ZipFile(io.BytesIO(data))
uv=root/"uv"
uv.write_bytes(archive.read(next(n for n in archive.namelist() if n.endswith("/uv"))))
uv.chmod(0o700)
os.environ.update(UV_PROJECT_ENVIRONMENT=str(root/"env"),UV_PYTHON_INSTALL_DIR=str(root/"py"),UV_CACHE_DIR=str(root/"cache"))
subprocess.run([uv,"sync","--frozen","--python","3.12"],check=True)
