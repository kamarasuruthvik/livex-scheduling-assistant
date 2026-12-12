"""FastAPI server + single-page chat UI.

Run:  uvicorn app.server:app --reload
Then open http://127.0.0.1:8000
Env (see .env.example): CAL_API_KEY, CAL_EVENT_TYPE_ID, and
OPENAI_API_KEY or ANTHROPIC_API_KEY depending on LLM_PROVIDER.
"""
import os

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from .agent import Agent

app = FastAPI(title="LiveX scheduling assistant")
_agent = None


def get_agent():
    global _agent
    if _agent is None:
        event_type_id = os.environ.get("CAL_EVENT_TYPE_ID")
        _agent = Agent(
            os.environ["CAL_API_KEY"],
            int(event_type_id) if event_type_id else None,
        )
    return _agent


class ChatRequest(BaseModel):
    message: str


@app.get("/")
def index():
    return FileResponse(
        os.path.join(os.path.dirname(__file__), "..", "static", "index.html"))


@app.post("/api/chat")
def chat(req: ChatRequest):
    try:
        reply, tool_calls = get_agent().chat(req.message)
    except KeyError as exc:
        return JSONResponse(
            status_code=503,
            content={"reply": f"Missing {exc.args[0]} in .env. "
                              "Fill it in and restart the server.",
                     "tool_calls": []})
    except Exception as exc:  # noqa: BLE001 - shown in the UI, not a 500 page
        return JSONResponse(
            status_code=502,
            content={"reply": f"Something failed: {exc}", "tool_calls": []})
    return {"reply": reply, "tool_calls": tool_calls}
