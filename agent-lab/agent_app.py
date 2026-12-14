"""教学用确定性图：没有调用大模型，不声称实现了模型 Function Calling。"""
import os
import re
from typing import TypedDict

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field
from langgraph.graph import END, START, StateGraph

TRADE_BASE_URL = os.getenv("TRADE_BASE_URL", "http://127.0.0.1:18086").rstrip("/")


class State(TypedDict, total=False):
    question: str
    intent: str
    program_id: str
    answer: str
    trace: list[str]


def classify(state: State) -> State:
    text = state["question"]
    trace = ["classify"]
    if any(word in text for word in ("下单", "买票", "购买")):
        return {"intent": "write", "trace": trace}
    match = re.search(r"\d+", text)
    if any(word in text for word in ("节目", "演出")) and match:
        return {"intent": "program", "program_id": match.group(), "trace": trace}
    return {"intent": "unknown", "trace": trace}


def route(state: State) -> str:
    return state["intent"]


def query_program(state: State) -> State:
    trace = state["trace"] + ["tool:query_program"]
    try:
        # Long ID 按字符串传输，避免 JavaScript 数字精度丢失。
        response = httpx.post(f"{TRADE_BASE_URL}/program/detail/v2", json={"id": state["program_id"]}, timeout=3.0)
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 0 or not isinstance(payload.get("data"), dict):
            return {"answer": "没有查询到节目，或交易服务返回业务错误。", "trace": trace}
        data = payload["data"]
        name = data.get("title") or data.get("name") or "未提供名称"
        return {"answer": f"节目 {state['program_id']}：{name}", "trace": trace}
    except (httpx.HTTPError, ValueError):
        return {"answer": "交易服务暂不可用，请稍后重试。", "trace": trace + ["tool:error"]}


def confirm(state: State) -> State:
    return {"answer": "下单属于写操作，需要先确认。本演示不会执行下单。", "trace": state["trace"] + ["confirmation_required"]}


def unknown(state: State) -> State:
    return {"answer": "请提供节目编号，例如：查询节目 1001。", "trace": state["trace"] + ["ask_clarification"]}


graph = StateGraph(State)
graph.add_node("classify", classify)
graph.add_node("program", query_program)
graph.add_node("write", confirm)
graph.add_node("unknown", unknown)
graph.add_edge(START, "classify")
graph.add_conditional_edges("classify", route, {"program": "program", "write": "write", "unknown": "unknown"})
for node in ("program", "write", "unknown"):
    graph.add_edge(node, END)
workflow = graph.compile()

app = FastAPI(title="秒杀 Agent 教学示例")


class Request(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@app.post("/agent/chat")
//定义了请求对象  python通过request.question取到了我们问的问题
def chat(request: Request):
    //把问题传给了langgraph 将结果返回给了网页
    result = workflow.invoke({"question": request.question})
    return {"answer": result["answer"], "trace": result["trace"]}
