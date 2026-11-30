完成第六章「框架应用开发实践」的 LangGraph 本机实践。新增与教程搜索问答不同的「合成二维轨迹候选审核」demo，实际跑完检查 → 模型决策 → 时间修正 → 复检 → 接受 → 报告 → END。

- [Task6 中文学习心得](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/docs/task6/reflections.md)
- [Task6 中文课程内容反馈](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/docs/task6/course-feedback.md)
- [Task6 操作过程、踩坑和中文学习笔记](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/docs/task6/learning-notes.md)
- [第六章六道习题解答](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/docs/task6/exercises.md)
- [视频画面学习记录](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/docs/task6/video-study.md)
- [原创 demo 完整流程截图](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/docs/task6/demo-terminal.jpg)

原创 demo 使用真实 LangGraph 1.2.24 和已有 Ollama qwen3.5:4b。模型选择 detour 候选，工具保持空间路径不变，将时长从 3 调整为约 5.386667；再次检查最大速度约 1.485149，低于本例上限 1.5。模型随后接受，图正常到达 END。结果保留两次真实模型调用、检查数值与完整轨迹。[demo 代码](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/code/chapter6/Demo.py) · [真实执行结果](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/docs/task6/demo-result.json)

同时适配并跑通教材 LangGraph 三步问答，实际调用 Tavily 检索官方资料并生成带来源的回答。[教程复现结果](https://github.com/XINTIANYUAN/hello_agents/blob/v1.6/docs/task6/tutorial-result.json)

26 项离线测试通过，覆盖几何检查、时间修正、模型错误接受、全局拒绝、循环上限和异常工具响应。已验证第一至第五章 22 个代码与配置文件与 v1.5 一致，原环境 24 个包的版本未变，新增 20 个依赖，`pip check` 通过，Task5 本机服务仍健康。API Key、本机凭证和排错下载目录未提交。

本例使用合成二维静态场景，未连接真实硬件；InMemorySaver 为进程内检查点。其他框架的扩展习题区分设计方案与实际验证。视频学习记录来自覆盖全时长的公开预览画面与内嵌字幕，完整连续音视频观看未验证。
