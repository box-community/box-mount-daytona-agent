"""Run a LangChain agent and stream what it does as events for the browser.

The agent's only tool is DaytonaDataAnalysisTool, which executes the Python the
model writes inside a Daytona sandbox. We stream three things live:
  - the model's prose,
  - the Python code, decoded from the tool call's arguments as they stream in,
  - the moment the code starts executing in the sandbox (and failures).
"""

import os

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.callbacks import BaseCallbackHandler

MODEL = os.environ.get("MODEL", "anthropic:claude-sonnet-4-5-20250929")

TOOL_ARG = '"data_analysis_python_code"'


def _decode_partial_json_string(body: str) -> str:
    """Best-effort decode of a JSON string body that may still be streaming."""
    out: list[str] = []
    escapes = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\",
               "/": "/", "b": "\b", "f": "\f"}
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "\\":
            if i + 1 >= len(body):
                break  # escape split across chunks; wait for more
            nxt = body[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if nxt == "u":
                if i + 6 > len(body):
                    break
                try:
                    out.append(chr(int(body[i + 2:i + 6], 16)))
                except ValueError:
                    pass
                i += 6
                continue
            i += 2
            continue
        if ch == '"':
            break  # end of the string value
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_partial_code(raw: str) -> str:
    """Pull the python code out of a partially-streamed tool-call argument blob."""
    key = raw.find(TOOL_ARG)
    if key == -1:
        return ""
    colon = raw.find(":", key + len(TOOL_ARG))
    if colon == -1:
        return ""
    quote = raw.find('"', colon + 1)
    if quote == -1:
        return ""
    return _decode_partial_json_string(raw[quote + 1:])


def stream_agent(em, tool, prompt: str, step: dict, system_prompt: str) -> None:
    """Run the agent and stream its prose, live code and execution edges as events."""
    # Without this beta, Anthropic buffers a tool call's input until the whole
    # JSON is complete and then sends it in one burst, so the generated code
    # appeared all at once instead of streaming into the page.
    extra = {"betas": ["fine-grained-tool-streaming-2025-05-14"]} if MODEL.startswith("anthropic:") else {}
    model = init_chat_model(MODEL, temperature=0, max_retries=2, **extra)
    agent = create_agent(model, tools=[tool], system_prompt=system_prompt)

    em.emit("phase", text="agent is thinking")

    # `chunk.tool_calls` is populated on every chunk once Anthropic starts
    # emitting a tool call, so it cannot mark completion. Track the tool-call
    # *index* for step boundaries, and use a callback for the execution edge.
    class _ToolLifecycle(BaseCallbackHandler):
        def on_tool_start(self, serialized, input_str, **kwargs):  # noqa: ANN001, ARG002
            em.emit("executing", step=step["n"])

        def on_tool_end(self, output, **kwargs):  # noqa: ANN001, ARG002
            # A failed execution returns an error string and never reaches
            # on_result, which would leave the step pill stuck on "running".
            text = getattr(output, "content", output)
            if isinstance(text, str) and text.startswith("Python code execution exited"):
                em.emit("stdout", text=text[:1500], step=step["n"])
                em.emit("step_failed", step=step["n"])

        def on_tool_error(self, error, **kwargs):  # noqa: ANN001, ARG002
            em.emit("stdout", text=f"{type(error).__name__}: {error}"[:1500], step=step["n"])
            em.emit("step_failed", step=step["n"])

    raw_args = ""
    last_code = ""
    current_key = None

    for chunk, _meta in agent.stream(
        {"messages": [{"role": "user", "content": prompt}]},
        stream_mode="messages",
        config={"callbacks": [_ToolLifecycle()]},
    ):
        # Plain text reasoning from the model. Tool results come back through
        # this same stream as ToolMessage chunks whose content is the repr of
        # ExecutionArtifacts (including base64 chart data), so they must be
        # excluded or a giant blob lands in the UI.
        if getattr(chunk, "type", None) != "tool":
            content = getattr(chunk, "content", None)
            if isinstance(content, str) and content:
                em.emit("say", text=content)
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                        em.emit("say", text=part["text"])

        # tool-call arguments arrive as partial JSON; decode as they stream
        for tcc in getattr(chunk, "tool_call_chunks", None) or []:
            # Only the first chunk of a tool call carries an id, and the index
            # restarts with every assistant message, so the id is the only
            # reliable boundary. Continuation chunks (id=None) keep the step.
            tid = tcc.get("id")
            key = tid or current_key
            if key != current_key or current_key is None:
                current_key = key or f"idx-{tcc.get('index')}-{step['n']}"
                raw_args = ""
                last_code = ""
                step["n"] += 1
                em.emit("step_start", step=step["n"], title="writing python")

            frag = tcc.get("args") or ""
            if not frag:
                continue
            raw_args += frag
            code = _extract_partial_code(raw_args)
            if code and code != last_code:
                last_code = code
                em.emit("code", step=step["n"], text=code)
