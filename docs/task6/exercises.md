# Task6 第六章习题解答

按上游第六章的六道习题逐项作答。AutoGen、AgentScope 与 CAMEL 的扩展在这里作为设计方案，猎人角色的数据模型可独立验证。本次 LangGraph 扩展为合成二维轨迹审核，已实际完成时间修正、复检、接受和 END，详见[原创 demo 记录](demo-result.json)与[教程复现记录](tutorial-result.json)。框架资料核对日期为 2026 年 11 月 30 日。 [第六章及全部习题](https://github.com/datawhalechina/hello-agents/blob/2eb1c7547018b519b85cb57acf5533f12d65bf8e/docs/chapter6/%E7%AC%AC%E5%85%AD%E7%AB%A0%20%E6%A1%86%E6%9E%B6%E5%BC%80%E5%8F%91%E5%AE%9E%E8%B7%B5.md#习题)

## 1. AutoGen 与 LangGraph 的协作和控制

| 维度 | AutoGen 课程示例 | LangGraph 课程示例 |
| --- | --- | --- |
| 协作模式 | 不同角色共享对话，团队按规则选择发言者 | 节点读取状态，返回更新字段，由边连接后续工作 |
| 控制方式 | 轮询团队规定顺序，消息结束条件控制停止 | 常规边、条件边和状态字段表达顺序、分支与循环 |
| 适用场景 | 需求分析、编写、评审等需要角色交流的任务 | 检索、验证、修订等需要明确条件和状态的任务 |
| 调试入口 | 角色消息、工具执行结果、下一位发言者和结束原因 | 节点输入输出、路由条件、检查点和迭代次数 |

两种方式可以结合。AutoGen 也提供选择式群聊和图式流程，LangGraph 的节点中也可以组织多个角色。上表比较的是课程中展示的用法。 [AutoGen SelectorGroupChat](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/selector-group-chat.html) · [AutoGen GraphFlow](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/graph-flow.html) · [LangGraph 概览](https://docs.langchain.com/oss/python/langgraph/overview)

涌现式协作允许模型根据上下文提出分工、讨论和下一步，适合任务路径尚需探索的情况。它需要额外检查讨论是否推进、结果是否有依据。显式控制把允许的步骤和跳转条件写进程序，能固定验收关口，也要求开发者提前表达失败路径。我的取舍是把开放的方案讨论交给角色，把字段合法性、资源预算、执行权限和结束判定写成可检查的规则。

## 2. 扩展 AutoGen 软件开发团队

需求变化时，我会保存 `requirement_version`、代码版本、未解决问题和测试结果，再用控制器选择下一个角色。结构化的需求变更事件使产品经理重新确认需求，旧版本的测试结果继续作为历史保存。对应新版本的实现、审查和测试完成后，才进入交付判定。归档 AutoGen 的 `SelectorGroupChat` 支持自定义选择函数，这可以作为课程扩展的实现入口。 [AutoGen SelectorGroupChat](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/selector-group-chat.html)

| 触发情况 | 下一位角色 | 需要产生的结果 |
| --- | --- | --- |
| 需求版本变化 | 产品经理 | 变更范围、验收条件、受影响的功能 |
| 需求已确认 | 工程师 | 对应需求版本的代码与说明 |
| 代码评审发现问题 | 工程师 | 对问题编号逐项修订 |
| 评审通过 | QA | 实际执行的测试结果 |
| 测试失败 | 工程师 | 对失败用例修复后重新审查和测试 |
| 测试通过且验收项齐全 | 交付控制器 | 交付版本与证据清单 |

新增 QA 的系统消息可以这样设计。

```text
你是本项目的测试工程师。依据已确认的需求版本和验收条件检查提交的代码。
覆盖正常输入、边界输入、失败路径，以及本次变更涉及的回归用例。
通过已配置的代码执行工具运行测试，保留命令、退出码和关键日志。
将未执行、执行失败和断言失败分别记录。
输出需求版本、代码版本、测试用例、执行结果、待修复问题和下一位责任角色。
只有实际执行结果支持通过时，才报告该项测试通过。
```

QA 需要连接实际执行工具。`UserProxyAgent` 可以收集人的输入，自动运行代码则可以由独立的 `CodeExecutorAgent` 和执行器承担。提示词中的职责要有对应的执行组件。 [AutoGen 用户交互文档](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/human-in-the-loop.html) · [AutoGen 代码执行迁移示例](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/migration-guide.html)

对话质量监控可以在每轮回复后检查四项信息。结构检查确认必填字段与角色合法，任务检查确认回复关联当前需求或问题编号，进展检查观察代码、测试或未解决问题是否变化，预算检查记录模型调用、耗时与轮次。举例而言，同一问题连续两轮没有新证据时，控制器可以要求责任角色返回具体阻塞原因。达到配置的总预算后，返回当前交付物和未解决项。结束条件同时检查验收状态，保存停止原因。 [AutoGen 结束条件文档](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/termination.html)

本题沿用课程的 AutoGen 设计讨论。当前微软仓库已归档，官方提供到 Microsoft Agent Framework 的迁移入口，复现时应固定课程所需依赖，并记录采用的 API 版本。 [AutoGen 官方维护说明](https://github.com/microsoft/autogen)

## 3. AgentScope 消息、猎人角色和分布式一致性

消息机制把发送者、接收者、内容和上下文显式表达出来。多个参与者可以订阅公共事件，特定角色也可以只接收私有事件，主持器据此组织讨论与收集结果。这适合游戏、协商和需要记录交互过程的任务。课程中的 `MsgHub` 可用于管理参与者之间的消息分发，存储后端和跨进程通信仍需要各自的配置与验证。当前 AgentScope 2.x 接口有变化，下面的数据模型设计独立于框架导入路径。 [AgentScope 1.0.0 MsgHub 源码](https://github.com/agentscope-ai/agentscope/blob/v1.0.0/src/agentscope/pipeline/_msghub.py) · [AgentScope 2.0.12 发布记录](https://github.com/agentscope-ai/agentscope/releases/tag/v2.0.12)

猎人规则在本设计中约定为，主持器确认其获得死亡反击机会后，可以射击一名当前存活的其他玩家，或放弃机会。是否允许某种死亡原因触发反击，由主持器按本局规则计算 `can_shoot`。模型返回候选动作，程序用当前游戏快照验证。

```python
from typing import Literal, Self
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator


class HunterAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    actor_id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    state_version: int = Field(ge=0)
    action: Literal["shoot", "skip"]
    target_id: str | None = Field(default=None, min_length=1)
    reason: str = Field(min_length=1, max_length=160)

    @model_validator(mode="after")
    def check_game_snapshot(self, info: ValidationInfo) -> Self:
        context = info.context or {}
        if context.get("phase") != "hunter_reaction":
            raise ValueError("当前阶段不能提交猎人动作")
        if self.actor_id != context.get("hunter_id"):
            raise ValueError("行动者与本轮猎人不一致")
        if not context.get("can_shoot", False):
            raise ValueError("当前没有可使用的反击机会")
        if (
            self.event_id != context.get("event_id")
            or self.state_version != context.get("state_version")
        ):
            raise ValueError("事件或状态版本已变化")
        if self.action == "shoot":
            alive = context.get("alive_player_ids", set())
            if self.target_id == self.actor_id or self.target_id not in alive:
                raise ValueError("射击目标必须是当前存活的其他玩家")
        elif self.target_id is not None:
            raise ValueError("放弃射击时 target_id 应为空")
        return self


snapshot = {
    "phase": "hunter_reaction",
    "hunter_id": "hunter-1",
    "event_id": "death-12",
    "state_version": 12,
    "can_shoot": True,
    "alive_player_ids": {"player-2", "player-3"},
}
action = HunterAction.model_validate(
    {
        "actor_id": "hunter-1",
        "event_id": "death-12",
        "state_version": 12,
        "action": "shoot",
        "target_id": "player-2",
        "reason": "依据本轮公开讨论选择目标",
    },
    context=snapshot,
)
```

该片段已在当前虚拟环境的 Pydantic 2.14.3 下独立核对，两种合法动作通过，十种非法动作或状态被拒绝。静态字段约束负责格式，验证上下文负责阶段、角色、目标和版本。控制器提交动作时还需在同一事务中复查版本、记录事件已处理、消耗机会并更新目标状态，避免并发时重复射击。`model_validate(..., context=...)` 与模型级验证器的用法来自 Pydantic 官方文档。 [Pydantic 验证器与上下文](https://docs.pydantic.dev/latest/concepts/validators/#validation-context)

分布式游戏会遇到消息重复、乱序、超时、节点重连和私有信息隔离。我的方案是按 `game_id` 维护权威状态，每条事件包含 `event_id`、回合、阶段、序号、发送者、接收范围和状态版本。控制器按顺序提交状态变更，用事件标识去重，用版本检查拒绝过期动作。缺失序号时先补齐事件或恢复快照，重连玩家只获得本角色可见的快照。讨论可以并发收集，计票和生命状态变更统一提交。超时后的默认动作写进本局规则，保证同一批事件能重放出相同结果。

## 4. CAMEL 结束冲突与 Workforce

我会把 `<CAMEL_TASK_DONE>` 作为结束提议交给控制器。控制器检查章节覆盖、关键主张的来源、未解决问题和两位角色的评审意见。一方要求继续时，先把分歧变成具体问题，例如缺少某节或某个结论没有来源，再分配给相应角色修订。仍有争议时，可以加入一位独立审阅者，依据同一清单提出裁定。超过设定的协商轮次，就保存草稿和争议清单，输出待审状态，保留继续处理的入口。

截至核对日，CAMEL 官方文档中的 `Workforce` 由编排器管理任务生命周期，`task_agent` 负责拆分任务，`coordinator_agent` 分派工作，执行者可以使用单智能体或角色扮演工作单元。结果可以成为后续任务的依赖，系统还提供失败处理及回调。下面把这个结构与课程的轮询群聊并列表示。 [CAMEL Workforce 官方文档](https://docs.camel-ai.org/key_modules/workforce)

```mermaid
flowchart TB
    subgraph AG[AutoGen 课程轮询群聊]
        AT[开发任务] --> TEAM[RoundRobinGroupChat]
        TEAM --> PM[产品经理]
        PM --> ENG[工程师]
        ENG --> REVIEW[代码审查员]
        REVIEW --> USER[用户代理]
        USER --> CHECK{结束条件}
        CHECK -- 继续 --> PM
        CHECK -- 达到条件 --> AD[团队结果]
    end
    subgraph WF[CAMEL Workforce]
        WT[任务] --> SPLIT[task_agent 拆分]
        SPLIT --> COORD[coordinator_agent 分派]
        COORD --> W1[检索工作单元]
        COORD --> W2[写作工作单元]
        COORD --> W3[审阅工作单元]
        W1 --> RESULTS[结果与任务依赖]
        W2 --> RESULTS
        W3 --> RESULTS
        RESULTS --> NEXT{任务状态}
        NEXT -- 后续任务或恢复 --> COORD
        NEXT -- 完成 --> WD[汇总结果]
    end
```

课程轮询群聊的基本调度单位是发言轮次，Workforce 的基本调度单位是分解后的任务及其结果依赖。后者可以让独立任务并行执行，也需要明确输入、完成标准和失败归属。AutoGen 的选择式群聊和 GraphFlow 还能扩展其控制方式，设计时应比较具体编排机制。 [AutoGen SelectorGroupChat](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/selector-group-chat.html) · [AutoGen GraphFlow](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/graph-flow.html)

## 5. LangGraph 三种流程

课程三步问答的主路径如下。理解节点写入用户需求与检索词，搜索节点写入结果或失败状态，回答节点根据该状态组织答复，两种搜索结果都会进入回答节点。 [第六章 6.5.2 三步问答助手](https://github.com/datawhalechina/hello-agents/blob/2eb1c7547018b519b85cb57acf5533f12d65bf8e/docs/chapter6/%E7%AC%AC%E5%85%AD%E7%AB%A0%20%E6%A1%86%E6%9E%B6%E5%BC%80%E5%8F%91%E5%AE%9E%E8%B7%B5.md#652-三步问答助手)

```mermaid
flowchart LR
    START([START]) --> U[理解问题并生成检索词]
    U -- user_query 与 search_query --> S[搜索]
    S -- 结果与 searched 状态 --> A[回答]
    S -- 错误与 search_failed 状态 --> A
    A -- final_answer 与 completed 状态 --> END([END])
```

扩展反思时，我会检查答案是否覆盖问题所需字段、证据是否支持结论，以及引用能否对应来源。字数可以用于发现遗漏的线索，再结合这些检查决定下一步。状态中增加失败原因、检索次数和修订次数，配置总预算。

```mermaid
flowchart TD
    START([START]) --> U[理解需求]
    U --> S[搜索并保存来源]
    S --> A[生成回答]
    A --> Q{质量检查}
    Q -- 覆盖完整且证据充分 --> R[保存最终结果]
    Q -- 证据不足且有预算 --> S
    Q -- 表达或格式需修订且有预算 --> A
    Q -- 达到预算或持续无进展 --> P[保存当前结果与未解决项]
    R --> END([END])
    P --> END
```

条件边只读取状态决定方向，节点负责返回更新字段。每次回到搜索或生成节点时递增相应计数，达到应用预算后返回明确的停止原因。再配置图的 `recursion_limit`，为图执行提供额外的运行上限。 [LangGraph 分支与循环](https://docs.langchain.com/oss/python/langgraph/graph-api-control-flow) · [LangGraph 状态更新](https://docs.langchain.com/oss/python/langgraph/graph-api-state)

更复杂的选题是合成轨迹候选审核。候选包含二维 x/y 坐标序列和时间戳，程序计算工作区域、速度、起终点及整条线段与膨胀障碍圆的碰撞情况。模型读取检查结果，输出候选标识与 `retime`、`accept` 或 `reject` 决策。应用校验决策字段，并在接受时重新检查候选版本与约束。

| 合成候选 | 预设问题 | 允许的处理方向 |
| --- | --- | --- |
| 直达短路径 | 碰撞代理检查与速度检查失败 | 返回失败依据，选择其他候选 |
| 绕行路径 | 几何检查通过，速度超限 | 延长执行时间，再重新检查 |
| 越界路径 | 工作空间检查失败 | 返回越界依据，选择其他候选 |

延长时间可以降低同一条路径的速度，路径几何保持原值，因此修订后仍要重新执行全部检查。最终报告保留原始与修正后候选、检查数值、模型决策、修订记录和停止原因。检查范围与合成环境的定义一起保存，便于复现。

```mermaid
flowchart TD
    START([START]) --> LOAD[load 载入合成候选与约束]
    LOAD --> ASSESS[assess 确定性检查]
    ASSESS --> PLAN[plan 模型输出结构化决策]
    PLAN --> APPLY[apply 校验并应用决策]
    APPLY -- retime 且预算允许 --> ASSESS
    APPLY -- accept 且当前检查通过 --> REPORT[report 再核对并汇总结果]
    APPLY -- reject 或预算耗尽 --> FAIL[report 记录未接受原因]
    APPLY -- 决策校验失败 --> FAIL
    REPORT --> END([END])
    FAIL --> END
```

这张图对应本次实际扩展。已验证的正常路径为 `load → assess → plan → apply(retime) → assess → plan → apply(accept) → report`。循环的价值在于让修订必须重新经过检查，并使模型决策关联到具体的候选和数值。实际执行状态由配套运行记录提供。

## 6. 三类产品的框架选型

| 产品 | 选择及主要理由 | 架构中的验收重点 |
| --- | --- | --- |
| A 高并发客服 | AgentScope，组合模型、工具、会话状态和服务层 | 并发下的延迟、正确率、状态隔离、故障恢复与水平扩展 |
| B 科研写作 | CAMEL Workforce，分派研究、写作和审阅任务 | 引用依据、研究主张与实验数据的对应关系、修订进展 |
| C 风控审批 | LangGraph，以状态和条件边表达审批流程 | 规则版本、分支依据、人工复核、恢复执行和审计记录 |

A 的服务层可以使用无状态工作进程，按会话标识读取外部状态，模型与检索后端独立扩容。高频且稳定的问答可使用经过验证的缓存与检索结果，模型处理需要生成的部分。必须先定义响应时间衡量完整答复还是首个 token，再按真实问题长度和流量组成压测。1000+ QPS、低于 2 秒和全天运行都是待验证的容量目标。举例而言，1000 次请求每秒、平均总耗时 0.8 秒时，稳态约有 800 个在途请求，实际资源需求还取决于峰值、排队和模型吞吐。应记录目标负载下的尾延迟、错误率、质量、扩容效率及节点故障恢复结果。 [AgentScope 官方接口与组件](https://github.com/agentscope-ai/agentscope/blob/v2.0.12/src/agentscope/agent/_agent.py)

B 可以把文献检索与证据表交给研究工作单元，章节草稿交给写作工作单元，主张与引用核对交给审阅工作单元。先完成有依赖的研究，再撰写对应章节，独立章节可以并行推进。缺少实验数据时保留待补项目，最终交付同时包含正文、来源表和修改记录。用任务完成清单、轮次与成本预算约束自主讨论，依据可复查的研究材料判断进展。 [CAMEL Workforce 官方文档](https://docs.camel-ai.org/key_modules/workforce)

C 按资料审核、风险评估、额度计算、规则检查、人工复核和最终决策建图。计算与硬性条件由版本化规则执行，模型可提取资料和生成说明。人工复核节点用持久化检查点暂停，收到复核结果后以同一线程标识恢复。每次状态变更记录申请标识、输入版本、规则版本、执行结果和操作者，外部状态更新使用业务事件标识去重。上线验收还需结合业务实际规则检查所有分支、重放和中断恢复。 [LangGraph 持久化](https://docs.langchain.com/oss/python/langgraph/persistence) · [LangGraph 人工中断与恢复](https://docs.langchain.com/oss/python/langgraph/interrupts)
