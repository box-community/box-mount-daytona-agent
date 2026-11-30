"""Delete sandboxes left behind by this demo (e.g. after a crash or Ctrl-C mid-run).

Only sandboxes labelled created-by=box-mount-daytona-agent are touched; anything
else on your Daytona account is left alone. Normal runs delete their own sandbox.
    uv run python cleanup.py
"""

from dotenv import load_dotenv

load_dotenv(override=True)

from daytona import Daytona  # noqa: E402
from daytona.v0 import ListSandboxesQuery  # noqa: E402

from app.box_demo import LABEL  # noqa: E402

if __name__ == "__main__":
    client = Daytona().v0  # Daytona SDK 2.x, v0 API namespace
    mine = [s for s in client.list(ListSandboxesQuery(labels={"created-by": LABEL}))
            if "ARCHIVED" not in str(s.state) and "DESTROY" not in str(s.state)]
    for sandbox in mine:
        sandbox.delete()
        print(f"deleted {sandbox.id}")
    print(f"{len(mine)} sandbox(es) cleaned up")
