import argparse
import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("--wheel", required=True, type=Path)
args = parser.parse_args()
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")


def package_version(name: str) -> str:
    return importlib.metadata.version(name)


import_error_type = None
import_error_message = None
proxy_import_succeeded = False
try:
    from litellm.proxy.management_endpoints.management_v1 import common  # noqa: F401

    proxy_import_succeeded = True
except Exception as error:
    import_error_type = type(error).__name__
    import_error_message = str(error).splitlines()[0]

pip_check = subprocess.run(
    [sys.executable, "-m", "pip", "check"],
    capture_output=True,
    check=False,
    text=True,
)

print(
    json.dumps(
        {
            "executable": sys.executable,
            "packages": {
                name: package_version(name)
                for name in ("litellm", "fastapi", "starlette")
            },
            "pip_check_exit_code": pip_check.returncode,
            "proxy_management_import": {
                "succeeded": proxy_import_succeeded,
                "error_type": import_error_type,
                "error_message": import_error_message,
            },
            "wheel": {
                "bytes": args.wheel.stat().st_size,
                "path": str(args.wheel),
                "sha256": "sha256:" + hashlib.sha256(args.wheel.read_bytes()).hexdigest(),
            },
        },
        indent=2,
        sort_keys=True,
    )
)
