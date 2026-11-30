"""Box authentication for the demos: JWT server auth, no tokens to paste.

Configure in .env:
  BOX_JWT_CONFIG=./box-config-jwt.json   # app config JSON downloaded from the Box Developer Console
  BOX_FOLDER_ID=123456789                # demo folder, shared with the app's service account as Editor

The JWT private key never leaves this machine. Each demo run mints a fresh
short-lived access token here and passes only that token into the sandbox.
"""

import os
import pathlib

from box_sdk_gen import BoxClient, BoxJWTAuth, JWTConfig

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _config_path() -> pathlib.Path:
    raw = os.environ.get("BOX_JWT_CONFIG", "").strip()
    if not raw:
        raise RuntimeError("BOX_JWT_CONFIG is not set in .env")
    path = pathlib.Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        raise RuntimeError(f"Box JWT config not found at {path}")
    return path


def folder_id() -> str:
    fid = os.environ.get("BOX_FOLDER_ID", "").strip()
    if not fid.isdigit():
        raise RuntimeError("BOX_FOLDER_ID is not set in .env")
    return fid


def _auth() -> BoxJWTAuth:
    return BoxJWTAuth(config=JWTConfig.from_config_file(str(_config_path())))


def client() -> BoxClient:
    return BoxClient(_auth())


def access_token() -> str:
    """A fresh access token for the app's service account (valid about 60 minutes)."""
    return _auth().retrieve_token().access_token
