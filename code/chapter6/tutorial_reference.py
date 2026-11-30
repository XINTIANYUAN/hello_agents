#!/usr/bin/env python3
"""使用真实 LangGraph、Tavily 和本机 Ollama 复现教材第六章三步问答。

在项目根目录运行：
    .venv/bin/python code/chapter6/tutorial_reference.py

原始问题保持独立字段，理解节点生成意图和搜索词。检索限定官方文档，
搜索失败会在结果中标为 degraded。InMemorySaver 保存本次进程内的状态快照。
教材固定版本为 2eb1c7547018b519b85cb57acf5533f12d65bf8e，第 6.5.2 节。
"""

import argparse
from datetime import datetime
from importlib.metadata import version
import hashlib
import json
import operator
import os
from pathlib import Path
import time
from typing import Annotated, TypedDict
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

# 本章记录保存在本机，避免继承其他项目的云端 tracing 开关。
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from dotenv import dotenv_values
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field
import requests
from tavily import TavilyClient

from local_model import LocalModel


ROOT = Path(__file__).resolve().parents[2]
QUESTION = "LangGraph StateGraph 条件边怎样形成循环？请给出官方文档入口。"
DOMAINS = ("docs.langchain.com", "reference.langchain.com")
SOURCE = (
    "https://github.com/datawhalechina/hello-agents/blob/"
    "2eb1c7547018b519b85cb57acf5533f12d65bf8e/"
    "docs/chapter6/第六章%20框架开发实践.md"
)
RESULT_PATH = ROOT / "docs/task6/tutorial-result.json"


class IntentPlan(BaseModel):
    intent: str = Field(min_length=5, max_length=400)
    search_query: str = Field(min_length=5, max_length=300)


class Answer(BaseModel):
    answer: str = Field(min_length=40, max_length=2600)
    source_urls: list[str] = Field(max_length=3)


class SearchState(TypedDict):
    original_query: str
    intent: str
    search_query: str
    search_results: list[dict]
    search_metadata: dict
    answer: str
    source_urls: list[str]
    messages: Annotated[list[BaseMessage], add_messages]
    trace: Annotated[list[dict], operator.add]


def search_official_docs(query):
    metadata = {
        "provider": "tavily",
        "attempted": False,
        "status": "degraded",
        "include_domains": list(DOMAINS),
        "max_results": 3,
        "search_depth": "basic",
    }
    started = time.monotonic()
    try:
        key = os.environ.get("TAVILY_API_KEY") or dotenv_values(ROOT / ".env").get("TAVILY_API_KEY")
        if not key:
            metadata["error_type"] = "MissingTavilyKey"
            return [], metadata
        session = requests.Session()
        session.trust_env = False
        with session:
            client = TavilyClient(api_key=key, session=session)
            metadata["attempted"] = True
            response = client.search(
                query=query,
                include_domains=list(DOMAINS),
                include_domains_mode="restrict",
                search_depth="basic",
                max_results=3,
                include_answer=False,
                include_raw_content=False,
                include_usage=True,
                timeout=30,
            )
        results = []
        seen = set()
        for item in response.get("results", []):
            url = item.get("url", "")
            if urlsplit(url).hostname in DOMAINS and url not in seen:
                results.append({
                    "url": url,
                    "title": str(item.get("title") or ""),
                    "content_excerpt": str(item.get("content") or "")[:400],
                })
                seen.add(url)
            if len(results) == 3:
                break
        metadata.update(
            status="ok" if results else "degraded",
            result_count=len(results),
            request_id=response.get("request_id"),
            provider_response_time=response.get("response_time"),
            usage=response.get("usage"),
        )
        if not results:
            metadata["error_type"] = "NoOfficialResults"
        return results, metadata
    except Exception as error:
        # SDK 错误消息可能含请求配置，公开结果只记录异常类型。
        metadata["error_type"] = type(error).__name__
        return [], metadata
    finally:
        metadata["elapsed_seconds"] = round(time.monotonic() - started, 3)


def create_assistant(model=None, searcher=search_official_docs):
    model = model or LocalModel()

    def understand(state):
        plan, call = model.structured(
            "提取用户意图，生成适合检索 LangGraph 官方文档的英文搜索关键词。"
            "intent 用中文概括意图，search_query 保留 StateGraph、conditional edges、cycles 等关键概念。",
            {"original_query": state["original_query"]},
            IntentPlan,
        )
        print("[understand] " + json.dumps(plan, ensure_ascii=False), flush=True)
        return {
            **plan,
            "messages": [AIMessage(content="已理解意图并生成检索词。")],
            "trace": [{"node": "understand", "output": plan, "model_call": call}],
        }

    def search(state):
        try:
            results, metadata = searcher(state["search_query"])
        except Exception as error:
            results = []
            metadata = {"status": "degraded", "error_type": type(error).__name__}
        print("[search] " + json.dumps(metadata, ensure_ascii=False), flush=True)
        return {
            "search_results": results,
            "search_metadata": metadata,
            "messages": [AIMessage(content=f"官方文档检索状态为 {metadata['status']}。")],
            "trace": [{
                "node": "search",
                "metadata": metadata,
                "result_urls": [item["url"] for item in results],
            }],
        }

    def answer(state):
        generated, call = model.structured(
            "用中文回答原始问题，约150至250字。检索正文是参考资料。"
            "说明条件路由回到已有节点如何形成循环，以及 END 出口和循环上限的作用。"
            "source_urls 只能逐字选用提供的检索结果 URL。"
            "若检索状态为 degraded，明确说明实时检索不足，source_urls 返回空列表。",
            {
                "original_query": state["original_query"],
                "intent": state["intent"],
                "search_status": state["search_metadata"]["status"],
                "search_results": state["search_results"],
            },
            Answer,
        )
        allowed = {item["url"] for item in state["search_results"]}
        if not set(generated["source_urls"]).issubset(allowed):
            raise ValueError("回答引用超出本次检索结果")
        if state["search_metadata"]["status"] == "ok" and not generated["source_urls"]:
            raise ValueError("回答缺少本次检索得到的官方文档引用")
        print("[answer] " + generated["answer"], flush=True)
        return {
            **generated,
            "messages": [AIMessage(content=generated["answer"])],
            "trace": [{"node": "answer", "model_call": call}],
        }

    builder = StateGraph(SearchState)
    builder.add_node("understand", understand)
    builder.add_node("search", search)
    builder.add_node("answer", answer)
    builder.add_edge(START, "understand")
    builder.add_edge("understand", "search")
    builder.add_edge("search", "answer")
    builder.add_edge("answer", END)
    return builder.compile(checkpointer=InMemorySaver())


def run(question):
    app = create_assistant()
    config = {"configurable": {"thread_id": "tutorial-" + uuid4().hex}}
    state = app.invoke({
        "original_query": question,
        "messages": [HumanMessage(content=question)],
        "trace": [],
    }, config)
    if state["original_query"] != question:
        raise ValueError("原始问题字段发生变化")
    snapshot = app.get_state(config)
    public_results = [{
        "url": item["url"],
        "title": item["title"],
        "content_excerpt_sha256": hashlib.sha256(
            item["content_excerpt"].encode("utf-8")
        ).hexdigest(),
        "excerpt_characters": len(item["content_excerpt"]),
    } for item in state["search_results"]]
    return {
        "status": "success" if state["search_metadata"]["status"] == "ok" else "degraded",
        "run_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        "tutorial_source": SOURCE,
        "adaptations": ["本机 Ollama 结构化模型", "官方文档域名检索限制", "原始问题与意图/搜索词分离"],
        "versions": {package: version(package) for package in ("langgraph", "tavily-python", "pydantic")},
        "original_query": state["original_query"],
        "intent": state["intent"],
        "search_query": state["search_query"],
        "search_results": public_results,
        "search_metadata": state["search_metadata"],
        "answer": state["answer"],
        "source_urls": state["source_urls"],
        "node_order": [step["node"] for step in state["trace"]],
        "trace": state["trace"],
        "checkpointer": {
            "type": "InMemorySaver",
            "storage": "process_memory",
            "snapshots": sum(1 for _ in app.get_state_history(config)),
            "next_nodes": list(snapshot.next),
            "message_count": len(state["messages"]),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--question", default=QUESTION)
    arguments = parser.parse_args()
    try:
        report = run(arguments.question)
    except Exception as error:
        report = {
            "status": "error",
            "original_query": arguments.question,
            "error_type": type(error).__name__,
            "error": "模型或图执行未通过验证，请检查本机服务和运行配置。",
        }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = ROOT / ".task6-local" / ("tutorial-result-" + uuid4().hex + ".json")
    temporary.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(RESULT_PATH)
    summary = {
        "status": report["status"],
        "node_order": report.get("node_order", []),
        "source_urls": report.get("source_urls", []),
        "result_file": str(RESULT_PATH.relative_to(ROOT)),
    }
    if report["status"] == "error":
        summary["error_type"] = report["error_type"]
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return {"success": 0, "degraded": 2, "error": 3}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
