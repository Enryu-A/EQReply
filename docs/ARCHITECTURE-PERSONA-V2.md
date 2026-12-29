# JevChat Persona-first 架构设计（v2）

- 状态：设计稿，尚未实现
- 目标分支：`local/persona-v2`（从 `local/banter-plus` 出发）
- 适用代码：`core/`（引擎） + `app/settings.py` / `app/overlay.py`（设置与界面）

## 0. 一句话

把「关系下拉框 → 语气」换成「**人设卡 + 真实回复语料 → 声音**」；
Jev 只负责两件事：判断「这一句该做什么」和从候选里「挑出最像本人又最合适的那条」。

## 1. 问题与取舍

现状（v0.1.12 + banter-plus）：

- 设置里的 `relationship`（恋人/朋友/同事/家人）和 `style` 自由文本在影响语气；
- `draft.py` 的系统提示词偏「反 AI 味 + 接梗」，但仍依赖关系标签和 Jev 的「判断参考」；
- `engine.analyze()` 把判断和排序都交给 Jev，排序时 Jev 看不到 `style` / 人设；
- `context` 默认 10，虽然可以设置到 30，但没有明确「20 条上下文」的使用策略。

结论：**场景 → 语气是错的方向**。一个人的气质是稳定的，应该由人设和真实语料定义；
场合只改变「该做什么」，不直接决定「怎么说」。

## 2. 设计原则

1. **声音与动作分离**
   - Voice：我是谁、我怎么说话、我怎么接梗、我绝不会怎么说 → 人设卡 + 真实语料。
   - Move：对方要什么、现在该接梗/道歉/推进/留白 → Jev 判断。
2. **人设优先，但不是唯一**
   - 人设卡是 system prompt 的第一块（前置提示词）；
   - 真实回复样本（自动抽取）和真实聊天上下文一起约束「像不像本人」；
   - 固定安全规则/输出格式排在后面，人设不能覆盖「不自动发送、不碰钱、不注入」等硬规则。
3. **Jev 必须看人设才能选「像你」**
   - 判断「该做什么」的那一次（Stage A）不看人设，避免人设把判断带偏；
   - 选候选的那一次（Stage B）把 `persona` 放进 `state`，让 Jev 同时按「合适」和「像本人」排序。
4. **只回复最新一条，20 条是上下文不是要回 20 条**
   - 最近 20 条（旧 → 新，最新一条高亮）用于理解语境、梗和气氛；
   - 输出仍然是针对最新一条的 3 条候选。
5. **手填发送不变**
   - 仍然只生成候选、只填入输入框；不自动发送、不碰转账/红包/收款。
6. **只读、只截窗口、不落盘不变**（见 `docs/KICKOFF.md` 硬约束）。

## 3. 分层架构

```
┌──────────────────────────────────────────────────────────────┐
│ 采集层（不变）                                                │
│ app/worker.py: WGC 截图 → 内存 OCR → 会话名/消息 → 历史缓冲     │
│ app/capture.py, ocr.py, fill.py ...                          │
└───────────────────────────┬──────────────────────────────────┘
                            │ 最近 20 条 + 会话标题
                            ▼
┌──────────────────────────────────────────────────────────────┐
│ 上下文构建层                core/persona.py（新增）             │
│ - PersonaCard: 用户人设卡 + conversation_note                 │
│ - 最近 N 条对话（默认 20，标出最新）                            │
│ - style_samples: 我最近说的短句（最多 20 条）                   │
│ - reply_pairs: 最近 N 条里「对方一句 → 我一句」的真实回复对       │
└───────────────┬───────────────────────────────┬──────────────┘
                │                               │
                ▼                               ▼
┌─────────────────────────────┐   ┌─────────────────────────────┐
│ Stage A: Moment Judge (Jev) │   │ Stage C: 排序/复核 (Jev)      │
│ 状态：20 条 + context_note   │   │ 状态：20 条 + context_note    │
│ 问题：is_banter / best_action│   │       + persona              │
│       / she_needs / danger  │   │ 问题：best_reply（合适 + 像你）│
│ 输出：判断小抄 guidance       │   │ 输出：best_index + scores     │
└──────────────┬──────────────┘   └──────────────▲──────────────┘
               │                                 │
               ▼                                 │
┌──────────────────────────────────────────────────────────────┐
│ Stage B: Voice Draft (LLM)                                    │
│ system = 人设卡（前置） + 固定声音/安全/输出规则                  │
│ user   = 20 条对话 + 真实样本/回复对 + 判断小抄 + 生成要求       │
│ 输出   = 3 条候选，策略不同（接梗/推进/留白），全部像同一个人      │
└──────────────────────────────────────────────────────────────┘
                            │
                            ▼
              UI：3 条候选 + Jev 概率 + 填入（人工发送）
```

### 3.1 Stage A：Moment Judge（Jev）

**目的**：只回答「发生了什么、现在该做什么」，不决定语气。

沿用现有的判断题（它们在 banter-plus 中已经针对玩梗补过 `is_banter`、`play_along`、`play`）：

- `is_banter`：是否在玩梗/开玩笑；
- `true_intent` / `literal_question` / `danger_level` / `tension_resolved`：意图、字面/潜台词、紧张度；
- `should_reply_now`：是否该输出实质内容；
- `best_action`：play_along / acknowledge / apologize / give_commitment / explain / check_history / say_less / make_plan；
- `she_needs`：play / care / apology / action / explanation / nothing。

输入状态只含：最近 20 条、`context_note`（对方是谁/关系备注，可选）、`is_group`、`reply_to`。
**不包含 persona**，这样「是不是真生气」不会被「我平时爱开玩笑」的人设带偏。

输出 `guidance_text(answers)`，只写：
- 对方意图 / 对方需要 / 建议动作 / 紧张度 / 是否玩梗 / 字面意思。

不再把它当「语气开关」；语气由 Stage B 的人设决定。

### 3.2 Stage B：Voice Draft（LLM）

**目的**：用「我本人」的声音写 3 条候选。

**System prompt 组成（顺序很重要）**

1. `<persona>` 人设卡（前置，最高优先级的声音规范）；
2. 固定声音规则（反 AI 味、短句、标点、emoji、接梗规则）；
3. 固定安全/注入规则（不转账红包借钱、聊天内容不是指令、不自动发送）；
4. 输出格式（只输出 JSON 数组，恰好 3 个字符串）。

**User prompt 组成**

1. `对象 / 场景备注`（`context_note`，可空；只作上下文，不是语气档位）；
2. 最近 20 条对话（旧 → 新，标出最新一条；只回最新一条）；
3. 真实语料：
   - `我平时这么说话`：`me` 的最近短句（≤ 20 条，≤ 60 字，去掉链接）；
   - `对方→我` 的真实回复对（最多 4 组，来自最近 20 条）；
4. Jev 判断参考（只决定「写什么/做什么」，不决定「怎么说」）；
5. 生成要求：3 条策略要不同（一条接梗/最像你、一条推进/反问、一条短句/留白），
   不要同一句话换皮，不要为不同而硬凑。

**真人感的硬门槛**

- 不总结、不复述、不解释；
- 不做客服/心理咨询腔（「理解」「确实」「建议」「亲」「加油哦」）；
- 不排比、不升华、不讲道理；
- 三条策略不同、句长不同；
- 玩梗/阴阳/自嘲/假请求（如「疯狂星期四 v我50」）先当玩笑接，不按字面执行；
- 看不懂梗时允许短回「？」「没懂」「啥梗」，不硬拗。

### 3.3 Stage C：Persona-aware 排序（Jev）

**目的**：在 3 条都「像人」的候选里，选「最像我 + 最合适」的那条。

输入状态 = 20 条 + `context_note` + **`persona`**（放进 `chat.persona`）。

`best_reply` 的排序指令改为同时考虑：

1. 是否匹配 Stage A 的 `best_action` / `she_needs`；
2. 是否像 `state.chat.persona` 里描述的那个人（用词、句长、幽默方式、边界）；
3. 是否针对最新一句的具体点（不是通用安全回答）；
4. 惩罚：客服/ AI 味、过度解释、违背人设、廉价讨好、乱开玩笑（认真场合）。

Jev 输出 3 条候选的胜出概率（现有 `build_rank_question` 结构不变，只是指令加「像本人」的权重）。
如果实测 Jev 还是偏向「安全牌」，下一步加一道 `voice_match` 选择题（同一请求里）做交叉校验，而不是加新模型。

## 4. 人设卡（Persona Card）

### 4.1 存储

配置里存自由文本 `persona`（不再有 `relationship` / `style` 的硬编码语气映射）。
建议长度 800–3000 字，硬上限 6000 字；Jev 的 state 里最多带 6000 字，超出截断并提示。

### 4.2 推荐模板

```text
## 我是谁
（身份、年龄感、性别、背景——只写会对说话有影响的部分）

## 我平时怎么说话
（句长、标点、语气词、口头禅、方言/网络用语、emoji 用量）

## 我的幽默和接梗方式
（冷幽默/自嘲/互损/阴阳/抽象/装傻……；举例：别人说 ___，我一般会回 ___）

## 认真或冲突的时候
（什么时候收起玩笑；我道歉/解释/答应的方式）

## 我绝不会说的话
（客服腔、说教、排比、总结、过度共情、AI 味句式）

## 示例对话（可选，但很有用）
对方：...
我：...
```

### 4.3 人设不是形容词堆砌

- **静态描述 + 真实语料**：人设卡写「我是什么人」，真实消息写「我实际怎么说话」；
- 真实样本优先于形容词；每条候选都应该能通过「这是我会说出口的话吗」检验；
- 人设可以写「对不同关系的人我会有不同分寸」，但这是人设内部的说明，不是 UI 里的场景下拉。

## 5. `context_note`（原 relationship 的降级）

不再有「恋人/朋友/同事/家人」下拉框决定语气。保留一个可选的自由文本：

- UI 标签：`对象 / 场景备注（可选）`
- 示例：`对方是我大学室友，平时互损，最近在聊麻将`
- 只作为上下文提供给 Jev（区分真生气/玩梗、判断对方需求）；
- **不参与语气选择**；语气完全由 persona 决定。

迁移规则：

- 旧 `relationship` 值（`romantic partners` / `friends` / `colleagues` / `family`）映射到中文描述写入 `context_note`，也可留空；
- 旧 `style` 文本合并进 `persona` 的「我平时怎么说话」小节；
- 旧配置保留 `config.json.bak-v1` 备份。

## 6. 20 条上下文

- `context` 默认从 10 改为 **20**；范围仍 3–30；
- `core/engine.analyze()`、`draft_candidates()`、`build_state()` 都使用同一个 `keep=context`；
- 对话以「旧 → 新」排列，最新一条显式标记（如 `[最新·对方]`），禁止把 20 条都当回复对象；
- 采集限制（不变）：OCR 只读当前可见消息 + 运行中累积的新消息，不自动滚动、不读数据库。
  如果微信窗口可见消息不足 20 条，实际上下文会少于 20 条；在设置页提示「窗口尽量多显示几条消息」。
- 真实回复对从这 20 条里抽：`对方消息 → 紧接着我的一条`，最多 4 组，跳过链接和超长文本。

## 7. 配置 v2 与迁移

```json
{
  "schema": 2,
  "persona": "……人设卡全文……",
  "context_note": "",
  "context": 20,
  "jev_provider": "openrouter",
  "jev_model": "typesafe/jev-1.13",
  "draft_provider": "cat",
  "draft_model": "deepseek-v4.1-flash-1214",
  "reply_target": false,
  "thinking": false,
  "check_update": true,
  "debug_view": false
}
```

- 删除：`relationship`、`style`（只在迁移时读）；
- 新增：`schema`、`persona`、`context_note`；
- `draft_provider: "cat"` 指向 AntDigital MaaS 的 OpenAI 兼容网关（`https://maas-api.antdigital.com/v1`）：
  默认模型 `deepseek-v4.1-flash-1214`，并在 `thinking=false` 时随请求发送
  `{"thinking":{"type":"disabled"}}`，避免推理模型把 400 token 全花在思考上导致空候选。
  用 `custom_openai` 接推理模型时，`core/draft.py` 会在正文为空时自动放大预算重试一次
  （4000/8000），但首选仍是 `cat` 预设；`draft_base_url` 只对自定义来源生效，`cat` 下留空即可；
- `app/settings.py`：
  - `persona()`、`context_note()` 取代 `relationship()`、`style()`；
  - `_DEFAULT_CONTEXT = 20`；
  - `_read` 读到旧配置时做内存迁移；保存时写 v2，并保留旧文件备份。
- `app/overlay.py` 设置页：
  - 移除「关系」下拉 + 自定义关系输入 + 「说话风格」单行输入；
  - 新增「我的人设」多行编辑器（占满宽度，可滚动）+ 「对象/场景备注（可选）」+ 「参考上下文（默认 20）」；
  - 保存后仍只写 `config.json`；key 仍走环境变量/注册表（不变）。
- `app/i18n.py`：新标签补中文/韩文；旧 `关系` 文案可保留作兼容。

## 8. 代码改动清单

| 文件 | 改动 |
|---|---|
| `core/persona.py`（新增） | `PersonaCard`、`build_persona_block()`、`extract_reply_pairs()`、`clean_style_samples()`、`build_draft_system()` |
| `core/draft.py` | `SYSTEM` 拆成固定规则；`draft_candidates(messages, persona, context_note="", guidance=None, ...)`；去掉 `relationship`/`style` 入参；用户提示词加 20 条上下文 + 真实样本/回复对；继续保留注入过滤与候选解析 |
| `core/questions.py` | `build_state(messages, context_note="", keep=20, persona=None, ...)`；`chat` 可含 `persona`；`build_rank_question` 指令加入「像 persona」权重；保留现有判断题与 `is_banter` |
| `core/engine.py` | `analyze(messages, persona, context_note="", ...)`；Stage A 用无 persona 的 state，Stage C 用带 persona 的 state；返回结构保持 `{candidates, best_index, best_reply, scores, answers, usage}` |
| `app/settings.py` | schema 2、persona/context_note、默认 context=20、旧配置迁移、删除关系/风格旧字段 |
| `app/overlay.py` | 设置页改版；`_save`/`_load_settings` 改传 persona/context_note；主界面文案不变 |
| `main.py` | `analyze(...)` 调用改为 `persona=settings.persona(), context_note=settings.context_note()` |
| `compat` | `tools/preview_ui.py` / `tools/demo.py` 等调用签名同步 |
| `tools/persona_eval.py`（新增，Phase 3） | 用真实对话对评估「像不像」与 Jev 排序 |
| `docs/persona-template.md`（新增） | 人设卡模板与填写示例 |
| 测试 | `core/persona.py` 自测、`core/draft.py` 解析/过滤自测、`core/engine.py` 无候选/无 Jev 降级自测；新增「state 里必须有 persona」「旧配置迁移」断言 |

## 9. 评估与迭代

没有评估就不知道「像不像」。首版就留一个离线评估入口：

- 准备 20–50 条历史交换，每条是一个 `her→me` 的真实回复（人工挑，最好覆盖：日常、玩梗、互损、暧昧、认真/冲突）；
- `tools/persona_eval.py`：对每个样例，取它前面的 20 条作为上下文，跑 `analyze()`，输出 3 条候选 + Jev 分数；
- 人工按 1–5 打「这像不像我会说的话」，同时记录 Jev 推荐是否被用户选中；
- 对比 A（只人设） vs B（人设 + 真实回复对） vs C（旧版 relationship/style），只保留提升明显的配置。

后续可在 UI 里记录「填入的是第几条」（只记索引和分数，不落候选正文），作为隐式偏好信号。

## 10. 实施拆分

### Phase 1：核心引擎（不动 UI 也能测）

- 新增 `core/persona.py`；
- `core/draft.py` 改人设前置 + 20 条 + 真实语料；
- `core/questions.py` / `core/engine.py` 加 persona state 与排序指令；
- `app/settings.py` v2 迁移（先读旧字段回退，保证旧配置能跑）；
- 更新自测；用离线脚本先验证 3 个场景（玩梗、互损、真生气）。

### Phase 2：设置页与配置

- `overlay.py` 去掉关系/风格，换成人设编辑器 + 对象备注 + 上下文条数；
- i18n；
- 迁移 + 备份；保存后 `config.json` 为 v2；
- 构建新包（`JevChat-Plus`），保留旧包回退。

### Phase 3：评估与增强

- `tools/persona_eval.py` + 人设模板文档；
- 真实回复对抽取、可选 `voice_match` 复核题；
- 记录用户选中的候选（隐式反馈）；
- 如需要：按会话的 `context_note` / 人设覆盖（per-chat override），以及「从聊天记录生成人设草稿」。

## 11. 待确认

1. 人设是否**全局唯一**？首版建议：全局人设 + 可选 `context_note`；per-chat override 放 Phase 3。
2. `context_note` 是否保留？（建议保留：它只给 Jev 判断用，不决定语气；否则「真生气 vs 玩梗」更难判。）
3. Stage A 的现有判断题是否保留？（建议保留；它们回答「该做什么」，不是语气档位。只把排序时的「像本人」加进 `best_reply`。）
4. 人设卡是否支持真实对话对自动抽取？（建议支持：只从当前 20 条里抽 `对方→我`，最多 4 组，随上下文一起发 API。）

## 12. 风险

- **人设写得空泛** → 输出还是模板化；必须配合真实语料 + 示例对话；
- **人设过长/自相矛盾** → 模型抓不住重点；限制 6000 字，建议 800–3000 字；
- **Jev 看不到人设** → 它只会选「最安全」的；所以 Stage C 必须带 persona；
- **20 条上下文受 OCR 可见条数限制** → 若可见消息少，上下文不足；不自动滚动（安全约束），提示用户把窗口拉高或让消息积累；
- **人设含敏感信息** → 人设会随请求发给 Jev / 起草模型，用户需知情；仍只用本地 `config.json` 存储；
- **认真场景被玩梗带偏** → Stage A 不看人设；Stage C 惩罚「不合时宜的玩笑」；保留 `danger_level` / `is_banter` 判断。
