# Task6 学习笔记 · 框架应用开发实践

2026 年 11 月 30 日，阅读第六章四个框架的原理与案例，选择 LangGraph 复现三步问答流程，并完成与教程不同的二维轨迹审核 demo。[课程原文][chapter] · [国内阅读](https://hello-agents.datawhale.cc/)

## 四个框架怎样组织协作

| 框架 | 教程案例 | 主要检查点 |
| --- | --- | --- |
| AutoGen | 产品经理、工程师、审查员和用户代理开发 Web 应用 | 谁接管下一轮、何时停止、代码是否实际执行测试。 |
| AgentScope | 三国狼人杀 | 消息可见范围、阶段顺序、结构化动作和游戏规则验证。 |
| CAMEL | 心理学家与作家协作写电子书 | 共同任务、角色互补、分歧处理和交付物验收。 |
| LangGraph | 理解 → 搜索 → 回答 | 状态更新、节点连接、失败状态和条件路由。 |

模型产生请求，框架组织执行，具体应用还要实现验收规则。群聊可以配合明确的交接规则，图节点也可以包含模型自主决策，选择框架时应检查实际控制机制。[六道习题解答](exercises.md)含全部子题、猎人动作模型与架构图。

## 环境沿用与安装

继续使用项目已有 Python 3.11.17 虚拟环境、requests、Pydantic、Tavily 和 Ollama。新增 LangGraph 1.2.24 及其依赖。安装前保存原环境版本并用 constraints 固定，解析结果为新增 20 个包，原有 24 个包的版本均未改变。第一至第五章代码、根依赖文件和配置模板与 v1.5 对比保留原样。[环境核对记录](environment-check.json)

```bash
cd /Users/xintianyuan/project/hello-agents
.venv/bin/python -m pip install -r code/chapter6/requirements.txt
.venv/bin/python -m pip check
.venv/bin/python code/chapter6/tutorial_reference.py
.venv/bin/python code/chapter6/Demo.py
```

版本固定在[本章依赖文件](../../code/chapter6/requirements.txt)。本机生成模型为 `qwen3.5:4b`，使用 `http://127.0.0.1:11434`。原创 demo 使用合成数据与本机模型。三步问答另外读取已有 `TAVILY_API_KEY`，保留在本机 `.env` 中。安装日志、课程下载和排错材料保存在 Git 忽略的 `.task6-local/`。本例关闭云端 tracing，调用与结果记录写入本机文件。

## 教程三步问答的实际复现

[tutorial_reference.py](../../code/chapter6/tutorial_reference.py)保留教程的 `START → understand → search → answer → END`。原始问题单独保存，理解结果与搜索词写入不同字段。模型接入改用本机 Ollama，Tavily 检索限定官方文档域名。

本次输入询问 StateGraph 的条件边怎样形成循环。实际经过两次模型调用和一次 Tavily 搜索，得到三条官方文档结果，回答附有本轮来源链接。检查点中的后续节点列表为空，流程已到达 END。[执行结果](tutorial-result.json) · [终端输出](tutorial-terminal.txt)

生成回答将「多个目标」与「形成循环」的关系说得过于简略。多个目标本身不构成循环，关键是路由回到已经经过的节点，并定义可达的结束条件。回答应与框架文档及实际图结构对照。[官方条件路由说明][control]

## 原创 demo：数字孪生轨迹候选审核

本例输入是静态圆形障碍物、矩形区域、圆形机器人半径、速度上限和三条候选路径。每段路径按相邻坐标直线插值。检查器计算整条线段与膨胀后障碍圆的最短距离，同时核对机器人外形是否越界、起终点是否匹配、时间是否递增和速度是否超限。

| 候选 | 初次检查 | 后续处理 |
| --- | --- | --- |
| shortcut | 碰撞且超速 | 保留失败证据，时间修正无法消除碰撞。 |
| detour | 仅超速 | 允许延长时间，再次检查。 |
| outside | 越界 | 时间修正无法消除越界。 |

模型通过 `submit_result` 工具提交 `retime / accept / reject` 决策，Pydantic 校验字段，应用检查候选 ID 和操作前提。`retime` 保留全部坐标，逐段延长时间并留 1% 速度余量。模型提出 `accept` 后，程序重新运行检查器，报告节点再核对一次结果。

```mermaid
flowchart TD
    S([START]) --> L[load 校验场景]
    L --> A[assess 检查所有候选]
    A --> P[plan 模型提交结构化操作]
    P --> X[apply 校验并执行操作]
    X -->|时间修正或可恢复错误，尚有轮次| A
    X -->|通过、无解或达到上限| R[report 最终复检与报告]
    R --> E([END])
```

实际模型先选择 `retime(detour)`，工具将总时长由 3 改为约 5.386667；复检通过后，模型选择 `accept(detour)`。最终路径长度为 8，最大速度约 1.485149，低于本例上限 1.5。运行使用两次真实模型调用，保存 10 个进程内检查点。[完整结果](demo-result.json) · [真实终端输出](demo-terminal.txt)

![LangGraph 原创 demo 完整循环](demo-terminal.jpg)

[图与执行器](../../code/chapter6/Demo.py) · [几何检查与时间修正](../../code/chapter6/trajectory.py) · [合成场景](../../code/chapter6/scenario.json) · [模型接入](../../code/chapter6/local_model.py)

这是一组可重复的二维算法练习，未连接真实硬件。检查范围由上述静态几何、直线段插值和速度规则定义，未建模加速度、动力学和移动障碍。

## 状态、合并与退出

候选列表和本轮检查结果采用替换更新；`trace` 和 `llm_calls` 使用追加 reducer，因此能保留修正前后的结果。节点只返回本次更新字段，路由函数只选择下一节点。`max_decisions` 默认是 4，另外设置图步数上限。[状态更新文档][state]

`reject` 表示全部候选都无解，只有没有通过或可重定时的候选时才能终止。接受未知候选、接受碰撞路径或对几何错误使用时间修正，都会被程序拒绝。超过预算生成未通过的报告，CLI 返回非零退出码。

`InMemorySaver` 用于本次进程内检查点与执行检查，不代表数据库持久化。本次没有宣称跨进程恢复；Task5 已有的 Redis 与 Qdrant 服务继续沿用其原配置。[检查点文档][persistence]

## 实际踩坑与修正

| 遇到的现象 | 修正与心得 |
| --- | --- |
| 本机 `/api/chat` 的 `format=JSON Schema` 返回 HTTP 501 | 探测到当前服务不提供该输出方式后，改为实际可用的原生工具调用，再用 Pydantic 验证参数。服务版本和模型能力需要分别核对。[Ollama 工具调用][tools] |
| 模型对 outside 给出 reject，提前结束整项任务 | 初版拒绝分支条件过宽。增加可用操作范围和全局无解检查，仍有可修正候选时继续执行。 |
| 只检查轨迹离散点，会漏掉点之间的穿障 | 使用线段到障碍中心的最近距离；机器人半径与障碍半径相加，接触也算碰撞。 |
| 模型接受一条路径，并不代表检查通过 | `accept` 与报告节点均重新调用确定性检查器，保留实际数值。 |
| 接口可能返回 null message、多个工具调用或未知工具 | 校验嵌套对象、调用数量、工具名和参数；异常进入受限重试与退出路径。 |
| 使用内存检查点后误认为重启也能恢复 | 明确保存后端与生命周期，需要跨进程恢复时另行配置持久存储。 |

## 验证与复现

```bash
.venv/bin/python -m unittest discover -s code/chapter6 -p 'test_*.py' -v
```

测试覆盖线段中途碰撞、切线接触、机器人外形越界、时间与数值合法性、修正后坐标保持、错误接受、全局拒绝条件、未知候选、模型响应异常和循环退出。测试中的模型响应为明确标记的离线替身，真实模型运行证据另存于 demo 与教程结果。[测试记录](tests.txt)

## 视频学习与后续理解

[视频学习记录](video-study.md)注明官方入口可访问情况、社区材料来源、实际核看画面与字幕范围。画面内容帮助将四个框架的角色与节点对应到代码。音轨和完整连续观看状态按实际情况记录。

本次心得是先定义业务验收，再让模型和框架参与执行。轨迹检查值、候选变动、决策和退出条件连起来后，才能解释一次成功或失败来自哪里。

[中文学习心得](reflections.md) · [中文课程反馈](course-feedback.md) · [六道习题](exercises.md)

[chapter]: https://github.com/datawhalechina/hello-agents/blob/2eb1c7547018b519b85cb57acf5533f12d65bf8e/docs/chapter6/第六章%20框架开发实践.md
[state]: https://docs.langchain.com/oss/python/langgraph/graph-api-state
[control]: https://docs.langchain.com/oss/python/langgraph/graph-api-control-flow
[persistence]: https://docs.langchain.com/oss/python/langgraph/persistence
[tools]: https://docs.ollama.com/capabilities/tool-calling
