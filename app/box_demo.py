"""An AI agent analyses Box content inside a Daytona sandbox, via Box Mount.

Flow, all visible in the UI:
  1. a Daytona sandbox comes up and Box Mount is installed into it
  2. the demo Box folder is mounted at /mnt/box (same path as Box's own docs)
  3. the agent reads /mnt/box/Incoming/q3-sales.csv with ordinary pandas
  4. it writes a chart and a summary into /mnt/box/Reviewed/ as plain files
  5. Box Mount syncs them up, and we confirm through the Box API they landed

Only NEW files are written, never edits to existing ones: Box Mount 0.2.0 can
silently drop an edit to a file it uploaded moments earlier (an events-polling
race in Box Mount). New-file creation always synced in testing.
"""

import base64
import os
import pathlib
import time

from daytona.v0 import ExecutionArtifacts

from . import box_auth
from .events import Emitter
from langchain_daytona_data_analysis import DaytonaDataAnalysisTool

from .agent import stream_agent

ROOT = pathlib.Path(__file__).resolve().parents[1]
MOUNT = "/mnt/box"
# Outputs are written here first and then renamed into the mount. Box Mount
# starts uploading a file as soon as it appears; if the file is still being
# written (a large PNG takes a moment), the upload fails with "Stream ended
# unexpectedly" and the file isn't retried until a periodic resync minutes
# later. A rename on the same filesystem is atomic, so Box Mount only ever sees
# complete files.
STAGING = "/home/daytona/out"
LABEL = "box-mount-daytona-agent"


def _binary() -> pathlib.Path:
    raw = os.environ.get("BOX_MOUNT_BINARY", "vendor/box-mount").strip()
    path = pathlib.Path(raw) if pathlib.Path(raw).is_absolute() else ROOT / raw
    if not path.exists():
        raise RuntimeError(f"Box Mount binary not found at {path} (private preview: ask Box for it)")
    return path

DEFAULT_PROMPT = (
    "Analyze the Q3 sales in Incoming/q3-sales.csv. Chart weekly revenue by region, "
    "save the chart and a short summary for review."
)
PRESET_PROMPTS = [
    DEFAULT_PROMPT,
    "Which product line drove Q3 revenue? Chart monthly revenue per product and save a summary for review.",
]

SYSTEM_PROMPT = f"""You are a data analyst agent. A Box folder is mounted at {MOUNT}
as an ordinary directory. Read input from {MOUNT}/Incoming and save everything a
person should review into {MOUNT}/Reviewed. Box syncs those files automatically.

The input file {MOUNT}/Incoming/q3-sales.csv has these columns, so there is no
need to explore it first: order_id, order_date (YYYY-MM-DD string), region,
product, units (int), unit_price (float), revenue (float).

Rules you must follow:
- Load data with pandas from the full path, e.g. {MOUNT}/Incoming/q3-sales.csv.
- Do all of the work in ONE Python execution.
- Use line charts (plt.plot) only. Never use plt.bar, plt.barh or plt.hist.
- Convert date x-axis values to short strings before plotting, e.g.
  weekly.index.strftime('%b %d').
- Use a figure size of (12, 6), a clear title, axis labels and a legend.
- Write every output file to {STAGING} first, then move it into
  {MOUNT}/Reviewed with os.replace(...), so Box only ever receives complete
  files. For example:
    plt.savefig('{STAGING}/<descriptive-name>.png', dpi=150, bbox_inches='tight')
    plt.close()
    os.replace('{STAGING}/<descriptive-name>.png', '{MOUNT}/Reviewed/<descriptive-name>.png')
  Do NOT call plt.show(): the saved file in Box is what the user sees.
- Write a short markdown summary (3 to 5 bullet points with real numbers) the
  same way: to {STAGING}/<descriptive-name>.md, then os.replace it into
  {MOUNT}/Reviewed.
- Write each output file exactly once. Never rewrite or append to a file.
- Keep printed output short; finish by printing the paths you saved.
- After the code runs, reply with one or two sentences stating the finding.
"""


def _reviewed_in_box(root: str) -> list[str]:
    """Names of files in <demo folder>/Reviewed, read through the Box API."""
    box = box_auth.client()
    reviewed = next((e.id for e in box.folders.get_folder_items(root).entries
                     if e.type == "folder" and e.name == "Reviewed"), None)
    if not reviewed:
        return []
    return sorted(e.name for e in box.folders.get_folder_items(reviewed).entries if e.type == "file")


def run_box_analysis(em: Emitter, prompt: str) -> None:
    prompt = (prompt or DEFAULT_PROMPT).strip()
    folder = box_auth.folder_id()
    em.emit("prompt", text=prompt)
    step = {"n": 0}

    # A fresh, short-lived token minted from the JWT config on this machine. Only
    # the mount daemon's environment gets it; the model and the agent never see it.
    menv = {"BOX_ACCESS_TOKEN": box_auth.access_token()}

    def on_result(result: ExecutionArtifacts) -> None:
        stdout = (result.stdout or "").strip()
        if stdout:
            em.emit("stdout", text=stdout, step=step["n"])
        for chart in getattr(result, "charts", None) or []:
            if getattr(chart, "png", None):
                em.emit("chart", png=chart.png, step=step["n"])
        em.emit("step_done", step=step["n"])

    em.emit("phase", text="starting sandbox")
    tool = DaytonaDataAnalysisTool(on_result=on_result)
    sb = tool.get_sandbox()
    # Label it so cleanup.py can find leftovers from crashed runs without touching
    # any other sandbox on your Daytona account.
    sb.set_labels({"created-by": LABEL})
    em.emit("sandbox", sandbox_id=getattr(sb, "id", "unknown"))

    def sh(cmd: str, shown: str | None = None, timeout: int = 180, quiet: bool = False):
        r = sb.process.exec(cmd, env=menv, timeout=timeout)
        out = (r.result or "").strip()
        if not quiet:
            em.emit("shell", cmd=shown or cmd, out=out)
        return r.exit_code, out

    mounted = False
    try:
        em.emit("phase", text="installing Box Mount")
        sb.fs.upload_file(_binary().read_bytes(), "/home/daytona/box-mount.bin")
        # The binary re-execs itself as `agent-mount` for its sync daemon, so it
        # must be on PATH under that name; `box-mount` is the official CLI name.
        code, out = sh("sudo -n install -m 755 /home/daytona/box-mount.bin /usr/local/bin/agent-mount && "
                       "sudo -n ln -sf /usr/local/bin/agent-mount /usr/local/bin/box-mount && "
                       f"sudo -n mkdir -p {MOUNT} && sudo -n chown $(id -u):$(id -g) {MOUNT} && mkdir -p {STAGING}", quiet=True)
        if code != 0:
            raise RuntimeError(f"Box Mount install failed: {out[-300:]}")

        em.emit("phase", text="mounting Box folder")
        code, out = sh(f'box-mount mount {MOUNT} {folder}',
                       shown=f"box-mount mount {MOUNT} <box-folder-id>")
        if code != 0:
            raise RuntimeError(f"box-mount mount failed: {out[-300:]}")
        mounted = True

        deadline = time.time() + 90
        while time.time() < deadline:
            if sh(f"test -s {MOUNT}/Incoming/q3-sales.csv && echo ok", quiet=True)[1] == "ok":
                break
            time.sleep(2)
        else:
            raise RuntimeError("Box folder did not sync into the sandbox within 90s")

        sh(f"cd {MOUNT} && find . -mindepth 1 | sort", shown=f"find {MOUNT}")
        em.emit("mounted", path=MOUNT)

        stream_agent(em, tool, prompt, step, SYSTEM_PROMPT)

        # Safety net: if the agent left anything in the staging folder, move it
        # into the mount the same atomic way.
        sh(f"cd {STAGING} && for f in *; do [ -f \"$f\" ] && mv -f \"$f\" {MOUNT}/Reviewed/; done; true", quiet=True)

        em.emit("phase", text="syncing results to Box")
        sh(f"ls -1 {MOUNT}/Reviewed", shown=f"ls {MOUNT}/Reviewed")

        # Show the files exactly as written to the Box mount, rather than relying
        # on matplotlib capture (which drops bar/hist charts and crashes on dates).
        for name in sh(f"ls -1 {MOUNT}/Reviewed", quiet=True)[1].split():
            path = f"{MOUNT}/Reviewed/{name}"
            if name.endswith(".png"):
                png = sb.fs.download_file(path)
                em.emit("box_file_image", name=name, png=base64.b64encode(png).decode())
            elif name.endswith(".md"):
                em.emit("box_file_text", name=name, text=sb.fs.download_file(path).decode()[:3000])

        local = set(sh(f"ls -1 {MOUNT}/Reviewed", quiet=True)[1].split())
        # Generous: booth Wi-Fi can make the upload slow. Returns as soon as both files land.
        deadline = time.time() + 240
        in_box: list[str] = []
        while time.time() < deadline:
            in_box = _reviewed_in_box(folder)
            if local and local.issubset(in_box):
                break
            time.sleep(3)
        em.emit("box_synced", files=in_box, complete=bool(local) and local.issubset(in_box))

        em.emit("phase", text="done")
        em.emit("finished")
    finally:
        if mounted:
            try:
                sh(f"box-mount unmount {MOUNT}", quiet=True)
            except Exception:  # noqa: BLE001, S110
                pass
        try:
            tool.close()
        except Exception:  # noqa: BLE001, S110
            pass
