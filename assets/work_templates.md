# 作品灵感笔记 · 结构化输出模板与示例

> 按需使用：仅在用户要「完整报告 / 知识卡 / 迁移单」时套用；默认交付的 D00–D15 灵感笔记不使用本文件（见 `references/work_note_template.md`）。JSON 知识包字段与校验见 `references/work_schemas.md` 与 `scripts/validate_pack.py`。

## 一、拆解报告模板（Markdown）

> 模式：standard ｜ 作品类型：小说/影视/动画 ｜ 版本： ｜ 覆盖范围： ｜ 剧透：none/partial/full ｜ 日期：YYYY-MM-DD
>
> 使用说明：删除不用的模块；标准档保留 D00–D13 + D15（D14 有数据再加）；快拆 / 专项按模式裁剪。每个模块保持七件套（summary / data / strengths / risks / transferable_lessons / evidence_refs / confidence）；没有证据的判断标「推断」；`data` 各维度字段见 `references/work_framework.md`。

### 0. 一页纸（≤500 字）

- **一句话故事**：
- **核心承诺**（按优先级）：
- **三处最强**（各附证据）：
  1.
  2.
  3.
- **三个可复用机制**：
  1.
  2.
  3.
- **两个风险/毒点**：
  1.
  2.
- **一个迁移动作**：

### 1. 评分

| 维度 | 分数 | 理由 |
|---|---|---|
| evidence_coverage | /5 | |
| opening_pull | /5 | |
| payoff_density | /5 | |
| expectation_tension | /5 | |
| serial_sustainability | /5 | |
| character_memorability | /5 | |
| style_distinctiveness | /5 | |
| transfer_value | /5 | |
| **overall** | /5 | 8 项平均；只代表拆解价值 |

评分目的、1–5 分锚点与证据分级见 `references/work_guides.md`「三、评分、证据规则与质量门」§1–3。

### 2. 模块拆解（D00–D15）

每个模块按同一七件套写（裁剪掉的模块在报告开头说明范围）：

```markdown
### Dxx 维度名
- summary：
- data：
- strengths：
- risks：
- transferable_lessons：
- evidence_refs：
- confidence：high/medium/low
```

| 编号 | 维度 | `data` 核心字段（完整字段见 `references/work_framework.md`） |
|---|---|---|
| D00 | 元信息与平台坐标 | work_id / title / creator / source_type / year / status / genre / tags / scale / data_snapshot / coverage / materials |
| D01 | 核心卖点与读者承诺 | logline / formula / reader_promises / differentiators / comparables / promise_delivery / promise_drift |
| D02 | 世界观与背景设定 | stage / rules / power_system / factions_overview / economy / history / current_crisis / story_engines / expansiveness |
| D03 | 核心主题与哲学表达 | central_question / thesis / antithesis / philosophical_sources / human_nature_assumption / value_ladder / carriers / dilemmas / tone / resonance_hypothesis / preaching_risk |
| D04 | 人物设定与成长弧线 | characters（含 initial_state / desire / arc.beats / ability_growth / functions / reader_appeal / relationships） |
| D05 | 关系网、阵营与反派体系 | relation_edges / factions / antagonist_ladder / witnesses / relationship_turns / organization_mode |
| D06 | 主线与支线结构 | main_question / main_goal / beats / volumes / subplots / escalation_ladder / causality_audit |
| D07 | 开篇与黄金三章 | promise_channels / first_300 / chapters / first_payoff / reader_question_stack / info_load / agency_signals / slow_burn_compensation / drop_risks |
| D08 | 升级 / 地图 / 副本的连载引擎 | core_loop / cheat / progression / resource_economy / maps / instances / organization / sustain_controls / exhaustion_signals |
| D09 | 情节节奏与爽点设计 | beat_map / payoffs / cycle_metrics / release_design / inflation_notes / water_signals |
| D10 | 冲突、悬念与信息差 | conflicts / suspense_threads / info_gaps / hooks / foreshadowing / info_release_audit |
| D11 | 情绪调动与读者期待管理 | emotional_curve / identification_devices / pressure_valves / reader_questions / promises / reversal_audit / tone_contract / expectation_risks |
| D12 | 叙事视角与文笔风格 | pov / voice / mode_mix / dialogue / readability_metrics / style_formula / signature_devices / imitation_boundary |
| D13 | 章节级写作技术 | chapter_blueprints / fight_cases / dialogue_cases / exposition_cases / daily_scene_functions / endings / mobile_readability |
| D14 | 数据反馈与读者批评（有数据再做） | data_snapshot / timeline_events / feedback_codes / praise_patterns / critique_patterns / drop_off_hypotheses / confounders / transferable_vs_contextual |
| D15 | 套路库存与原创转化 | pattern_inventory / originality_variants / anti_patterns / combination_ideas / project_mappings / ip_boundary_notes |

### 3. 六张账本

#### 3.1 定位与承诺账本

| promise | channel | priority | made_at | progress | fulfilled_at | status | compensation_if_late |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

#### 3.2 人物弧线表

| character | initial_state | desire | flaw | key_choice | cost | end_state | evidence_refs |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

#### 3.3 卷/单元结构表

| volume | goal | new_elements | mini_boss | midpoint | climax | exit_state | next_hook |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

#### 3.4 爽点账本

| payoff_id | type | setup | obstacle | payoff | witnesses | cost | aftertaste | intensity | gap_since_last_same_type |
|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | |

#### 3.5 期待与伏笔账本

| thread_id | question | type | opened_ref | clues | red_herrings | expected/actual payoff | status | abandon_reason |
|---|---|---|---|---|---|---|---|---|
| | | | | | | | | |

#### 3.6 章节蓝图

| ref | opening_hook | scene_goal | obstacle | turn | payoff_or_progress | closing_hook | hook_type |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

### 4. 知识卡索引

| card_id | title | type | one_liner | source_refs | status |
|---|---|---|---|---|---|
| | | | | | |

### 5. 待验证问题

- [ ]
- [ ]
- [ ]

---

## 二、知识卡模板（Markdown）

> 一张卡只讲一个机制。`fact` 是概括，不是原文摘录；`original_variants` 至少改变三个核心要素。JSON 字段、必填项与数量要求见 `references/work_schemas.md` §6。

### KB-YYYYMMDD-NNN · 【标题：用一句动作/判断命名，不用“分析”“总结”】

- **类型**：world_rule / theme / character / relationship / structure / opening / serial_engine / payoff / conflict / hook / emotion / style / chapter_craft / trope / anti_pattern / experiment
- **一句话**：【读者读完这张卡能带走的那句话】
- **来源证据**：S-001、S-003
- **标签**：# # #
- **适用类型**：玄幻 / 都市 / 仙侠 / 历史 / 悬疑灵异 / …
- **适用阶段**：开篇 / 单元 / 卷中 / 卷高潮 / 上架前后 / 长线
- **可信度**：high / medium / low ｜ **状态**：draft / verified / adopted / retired

#### 事实

【作品中发生了什么，40–100 字，概括，不引用原文】

#### 机制

【为什么有效：读者心理 + 结构因果 + 处境/前提】

#### 节拍公式

1. 【铺垫/触发】 →
2. 【阻力/升级】 →
3. 【兑现/转折】 →
4. 【代价/余波】 →
5. 【新问题/下一步】

#### 成立条件

- 【前文需要什么】
- 【类型/角色/规则需要什么】

#### 读者得到什么

【尊严 / 掌控 / 好奇 / 归属 / 安全感 / 幽默 / 审美 / …】

#### 风险与反例

- 【什么时候失效】
- 【容易写歪成什么】

#### 原创变体（换皮测试）

**变体 1：**【变体名】
- 改动要素（≥3）：【世界 / 身份 / 目标 / 阻力 / 关系 / 代价 / 解决方式 / 基调】
- 新 logline：【一句话】
- 新机制如何运转：【简述，不使用原作人名、专名、标志性场景】

**变体 2（深拆建议 ≥2）：**【变体名】
- 改动要素（≥3）：
- 新 logline：
- 新机制如何运转：

#### 迁移提示

【给自己的项目：用在开篇/人物/卷纲/章节的哪个位置；下一章可以做的具体动作】

#### 关联卡片

- 前置 / 对比 / 组合：`KB-…`

---

## 三、完成品示例（虚构样本）

> 作品《归墟邮差》为**虚构合成样本**，不对应任何真实作品；仅用于展示产出格式。对应的完整 JSON 见 `assets/work_example_pack.json`，可通过 `scripts/validate_pack.py`。

### 00 一页纸

- **一句话故事**：边城邮差沈砚替死者送最后一封信，却收到自己十年后的死亡通知；他每读一封残信就折寿一天，必须在七封死信送完前查清归墟真相。
- **核心承诺**：民俗奇观 + 折寿读信 + 邮差职业伦理 + 单元破局/个人倒计时。读者每章得到“信送达、执念揭开、规则被智取”的回报，同时看着主角的寿命被一点点扣掉。
- **三处最强**：
  1. 开篇用“暴雨义庄送信”的具体职业动作立住人物，章末抛“寄给自己的死信”（S-001、S-002）。
  2. 首次公开打脸后立刻咳血、铜钱开裂，让回报带账单（S-004）。
  3. 卷末把“师父之死”反转为“师父抹名守门”，把外部任务升级为私人伦理选择（S-006、S-007）。
- **三个可复用机制**：
  1. 带账单的公开回报：打脸之后立刻付代价，并让新对手因此出现。
  2. 私人悬念式开篇：职业动作 + 异常物件 + 章末指向主角本人。
  3. 一条禁令的副本：规则简单可验证，对手因性格/利益疏忽，主角用已有信息破局，破局后暴露能力、引出更高层对手。
- **两个风险/毒点**：
  1. “读信揭真相”若反复使用，会变成单一破局套路，读者能预判。
  2. “折寿”代价若长期不累积成可见危机，会失去张力；主角过度自我牺牲也容易变道德绑架式虐主。
- **一个迁移动作**：先给下一场打脸/破局戏补三行：谁在看、他赢完立刻失去什么、谁会因此找上门；三行缺一就重写。

**评分**：证据覆盖 3 ｜ 开篇抓力 4 ｜ 爽点密度与质量 4 ｜ 期待张力 4 ｜ 长线引擎 3 ｜ 人物记忆点 4 ｜ 风格辨识度 3 ｜ 迁移价值 4 ｜ **综合 3.6**（仅代表拆解价值；样本未覆盖中段）。

### 模块节选：D07 开篇与黄金三章

- **summary**：开篇用“暴雨义庄送信”的具体职业场景立住主角，前 300 字有人物、动作与异常氛围；第一章末用“自己十年后的死信”把日常切成私人悬念。第二、三章依次交付金手指代价与第一次公开回报，形成“职业—代价—破局”三拍。读者问题清楚，但第三章的打脸与“七封信”主线关联偏弱。
- **data（节选）**：
  - 前 300 字：沈砚在暴雨中的义庄，想替无名尸把最后一封信送到；阻碍是收信人拒收、义庄催他离开；语气冷峻潮湿；异常是信纸像刚写好的，收信人却已等了很多年。
  - 三章节拍：第 1 章送达信 → 章末收到自己的死信（谜题，4）；第 2 章读残信 → 规则与折寿代价明确（决定，3）；第 3 章当众揭穿米行少主 → 围观者哗然、主角咳血（代价/新信息，4）。
  - 首次回报：公开正名/打脸，位于第 3 章后半；铺垫仅半章，兑现干净，代价立刻落地。
  - 弃读风险：第一章义庄规矩与职业术语略密；建议把规矩拆进收信人拒收与铜钱代价的动作里。
- **strengths**：开篇钩子来自职业内部，不是外来事件硬砸；三章节奏功能清楚。
- **risks**：第三章打脸与主线“七封信”关联偏弱；开篇专名偏多。
- **transferable_lessons**：第一章用“一个具体职业动作 + 一个反常细节 + 章末私人问题”替代世界观介绍；金手指第二次出场必须带代价。
- **evidence_refs**：S-001、S-002、S-003、S-004 ｜ **confidence**：high

### 知识卡节选

#### KB-20261231-000-01 · 带账单的公开回报：打脸之后立刻付代价

- **类型**：payoff ｜ **一句话**：让主角赢，但别让他白赢；公开回报之后立刻兑现一张代价账单，爽点会从廉价变可信。
- **来源证据**：S-003、S-004 ｜ **适用**：玄幻/都市异能/规则怪谈；开篇、单元冲突、卷中 ｜ **可信度**：high ｜ **状态**：draft
- **事实**：沈砚被米行少主当众羞辱后，用读残信揭穿其父真正死因；围观者哗然的同时，他咳血、铜钱开裂。
- **机制**：公开见证满足地位反转的爽感；紧随其后的代价让胜利不悬浮，并制造新的危机与期待。
- **节拍公式**：公开场合被轻视 → 对手施压、主角蓄势 → 用前文规则/能力反击 → 写见证者态度反转 → 立刻兑现代价或新麻烦。
- **成立条件**：反击手段前文已交代规则与限制；至少一组见证者；代价会影响后续行动。
- **风险**：代价太小事如装饰；每次打脸都咳血会重复；见证者集体降智会削弱真实感。
- **原创变体（换皮测试）**：宗门账房——被赶下山的废柴账房重返宗门查账，当众揭穿假账，却暴露自己挪用灵石换功法；改动要素：世界、身份、代价、见证者；把身体代价改为道德与生存两难，见证者换成必须求情的长老团。
- **迁移提示**：给下一场打脸戏列三行：谁在看、他赢完立刻失去什么、谁会因此找上门；三行缺一就重写。
- **关联卡片**：KB-20261231-000-02
