"""Box Mount + Daytona agent demo: a small FastAPI app that streams each run to the browser."""

from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse

load_dotenv(override=True)

from . import box_demo  # noqa: E402
from .events import SSE_HEADERS, sse_stream  # noqa: E402

STATIC = Path(__file__).resolve().parents[1] / "static"
app = FastAPI(title="Box Mount + Daytona agent")


@app.get("/api/run")
def run(prompt: str = ""):
    return StreamingResponse(
        sse_stream(lambda em: box_demo.run_box_analysis(em, prompt)),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@app.get("/api/prompts")
def prompts():
    return {"default": box_demo.DEFAULT_PROMPT, "presets": box_demo.PRESET_PROMPTS}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
