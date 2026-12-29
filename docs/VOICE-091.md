# JevChat Plus 0.9.1-voice

启用长期记忆后，程序从当前会话最近 300 条记录里查找“对方发言后紧接着我回复”的组合。手动刷新使用裁剪后的历史，避免拿刚发的答案作当前示例。关闭长期记忆会停用这项新增统计，原有近期对话样本仍然生效。

- 相似场景达到 3 组，按关键词重合度和新近程度选最多 8 组。内置场景有倾诉、约时间、邀约、收尾、打趣和致谢。其他话题用词组重合度匹配。
- 相似场景不足，同一对象有至少 8 组有效样本时，仅统计最近最多 24 组的首句长度和空格使用情况。否则沿用上一版。
- 群聊按已识别的发言人名字筛选。相邻发言只能推测回复关系，昵称重复、OCR 漏识别、聊天标题重复仍会影响判断。
- 不训练模型，不建立额外档案。新增的统计文本提供给起草和排序，原有对话、样本、摘要与历史检索仍按原流程提交。统计文本中的口头禅只从固定列表中选择。
- 离线测试命令为 .venv/Scripts/python.exe -m unittest tools.test_profile tools.test_voice

如需退回上版，退出程序后用 backup/before-voice-091 中的 exe 覆盖 app 中同名文件。备份中的 main.py、version.py、persona.py 和 questions.py 分别对应 src/main.py、src/app/version.py、src/core/persona.py 和 src/core/questions.py。
