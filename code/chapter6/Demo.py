"""LangGraph 原创 demo：合成二维轨迹检查、时间修正、复检与报告。"""

import argparse
import copy
from datetime import datetime, timezone
import importlib.metadata
import json
import operator
import os
from pathlib import Path
from typing import Annotated, Literal, TypedDict
from uuid import uuid4

# 本例只记录本机文件，避免继承其他项目的云端 tracing 开关。
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from local_model import LocalModel, ModelError
from trajectory import evaluate_candidate, retime_candidate, validate_scene


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["retime", "accept", "reject"] = Field(description="retime 修正一个候选，accept 接受一个候选，reject 表示全部候选均无解。")
    candidate_id: str | None = Field(description="retime/accept 指定候选 ID；全局 reject 必须为 null。")
    reason: str = Field(min_length=1, max_length=240)


class State(TypedDict, total=False):
    scene: dict
    candidates: list[dict]
    evaluations: list[dict]
    decision: dict
    attempts: int
    feedback: str
    status: str
    selected: dict | None
    report: dict
    trace: Annotated[list[dict], operator.add]
    llm_calls: Annotated[list[dict], operator.add]


SYSTEM = """你为一个合成二维数字孪生场景选择轨迹。只输出符合 JSON schema 的操作和一句简短依据。
依据 evaluations 中的确定性检查结果选择，不自行重算或声称修复。
retime 只能修正速度超限，不能改变空间路径；有 collision、workspace、start_goal 的候选不能靠 retime 解决。
优先选取可行路径。若尚无 passed=true 的候选，但有仅包含 speed 违规的候选，调用 retime。
有 passed=true 的候选时，调用 accept。只有没有可用候选且无法用 retime 修正时才 reject。
每次只给一个操作，candidate_id 必须来自候选；reject 的 candidate_id 为 null。
allowed_actions 是程序依据检查结果生成的可用操作范围，必须从中选择。
不能因为一个候选越界而拒绝仍有其他可修正候选的整个任务。
阅读 feedback 后修正操作，不输出逐步思考。"""


def build_graph(model, max_decisions=4):
    if isinstance(max_decisions, bool) or not isinstance(max_decisions, int) or not 1 <= max_decisions <= 8:
        raise ValueError("max_decisions 应为 1 至 8 的整数")

    def load(state):
        validate_scene(state["scene"])
        return {
            "candidates": copy.deepcopy(state["scene"]["candidates"]),
            "attempts": 0, "feedback": "", "status": "running", "selected": None,
            "trace": [{"node": "load", "scene_id": state["scene"]["scene_id"]}],
        }

    def assess(state):
        checks = [evaluate_candidate(state["scene"], candidate) for candidate in state["candidates"]]
        return {"evaluations": checks, "trace": [{"node": "assess", "evaluations": checks}]}

    def plan(state):
        allowed = []
        for item in state["evaluations"]:
            if item["passed"]:
                allowed.append({"action": "accept", "candidate_id": item["candidate_id"]})
            elif {violation["code"] for violation in item["violations"]} == {"speed"}:
                allowed.append({"action": "retime", "candidate_id": item["candidate_id"]})
        if not allowed:
            allowed = [{"action": "reject", "candidate_id": None}]
        try:
            decision, metadata = model.structured(
                SYSTEM,
                {"evaluations": state["evaluations"], "allowed_actions": allowed, "feedback": state["feedback"],
                 "remaining_decisions": max_decisions - state["attempts"]},
                Decision,
            )
            # 注入的测试模型也必须经过相同边界校验。
            decision = Decision.model_validate(decision).model_dump()
        except (ModelError, ValueError) as error:
            decision = {"action": "retry", "candidate_id": None, "reason": str(error)[:240]}
            metadata = {"provider": "failed_call", "error": type(error).__name__}
        return {
            "decision": decision, "attempts": state["attempts"] + 1,
            "llm_calls": [metadata], "trace": [{"node": "plan", "decision": decision}],
        }

    def apply(state):
        decision = state["decision"]
        action, candidate_id = decision["action"], decision["candidate_id"]
        candidates = state["candidates"]
        candidate = next((item for item in candidates if item["id"] == candidate_id), None)
        result = {"node": "apply", "action": action, "candidate_id": candidate_id}
        feedback = ""
        if action == "retry":
            result["feedback"] = decision["reason"]
            return {"feedback": decision["reason"],
                    "status": "budget_exhausted" if state["attempts"] >= max_decisions else "running",
                    "trace": [result]}
        if action == "reject":
            repairable = any(item["passed"] or {v["code"] for v in item["violations"]} == {"speed"}
                             for item in state["evaluations"])
            if not repairable and candidate_id is None:
                return {"status": "rejected", "feedback": decision["reason"], "trace": [result]}
            feedback = "reject 表示全局无解，candidate_id 必须为 null；当前仍有可接受或仅需 retime 的候选。"
        elif candidate is None:
            feedback = "候选不存在，必须使用 evaluations 中的 candidate_id。"
        else:
            # 接受和修正均重新调用实际检查器，不能仅相信模型输出。
            check = evaluate_candidate(state["scene"], candidate)
            codes = {item["code"] for item in check["violations"]}
            if action == "accept" and check["passed"]:
                return {"status": "approved", "selected": candidate, "feedback": "所有本例检查通过。",
                        "trace": [{**result, "verification": check}]}
            if action == "retime" and codes == {"speed"}:
                repaired = retime_candidate(state["scene"], candidate)
                updated = [repaired if item["id"] == candidate_id else item for item in candidates]
                return {"candidates": updated, "feedback": "已修改时间参数，请根据下一次实际复检结果决定。",
                        "trace": [{**result, "before": candidate, "after": repaired}]}
            feedback = f"操作被检查器拒绝：action={action}, violations={sorted(codes)}。"
        result["feedback"] = feedback
        return {"feedback": feedback,
                "status": "budget_exhausted" if state["attempts"] >= max_decisions else "running",
                "trace": [result]}

    def route(state):
        if state["status"] != "running":
            return "report"
        return "report" if state["attempts"] >= max_decisions else "assess"

    def report(state):
        selected = state["selected"]
        check = evaluate_candidate(state["scene"], selected) if selected else None
        status = state["status"] if state["status"] != "running" else "budget_exhausted"
        if status == "approved" and (not check or not check["passed"]):
            raise RuntimeError("最终检查未通过，不能生成通过报告")
        data = {
            "status": status, "scene_id": state["scene"]["scene_id"],
            "selected_candidate": selected, "final_verification": check,
            "model_decisions": state["attempts"], "last_feedback": state["feedback"],
            "scope": "合成二维圆形机器人、静态圆障碍、直线段插值与速度上限检查；未连接真实硬件。",
        }
        return {"status": status, "report": data, "trace": [{"node": "report", "status": status}]}

    graph = StateGraph(State)
    for name, node in [("load", load), ("assess", assess), ("plan", plan), ("apply", apply), ("report", report)]:
        graph.add_node(name, node)
    graph.add_edge(START, "load")
    graph.add_edge("load", "assess")
    graph.add_edge("assess", "plan")
    graph.add_edge("plan", "apply")
    graph.add_conditional_edges("apply", route, {"assess": "assess", "report": "report"})
    graph.add_edge("report", END)
    return graph.compile(checkpointer=InMemorySaver())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", type=Path, default=Path(__file__).with_name("scenario.json"))
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[2] / "docs/task6/demo-result.json")
    parser.add_argument("--model", default=None)
    arguments = parser.parse_args()
    scene = json.loads(arguments.scene.read_text())
    graph = build_graph(LocalModel(model=arguments.model))
    config = {"configurable": {"thread_id": "task6-" + uuid4().hex[:10]}, "recursion_limit": 24}
    print("Task6 | LangGraph 原创数字孪生轨迹审核 | local Ollama", flush=True)
    for update in graph.stream({"scene": scene, "trace": [], "llm_calls": []}, config, stream_mode="updates"):
        for node, partial in update.items():
            if node == "assess":
                summary = {item["candidate_id"]: sorted({v["code"] for v in item["violations"]}) for item in partial["evaluations"]}
            elif node == "plan":
                summary = partial["decision"]
            elif node == "apply":
                summary = partial["trace"][0]
                if "after" in summary:
                    summary = {"action": summary["action"], "candidate_id": summary["candidate_id"],
                               "old_duration": summary["before"]["points"][-1]["t"] - summary["before"]["points"][0]["t"],
                               "new_duration": summary["after"]["points"][-1]["t"] - summary["after"]["points"][0]["t"]}
            else:
                summary = partial["trace"][0]
            print(f"[{node}] {json.dumps(summary, ensure_ascii=False)}", flush=True)
    snapshot = graph.get_state(config)
    state = snapshot.values
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "framework": "langgraph", "framework_version": importlib.metadata.version("langgraph"),
        "scenario": scene, **state["report"], "trace": state["trace"], "llm_calls": state["llm_calls"],
        "checkpoint_count": len(list(graph.get_state_history(config))),
        "checkpoint_storage": "InMemorySaver, process-local only",
        "graph_next": list(snapshot.next),
        "graph_finished": not snapshot.next,
    }
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    if result["status"] != "approved":
        raise SystemExit("流程已终止，但未获得通过本例约束的候选；请查看结果记录。")
    check = result["final_verification"]
    print(f"PASS | candidate={result['selected_candidate']['id']} | max_speed={check['max_speed_observed']:.6f} | duration={check['duration']:.6f}")
    print(f"END | checkpoints={result['checkpoint_count']} | report={arguments.output}")


if __name__ == "__main__":
    main()
