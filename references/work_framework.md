# 作品参考：十六维拆解框架与字段字典

> 何时加载：开始任何拆解任务时。与 `SKILL.md` 的五步工作流配合使用；先锁定 D00 范围，再逐维执行。默认灵感笔记的每节写法以 `work_note_template.md` 为准，本文件的字段与 `snake_case` 命名只在结构化交付（报告、知识卡、JSON）里使用。
> 读取方式：每个维度按“定义—应提取的信息—可记录字段—对内容创作与知识库的价值”执行；字段采用 `snake_case`，可直接映射为 JSON 知识包；`[]` 表示数组，`?` 表示可选。完整 JSON 结构见 `work_schemas.md`。

## D00 元信息与平台坐标

**定义**：记录作品身份、媒介、体量、类型坐标、可核验表现与拆解范围，为后续判断划定边界和置信度。

**应提取的信息**：

- 基本身份：标题、作者/主创、年份、媒介（小说/电影/剧集/动画/漫画）、连载或完结状态、版本说明。
- 体量与形态：总字数、章数、卷数/季数/集数、单章字数或单集时长、更新节奏（如可得）。
- 类型坐标：内容大类、子类型、标签；一句话故事（logline）。
- 市场表现：追读、首订、均订、高订、月票、评分、榜单、改编情况等；注明时间点和来源，查不到就写"未知"。
- 拆解边界：实际覆盖了哪些章节/集数，省略了哪些部分，是否包含结局剧透，材料来自原文、字幕、笔记还是二手转述。
- 版本差异：小说与影视/漫画改编有哪些关键差异，本次以哪版为准。

**可记录字段**：

```text
D00_meta.data
  work_id: string
  title: string
  original_title?: string
  creator: string
  year?: number
  source_type: "novel" | "film" | "tv" | "anime" | "comic" | "other"
  version_note?: string
  status?: string
  genre_primary: string            # 内容大类
  genre_secondary?: string
  platform_tags: string[]
  scale: { words?: number, chapters?: number, volumes?: number, seasons?: number, episodes?: number, runtime_min?: number }
  logline: string
  audience?: string
  release_cadence?: string
  data_snapshot: { metric: string, value: string, as_of?: string, source?: string, verified: boolean }[]
  coverage: { covered: string[], omitted: string[], completion: "full" | "partial" | "sample", spoiler_level: "none" | "partial" | "full" }
  materials: string[]
```

**对内容创作与知识库的价值**：

- 先确认"拿什么标准看"：两小时电影的节奏不能直接套进百万字连载，某一频道或类型的爽感结构也不能直接当通用模板。
- 标明是"全文/全季"还是"抽样"，避免把局部当整体；**拿到原始素材必须通读（见 `work_guides.md`「二、媒介差异、抽样与影视转译」§2.0）**，只有没拿到原始素材时才按抽样规则取料，并在结论里写明抽样范围。
- 市场数据只作为"这部作品在真实市场中跑通过"的参考，不直接推导因果；同时提醒自己剔除作者名气、平台推荐、题材红利等不可复制因素。

---

## D01 核心卖点与读者承诺

**定义**：把作品压缩成"谁，在什么独特处境下，靠什么，去追求什么，读者因此能持续获得什么体验"的一句话承诺；它是开篇、简介、结构和爽点的共同目的地。

**应提取的信息**：

- logline：主角 + 独特处境 + 核心优势/金手指 + 目标 + 阻力 + 代价/倒计时。
- 卖点公式：题材外壳 × 独特设定/金手指 × 主角身份/职业 × 情绪价值 × 差异化。
- 读者承诺：读者追这本书主要想获得什么体验？按优先级排序，例如升级突破、逆袭打脸、探索解密、智斗博弈、经营建设、收集养成、护短报恩、情感确认、幽默松弛、安全感/掌控感。
- 承诺的传递渠道：书名、简介、封面、开篇前三章分别承诺了什么，是否一致。
- 差异点：与同类作品相比，哪个点让读者"非看这本不可"；是设定新、组合新、人物新、情绪新，还是执行更强。
- 承诺漂移：中途是否换过卖点、加过卖点；原有承诺是否仍然兑现，读者是否因此流失。

**可记录字段**：

```text
D01_positioning.data
  logline: string
  elevator_pitch: string
  formula: string                  # 题材外壳 + 设定/金手指 + 主角目标 + 情绪价值
  reader_promises: { promise: string, priority: 1..5, evidence_refs: string[] }[]
  differentiators: { point: string, moat: "强" | "中" | "弱", evidence_refs: string[] }[]
  comparables: { title: string, similarity: string, difference: string }[]
  promise_delivery: { channel: "书名" | "简介" | "开篇" | "前期章节", how: string, consistent: boolean, evidence_refs: string[] }[]
  promise_drift?: { occurred: boolean, from: string, to: string, effect: string, evidence_refs: string[] }
```

**对内容创作与知识库的价值**：

- 内容平台是"先点开、再追读、再订阅"的市场，读者首先买的是一个清晰承诺，而不是作者的文笔自嗨。很多新书失败，不是句子不好，而是承诺模糊、开篇没兑现、或者兑现的东西不是读者想要的。
- 这个维度直接产出可用于简介、开篇和三卷大纲的"定位句"。后续所有取舍都可以问：这一章是否让核心承诺更清楚、更有进展、更值得期待？
- 对个人创作而言，它也是选题阶段的"一句话测试"：如果不能用一句话说清"谁靠什么去干什么，读者能得到什么"，说明卖点还没长出来。

---

## D02 世界观与背景设定

**定义**：作品得以运转的规则系统、时空舞台、资源与权力结构、历史债务与当前危机。好设定不是百科词条，而是一台能持续生产冲突、选择和回报的机器。

**应提取的信息**：

- 舞台与质感：时代、地域、文明层级、日常质感与奇观、审美母题（如废土、仙门、赛博、民国、克苏鲁）、知识边界。
- 规则系统：力量/超自然/科技/社会规则分别是什么；来源、等级、晋升条件、代价、限制、冷却、禁忌；谁知道规则，谁垄断规则。
- 权力与社会：阶层、经济、门派/家族/公司/国家/教会等组织；资源如何分配，普通人如何生存，向上流动的通道是什么。
- 历史与当下：过去的大事件如何制造现在的债务、仇恨、禁忌或机会；当前最大的危机/变局是什么；有哪些隐藏真相。
- 故事发动机：每条设定能自动生产什么冲突、什么职业/身份、什么稀缺资源、什么地图边界、什么道德两难。
- 延展性：还有哪些未开放区域、未揭示层级、未登场势力，足以支撑百万字长篇；哪些设定已经快被榨干。
- 规则的成本与一致性：力量是否有代价，外挂是否有限制，社会是否按规则作出反应，还是只在对主角有利时生效。

**可记录字段**：

```text
D02_world.data
  stage: { era: string, geography: string[], civilization: string, aesthetic_motifs: string[], daily_texture: string, spectacle: string[] }
  rules: { rule_id: string, type: "power" | "social" | "economic" | "taboo" | "tech", statement: string, cost: string, limit: string, who_controls: string, conflict_it_generates: string, first_reveal_ref: string }[]
  power_system?: { name: string, tiers: string[], advancement: string, bottleneck: string, resource_currency: string[], side_effects: string[], hidden_tiers: string[] }
  factions_overview: { name: string, type: string, goal: string, resource: string, relation: string }[]
  economy: { scarce_resources: string[], exchange_mechanism: string, who_profits: string[], black_market?: string }
  history: { period: string, event: string, consequence_now: string, evidence_ref: string }[]
  current_crisis: string
  hidden_truth?: string
  story_engines: { engine: string, generated_conflict: string, generated_payoff: string, evidence_refs: string[] }[]
  expansiveness: { unopened_maps: string[], unrevealed_layers: string[], exhaustion_risk: "低" | "中" | "高" }
```

**对内容创作与知识库的价值**：

- 长篇连载的核心资产之一是"可升级、可换地图、可加势力、可出资源"的世界。好的世界观本身就能制造爽点：新地图、新规则、新资源、新职业、新势力、新对手。
- 它能帮你判断一部作品的"长线续航"来自哪里：是力量体系，是势力经营，是地图探索，还是职业/行业升级。反过来，静态背景板式的世界观只能靠强情节硬推，写长容易枯竭。
- 对玄幻、仙侠、奇幻、科幻、游戏、诸天等类型，这是主发动机；对都市、历史、悬疑等类型，同样可以转换为行业规则、时代制度、案件结构、社会阶层等"现实规则系统"。

---

## D03 核心主题与哲学表达

**定义**：作品对"人为什么活、力量怎么用、什么值得守护、自由与秩序的边界在哪里、成长要付什么代价"等问题的回答。主题不是说教，而是通过选择、代价和结局被证明的价值判断。

**应提取的信息**：

- 中心问题：整部作品反复逼问的那个问题是什么？
- 作者的答案（正题）与最强反驳（反题）：作品支持什么、理解什么、最终反驳什么。
- 子题：尊严、阶层、自由、责任、家族、师徒、知识、长生、命运、暴力、秩序、孤独、归属等。
- 思想资源与人性假设：作品靠近或挑战哪些观念传统（如强者伦理、契约精神、责任伦理、道家避世、存在主义选择、功利主义、社会达尔文主义等）；它对人性、权力、正义的基本假设是什么。
- 价值排序：作品奖励什么行为，惩罚什么行为，赞美什么牺牲，不容忍什么底线；这些判断是否一贯。
- 主题载体：主角的关键选择、反派的镜像、配角的结局、世界规则的代价、反复出现的意象/仪式/口头禅。
- 两难设计：哪些具体情境把"信念"变成了"必须付代价的选择"；角色是否真的有可能选错。
- 情绪基调：热血、冷峻、悲壮、荒诞、残酷、温情、幽默、希望感各占多少；黑暗与光明的配比。
- 说教风险：人物是否频繁发表议论，故事是否用剧情证明了主题，还是只靠台词宣布。

**可记录字段**：

```text
D03_theme.data
  central_question: string
  thesis: string
  antithesis: string
  subthemes: string[]
  philosophical_sources: string[]   # 思想资源/价值体系，可写“强者伦理”“契约精神”“道家避世”等
  human_nature_assumption: string   # 对人性、权力、正义的基本假设
  value_ladder: { rank: number, value: string, rewarded_when: string, punished_when: string, evidence_refs: string[] }[]
  carriers: { carrier_type: "protagonist_choice" | "villain_mirror" | "supporting_fate" | "world_rule" | "motif" | "ritual", carrier: string, how_it_tests_theme: string, evidence_refs: string[] }[]
  dilemmas: { situation: string, choice_a: string, choice_b: string, cost: string, what_it_proves: string, evidence_refs: string[] }[]
  tone: { dominant: string, humor: 1..5, darkness: 1..5, romance_weight: 1..5, violence: 1..5, hope_level: 1..5 }
  resonance_hypothesis: string     # 为什么可能引起目标读者共鸣
  preaching_risk: { level: 1..5, note: string }
```

**对内容创作与知识库的价值**：

- 主题决定"什么回报让读者觉得值"。如果作品的价值排序是"尊严、担当、掌控命运"，那么主角靠实力赢得尊重、保护身边人、打破不公，会形成情绪闭环；如果价值排序混乱，爽点再密也会显得空。
- 它为长篇提供"不散"的锚：卷与卷可以换地图、换对手，但核心价值冲突可以升级。最终决战不只是战力比拼，而是主题在最大代价下的检验。
- 目标读者对"阶层跃迁、尊严、强者伦理、秩序与自由、家族/兄弟责任"等议题高度敏感，但敏感不等于喊口号。拆解时要看作品如何把这些价值做成选择与代价，而不是看它说了多少金句。

---

## D04 人物设定与成长弧线

**定义**：主要人物在故事起点所缺、所欲、所能、所惧，以及他们在一系列压力下如何做出选择并改变（或拒绝改变）。弧线是"压力下的选择链"，不是性格标签。

**应提取的信息**：

- 身份与处境：年龄、职业、阶层、初始力量/资源、社会关系；他在故事开始前已经失去了什么、背负了什么。
- 外部目标与内在需要：他嘴上要什么，真正缺什么；错误信念/创伤是什么；失败要付什么代价。
- 能力与资源：才能、金手指、信息优势、人脉、资产；获得方式与使用限制。
- 性格与识别点：外貌/服饰/道具标志、说话方式、口头禅、习惯动作、幽默点、反差；道德底线在哪里。
- 选择链：起点状态 → 激励事件 → 第一次不可逆选择 → 中点转变 → 最低谷 → 最终选择 → 终局状态。每一步都要写清"他放弃了什么/付出了什么"。
- 弧线类型：正向成长、负向堕落、救赎、幻灭、平弧（人物不变，改变周围世界）、悲剧。配角是否有自己的目标变化和关系变化。
- 能力成长：等级、技能、资源、身份、影响力的可见变化；哪些是"读者能立刻感知的变强证据"。
- 叙事功能：推动者、阻碍者、镜像、见证者、奖励、信息源、喜剧调节；是否只是工具人。
- 读者吸引力：代入点（普通人的困境）、慕强点（能力/决断/格局）、品德锚点（护短/守信/不欺弱）、反差点、幽默点。

**可记录字段**：

```text
D04_characters.data
  characters: {
    char_id: string,
    name: string,
    role: "protagonist" | "deuteragonist" | "antagonist" | "mentor" | "love_interest" | "rival" | "ally" | "foil" | "minor",
    one_line: string,
    appearance_markers: string[],
    voice_markers: string[],
    initial_state: { status: string, power: string, resources: string[], wound: string, flaw: string, misbelief: string, secret?: string, moral_line: string },
    desire: { external_goal: string, internal_need: string, stakes: string, deadline?: string },
    arc: { type: "positive" | "negative" | "redemption" | "disillusion" | "flat" | "tragic" | "other", beats: { stage: string, event_ref: string, choice: string, cost: string, state_change: string }[], end_state: string },
    ability_growth?: { from: string, to: string, mechanism: string, cost: string, visible_markers: string[] },
    functions: ("driver" | "obstacle" | "mirror" | "witness" | "reward" | "information" | "comic_relief")[],
    reader_appeal: ("identification" | "competence" | "protectiveness" | "contrast" | "humor" | "agency")[],
    relationships: { target: string, type: string, dynamic: string, turn_ref?: string }[],
    evidence_refs: string[]
  }[]
```

**对内容创作与知识库的价值**：

- 目标读者需要一个"能代入、能佩服、值得跟"的主角：起点可以普通甚至狼狈，但不能长期窝囊；可以利己，但要有底线；可以慢热，但要在关键处做决定。这个维度把"讨喜"拆成可操作的代入点、能力点、品德锚点和反差点。
- 成长弧线解决长篇主角"几十年不变"的问题。每一次卷末高潮最好都让主角在力量、认知、关系或代价上留下不可逆的变化；否则升级只是数字变化，读者不会产生"陪着一个人走了一程"的黏性。
- 人物功能表能直接解释爽点为何成立：谁负责打压，谁负责见证，谁负责传播，谁负责在关键时刻站队。没有见证者和关系变化，打脸只是自嗨；没有代价和缺陷，成长只是开挂。

---

## D05 关系网、阵营与反派体系

**定义**：人物之间、人物与组织之间的欲望、依赖、亏欠、竞争与背叛关系；反派不是单一终点，而是按威胁层级与价值冲突排列的"梯子"。

**应提取的信息**：

- 关系边：两人/两方是什么关系；公开关系与私下真相是否不同；谁掌握资源、谁欠谁、谁有把柄；关系在哪一刻发生变化，结局如何。
- 阵营结构：门派、家族、公司、国家、教会、公会等组织的目标、资源、地盘、内部矛盾、外部敌友和代表人物。
- 反派梯：单元小反派 → 卷 Boss → 阶段 Boss → 终局对手；每一级的威胁范围、目标、手段、与主角的价值冲突、击败后的回报（尊严、资源、地位、真相、地图通行权）。
- 反派质量：是否有自己的合理目标、规则和魅力；是否只是为主角送经验的工具；被击败时是否产生"认知更新"而不只是"数值清零"。
- 见证者/捧哏/传声筒：谁负责围观主角的战绩，谁负责传播和评价，谁负责用惊讶/敬佩/恐惧放大回报，谁负责解释信息。
- 关系转折：盟友如何变敌人，敌人如何变盟友，背叛与忠诚的代价是什么。
- 组织模式：主角是独行侠、小队核心、家族成员、宗门弟子、公司老板还是国家统治者；组织经营带来哪些回报与风险。

**可记录字段**：

```text
D05_relations.data
  relation_edges: { edge_id: string, from: string, to: string, type: string, public: string, private_truth?: string, asymmetry: string, leverage?: string, turn_refs: string[], end_state: string, evidence_refs: string[] }[]
  factions: { faction_id: string, name: string, level: string, ideology: string, resources: string[], territory?: string, internal_conflict: string, allies: string[], enemies: string[], narrative_function: string }[]
  antagonist_ladder: { tier: "unit" | "volume" | "stage" | "final", name: string, faction?: string, scope: string, threat_level: 1..5, goal: string, method: string, value_clash: string, protagonist_response: string, defeat_payoff: string, end_ref: string }[]
  witnesses: { char_id: string, function: "围观" | "传声" | "捧哏" | "评价" | "保护" | "背叛", key_scenes: string[] }[]
  relationship_turns: { edge_id: string, from_state: string, trigger: string, to_state: string, cost: string, evidence_refs: string[] }[]
  organization_mode: { mode: "独行" | "小队" | "家族" | "宗门" | "公司" | "国家" | "other", stages: string[], payoffs: string[] }
```

**对内容创作与知识库的价值**：

- 很多核心爽点本质上是关系性的："莫欺少年穷"需要见证者，"护短"需要被保护的人，"兄弟情"需要共同经历，"收服"需要对手先不服，"身份揭露"需要曾经看轻他的人在场。画清关系网，才知道爽点该在谁面前兑现。
- 反派梯就是天然的卷纲：每个卷 Boss 锚定一个卷高潮，每个阶段 Boss 推动一次世界认知升级。反派的目标越合理，主角的胜利越有分量。
- 它还能提前发现结构病：全世界都绕着主角转、反派排着队降智、配角只负责喊"厉害"、组织没有内部矛盾。关系网里没有独立欲望的节点，故事就会假。

---

## D06 主线与支线结构

**定义**：主线是主角追求核心目标、对抗核心阻力、直到最终抉择的因果链；支线是为主线提供阻力、资源、镜像、情感代价或呼吸感的次级问题链。

**应提取的信息**：

- 主问题、主目标、核心阻力、最终考验；结局如何回答主问题，主角为此付出了什么。
- 阶段划分：幕/卷/季。每一卷的目标是什么，进入状态如何，新增了什么地图/规则/人物/力量，卷内 Boss 是谁，中点发生了什么，高潮如何解决，离开时状态如何变化，下一卷的钩子是什么。
- 关键节拍：激励事件、第一次不可逆选择、中点反转、最低谷、最终高潮、收束。对应连载语境，就是开篇小高潮、上架前后高潮、卷高潮、终局高潮分别放在哪里。
- 支线管理：恋爱、友情、师徒、家族、复仇、探索、收集、经营、解谜等支线，各自的问题是什么，何时开始、何时升级、如何与主线交汇、如何收束，删掉它主线会损失什么。
- 因果链审计：事件之间是"因为/所以"还是"然后/然后"；关键转折是主角选择的结果，还是巧合、天降、敌方降智。
- 升级阶梯：赌注、舞台、对手、认知、力量、关系范围如何逐卷扩大；是否出现"越写越小"的倒退。
- 比例：主线推进、支线、日常/过渡各占多少；是否存在长期脱离主线的"副本游记"。

**可记录字段**：

```text
D06_plot.data
  main_question: string
  main_goal: string
  central_conflict: string
  final_test: string
  beats: { beat_id: string, name: string, stage: string, ref: string, event: string, choice: string, consequence: string, function: string, stakes_change: string }[]
  volumes: { volume_id: string, range_ref: string, goal: string, entry_state: string, new_elements: { map?: string, characters?: string[], power?: string, rules?: string }, mini_boss?: string, midpoint?: string, climax: string, exit_state: string, next_hook: string, mainline_progress: string }[]
  subplots: { subplot_id: string, type: string, question: string, starts_ref: string, escalates: string[], intersects_main_ref: string, resolves_ref: string, contribution: ("obstacle" | "resource" | "mirror" | "emotion" | "theme" | "breath")[], delete_test: string }[]
  escalation_ladder: { stage: string, stakes: string, scope: string, opponent: string, knowledge: string, power: string, relationship: string }[]
  causality_audit: { weak_link: string, why: string, fix_suggestion: string }[]
  proportions: { mainline: string, subplots: string, daily: string, note: string }
```

**对内容创作与知识库的价值**：

- 长篇连载的生死线是"主线不散、卷卷有戏"。卷结构表就是装配线：每卷要有新目标、新元素、新对手、升级、高潮和出口钩子，读者才会觉得"这一卷没白追，下一卷还想看"。
- 支线不是用来拖字数的，它要为主线提供阻力、资源、镜像、情感代价或呼吸感。用"删掉测试"检查：删掉这条支线，主线是否毫无影响？如果是，它很可能只是水。
- 它直接暴露三种常见中期病：换地图后主线断线、支线喧宾夺主、卷高潮靠机械降神。把每卷的"目标—阻力—高潮—出口状态"写成一行，问题会非常直观。

---

## D07 开篇与黄金三章

**定义**：作品最初几分钟/前三章/前三万字（影视为开场至第一幕转折）建立的"承诺—代入—新鲜感—第一次回报或强期待"组合。"黄金三章"是行业经验说法，不是硬性公式。

**应提取的信息**：

- 书名/封面/简介（如可见）承诺了什么；正文在前三章是否回应了这些承诺。
- 前 300 字/第一场：谁、在哪、想要什么、被什么挡住、语气如何、有什么异常/冲突/悬念；是否从"变化"而不是"背景介绍"开始。
- 第一章：主角如何被认识（用行动而不是简历）；激励事件是什么；金手指/核心优势第一次如何被暗示；眼前目标是什么；章末钩子是什么。
- 第 2–3 章：第一个明确目标、第一个障碍、第一次小回报或重要揭示；世界规则是否通过"使用"被说明；读者新增了哪些问题。
- 读者问题栈：主角能不能翻盘？金手指到底是什么/有什么限制？那个人为什么背叛？这个悬念什么时候回答？每章至少要保留或更新一个强问题。
- 信息负荷：专名数量、说明性段落比例、倒叙、POV 切换；有没有"设定倾倒"或"人物简历"。
- 首次回报：在什么位置出现，属于哪种回报（小爽点、小揭秘、小升级、关系确认、幽默/反差/情绪释放），强度是否匹配前文的压抑。
- 主角能动性：第一章里主角是否做了至少一个带有目标、判断或代价的选择；还是全程被动挨打/被旁白解释。
- 慢热补偿：如果开篇不靠快速爽点，它用什么替代？强文风、强悬念、强人物魅力、强情绪共鸣，还是独特世界奇观？补偿是否足够撑过前几章。

**可记录字段**：

```text
D07_opening.data
  promise_channels: { channel: "书名" | "封面" | "简介" | "开场", hook: string, evidence_ref: string }[]
  first_300: { who: string, want: string, obstacle: string, tone: string, anomaly: string, hook: string, evidence_ref: string }
  chapters: { ref: string, new_goal: string, obstacle: string, new_info: string, golden_finger_signal?: string, payoff_or_promise: string, end_hook_type: string, intensity: 1..5 }[]
  first_payoff: { type: string, at_ref: string, setup: string, delivery: string, intensity: 1..5 }
  reader_question_stack: { question: string, raised_ref: string, answered_ref?: string, still_open_at?: string }[]
  info_load: { proper_nouns_count?: number, exposition_ratio: "低" | "中" | "高", flashback: boolean, pov_switches: number, drop_risk: "低" | "中" | "高" }
  agency_signals: { choice: string, ref: string, what_it_shows: string }[]
  slow_burn_compensation?: string[]
  drop_risks: { risk: string, ref: string, why: string, fix: string }[]
```

**对内容创作与知识库的价值**：

- 在内容平台，读者和编辑往往在前几千字到前几章就决定要不要继续给机会。开篇不是"把世界观讲清楚"，而是"让读者迅速知道主角是谁、为什么值得看、这本书能给他什么体验"。
- 这个维度直接产出"开篇诊断表"：承诺是否可见、主角是否能动、第一次回报是否出现、每章末是否有拉力、信息是否超载。它可以用于拆别人，也可以用于逐章体检自己的前三章。
- 同时要警惕把黄金三章做成机械模板：不同题材允许不同节奏，但慢热必须有更强的替代补偿。真正的标准是"读者有什么理由继续读"，不是"第三章必须打脸"。

---

## D08 升级/地图/副本的连载引擎

**定义**：让长篇能够持续生产"新目标—新挑战—新收获—新门槛"的循环装置，由金手指、力量/资源体系、地图扩展、副本/单元、组织经营等部件组成。

**应提取的信息**：

- 核心循环：触发 → 目标 → 行动 → 阻碍 → 收获 → 升级/新资产 → 新门槛；一个循环平均持续几章/几集；有哪些变体（战斗型、探索型、经营型、社交型、解谜型）。
- 金手指：是什么、给什么、怎么给、为什么只有主角有；限制、代价、冷却、暴露风险；何时揭示；如果金手指消失，主角还剩下什么能力。
- 升级阶梯：等级/境界/职级/资产/人脉的可见指标；每一级需要什么资源、卡在哪里、通常持续多久；读者能立刻感知的"变强证据"是什么（打谁能赢、能做什么以前做不到的事、谁开始尊重他）。
- 资源经济：稀缺资源、货币、兑换方式、控制者、通胀/通缩；主角如何把资源转化为战力、地位或关系；资源是否来得太容易。
- 地图结构：起始地图和后续地图各自的规则、资源、势力、Boss、审美、进入条件、退出条件；换地图的时机；新地图是否保留旧地图的债务和关系。
- 副本/单元：目标、规则、入场条件、队伍构成、转折、Boss、奖励、代价、对主线的影响；单元模板能否重复使用而不雷同。
- 组织经营：从独行到小队/家族/宗门/公司/国家的阶段；招人、建设、分配、护短、扩张、内部矛盾带来的回报与风险。
- 通胀控制：新对手如何保持威胁；旧能力如何不变成万能作弊；失败、代价、克制、时间压力如何限制主角。

**可记录字段**：

```text
D08_engine.data
  core_loop: { trigger: string, goal: string, action: string, obstacle: string, reward: string, upgrade: string, new_threshold: string, period_chapters?: string, evidence_refs: string[] }
  loop_variants: { variant: string, change: string, effect: string }[]
  cheat?: { name: string, type: string, grant: string, function: string, cost: string, limit: string, cooldown?: string, exposure_risk: string, reveal_ref?: string, why_only_protagonist: string, collapse_risk: string }
  progression: { tiers: { name: string, requirements: string, resources: string[], bottleneck: string, typical_span?: string, visible_proof: string, first_ref?: string }[], currencies: string[] }
  resource_economy: { scarce: string[], converters: string[], controllers: string[], inflation_risk: "低" | "中" | "高" }
  maps: { map_id: string, entry_ref?: string, exit_ref?: string, rules: string, resources: string[], factions: string[], boss?: string, aesthetic: string, new_power?: string, exit_condition: string }[]
  instances: { instance_id: string, type: string, objective: string, rules: string, crew: string[], twist: string, boss?: string, reward: string, cost: string, aftermath: string, mainline_effect: string, repeat_risk: "低" | "中" | "高" }[]
  organization?: { enabled: boolean, stages: string[], payoffs: string[], risks: string[] }
  sustain_controls: string[]
  exhaustion_signals: { signal: string, ref: string }[]
```

**对内容创作与知识库的价值**：

- 这是长篇连载和"两小时电影"最根本的差别所在：读者要追几百章、几百万字，作品必须有一个能反复运转、又不断升级的循环。拆解这个循环，比摘抄某个"系统面板"设定有用得多。
- 它直接回答新手最常遇到的四个问题：上架后写什么？换地图为什么掉追读？金手指为什么写着写着就失控？副本为什么越写越像？
- 没有显性等级体系的类型同样适用：历史/都市可以用官阶、财富、名声、行业地位、地盘；悬疑可以用案件难度、对手层级、信息权限；体育/电竞可以用联赛层级、排名、转会与商业价值。关键是"可见的成长阶梯 + 可重复的挑战单元 + 代价与限制"。

---

## D09 情节节奏与爽点设计

**定义**：节奏是张力与松弛、推进与停顿、压抑与释放的分布；爽点是"读者被承诺的价值"在阻力之后被兑现的时刻，包括但不限于打脸。可用一个工作公式理解：**爽点 = 期待 × 兑现 × 意外 × 代价/见证**。

**应提取的信息**：

- 节拍图：每章/每场/每集的主导情绪、张力（1–5）、功能（铺垫、升级、回报、过渡、反转、呼吸、信息释放）。
- 爽点清单：类型、铺垫、承诺、阻碍、主角行动、见证者、周围反应、收获、代价、余韵、新颖度、与上一次同类型爽点的间隔。
- 爽点类型：逆袭打脸、越级反杀、身份揭露、扮猪吃虎、获得资源/至宝、突破升级、智斗碾压、收服追随、护短报恩、经营致富、探索解密、规则漏洞、情感确认、建立势力/封号、日常反差幽默等。以作品实际为准，不硬套标签。
- 压抑—释放周期：压抑是否公平（有铺垫、有反抗、不是纯虐主）；势能是否足够；释放是否匹配势能；连续压抑的上限在哪里；释放之后是否留下新问题。
- 节奏指标：平均几章出现一次可感回报；最长无回报区间；卷内高潮落在什么位置；日常/过渡章承担什么功能；说明和回顾占比。
- "水"的诊断：重复信息、原地打转、无目标对话、无代价战斗、无效换地图、反复复述心理活动、只堆设定不推进。
- 加码方式：同一种爽点如何升级——对手更强、见证者层级更高、代价更大、方式更新、余韵更长；是否只是把数值换大。

**可记录字段**：

```text
D09_pacing_payoffs.data
  beat_map: { ref: string, tension: 1..5, emotion: string, beat_type: string, function: string, one_line: string }[]
  payoffs: {
    payoff_id: string, type: string, setup_refs: string[], promise: string, obstacle: string, action: string,
    witnesses: string[], reaction: string, reward: string, cost: string, aftertaste: string,
    novelty: 1..5, intensity: 1..5, gap_since_last_same_type?: string, evidence_refs: string[]
  }[]
  cycle_metrics: { avg_gap_all?: string, avg_gap_volume_climax?: string, longest_no_payoff_gap?: string, payoff_count_by_type?: Record<string, number>, quiet_scene_functions: string[] }
  release_design: { pressure_type: string, pressure_refs: string[], release_ref: string, ratio: string, fairness: string }[]
  inflation_notes: string[]
  water_signals: { signal: string, ref: string, fix: string }[]
```

**对内容创作与知识库的价值**：

- 平台按章售卖阅读期待，读者需要在合理间隔内获得"可感回报"，否则再宏大的设定也会被弃。爽点账本把"爽"从直觉变成可设计、可检查、可迭代的结构。
- 它能同时防止两种极端：一直憋屈导致读者流失；一直无脑爽导致麻木和战力崩坏。真正耐看的长篇，爽点类型会轮换，势能会积累，兑现会升级，代价会留下后果。
- 对个人写作最直接的用法：开新卷前先画节拍图，标出本卷的 3–5 个核心回报、最长铺垫段和卷末最大释放；写完一卷后回填实际值，检查是否兑现、是否重复、是否水。

---

## D10 冲突、悬念与信息差

**定义**：冲突是目标、资源或价值的不相容；悬念是带有利害和不确定性的开放问题；信息差是不同角色/读者之间的知识不对称。三者共同制造"我想看下一章"的拉力。

**应提取的信息**：

- 冲突层级：内在（恐惧、信念、欲望）、人际（尊严、爱、背叛）、组织（门派、公司、家族）、社会（阶层、制度、时代）、世界（灾难、规则、存亡）、命运（时间、长生、自由）。每层冲突的双方目标、失败代价、升级阶梯、解决方式。
- 冲突质量：双方是否都有合理目标与行动能力；是否形成两难；是否只能靠巧合或降智解决；胜利是否有代价；失败是否真的可能发生。
- 悬念线程：问题、类型（谜题、危机、身份、关系、倒计时、秘密）、已给线索、红鲱鱼、赌注、预期回收点、实际回收点、当前状态。
- 信息差：谁知道什么、谁不知道、读者站在哪一边（领先角色/落后角色/同步）；揭示时机带来的是悬念、反讽、智斗爽感还是震惊。
- 钩子：章末、场景末、卷末钩子的类型（危机、谜题、决定、逆转、新信息、新人物/新地图、倒计时、情感债务、承诺兑现前的最后一拍）；强度与后续兑现。
- 伏笔账本：埋设点、公平线索、回收点、间隔；是否"机械降神""挖坑不填""吃书"。
- 信息释放审计：每一次揭露是否改变读者对人物/世界/主线的理解，还是只是又解释了一段设定。

**可记录字段**：

```text
D10_conflict_suspense.data
  conflicts: { conflict_id: string, level: "internal" | "interpersonal" | "organizational" | "societal" | "world" | "fate", parties: string[], goals: string[], stakes: string, dilemma: string, escalation_steps: string[], resolution_ref?: string, cost: string, evidence_refs: string[] }[]
  suspense_threads: { thread_id: string, question: string, type: string, opened_ref: string, clues: string[], red_herrings: string[], stakes: string, expected_payoff_ref?: string, actual_payoff_ref?: string, status: "open" | "partial" | "closed" | "abandoned" }[]
  info_gaps: { gap_id: string, knower: string, ignorant: string, content: string, reader_position: "ahead" | "behind" | "equal", reveal_ref?: string, effect: string }[]
  hooks: { hook_id: string, ref: string, position: "chapter_end" | "scene_end" | "arc_end", type: string, question: string, intensity: 1..5, payoff_ref?: string, status: "open" | "paid" | "abandoned" }[]
  foreshadowing: { thread_id: string, plant_ref: string, clue: string, fair_play: "是" | "否" | "存疑", payoff_ref?: string, gap_chapters?: string, status: "open" | "partial" | "closed" | "abandoned" }[]
  info_release_audit: { reveal_ref: string, new_info: string, changes_understanding: boolean, note: string }[]
```

**对内容创作与知识库的价值**：

- 连载的"下一章为什么值得点"，靠的是尚未解决的冲突和有分量的问题。冲突让场景有火花，悬念让读者带着问题翻页，信息差让"智斗、反杀、身份揭露"有公平的依据。
- 账本化管理可以防止长篇最常见的三种崩坏：没有真正的失败可能、悬念挖坑不填、关键时刻靠天降设定解决。把伏笔和承诺列成表，写到后期才不会吃书。
- 读者活跃于本章说，喜欢竞猜、考据和提前推理。公平线索、可验证的回收和"意料之外、情理之中"的反转，会显著提高参与感与口碑。

---

## D11 情绪调动与读者期待管理

**定义**：设计读者在阅读中的情绪轨迹（好奇、愤怒、担忧、希望、痛快、敬畏、温暖、悲伤）与预期（承诺、进度、兑现、惊喜），让读者愿意持续投入时间和订阅。

**应提取的信息**：

- 情绪曲线：每章/单元/卷的主导情绪、强度、触发事件、持续时间、余韵；"紧张—松弛"的呼吸节奏。
- 代入与共情装置：主角初始处境的可共鸣性（普通人、被轻视、被剥夺、被误解、被辜负）、共同目标、保护欲、亏欠感、佩服点；读者是"想成为他"还是"心疼他/佩服他"。
- 情绪势能：爽点前的压抑、不公、误解、威胁是否充分、公平、可反抗；释放是否匹配势能；是否用"虐"来制造廉价刺激。
- 读者问题与追读动机：此刻读者最想知道什么？最想看到哪种回报？最担心哪个角色？最期待哪个新地图/新关系/新能力？
- 承诺管理：显性承诺（简介、主角目标、作者明示）与隐性承诺（类型惯例、标签、基调）；是否给出进度标记；是否按时兑现；延迟兑现时是否给出补偿或新期待。
- 反转与意外：是否"意料之外、情理之中"；是否为了反转牺牲人物逻辑；反转后是否产生新的问题。
- 基调契约：热血、轻松、黑暗、温情、悬疑的比例；幽默、暴力、感情线、说教各自的权重；是否与目标读者预期一致，是否长期稳定。
- 期待错位与毒点：读者以为要看 A，实际给了 B；角色 OOC；强行误会；主角窝囊；金手指消失；配角抢戏；道德双标；重要角色被轻率处理。

**可记录字段**：

```text
D11_emotion_expectation.data
  emotional_curve: { ref: string, dominant_emotion: string, intensity: 1..5, trigger: string, delivery: string, aftertaste: string }[]
  identification_devices: { device: string, ref: string, effect: string }[]
  pressure_valves: { type: "unfairness" | "misunderstanding" | "threat" | "loss" | "humiliation" | "deadline" | "other", refs: string[], fairness: string, release_ref?: string, release_ratio?: string }[]
  reader_questions: { ref: string, question: string, want_type: string, urgency: 1..5, answer_ref?: string }[]
  promises: { promise_id: string, content: string, explicit_or_implicit: "explicit" | "implicit", made_ref: string, progress_markers: string[], deadline_ref?: string, fulfilled_ref?: string, status: "open" | "partial" | "fulfilled" | "broken" | "deferred", compensation_if_late?: string }[]
  reversal_audit: { ref: string, setup: string, surprise: 1..5, fairness: 1..5, cost_to_character: string, note: string }[]
  tone_contract: { dominant: string, humor: 1..5, darkness: 1..5, romance: 1..5, violence: 1..5, hope: 1..5, target_reader_fit: string }
  expectation_risks: { risk_type: string, ref: string, why: string, fix: string }[]
```

**对内容创作与知识库的价值**：

- 读者按章付费，本质上是在为"下一章的情绪回报"付费。期待—兑现循环才是留存的底层机制：读者要有一个持续在意的问题，并相信作者会给出值得的答案。
- 这个维度把"读者为什么追"变成可检查的问题清单和承诺清单，帮助你在写每一章前明确：这一章给读者什么情绪？推进了哪个问题？兑现或延迟了哪个承诺？延迟有没有补偿？
- 它也帮助管理"虐点/压抑"：压抑必须公平、有反抗、有出口；释放必须匹配势能。否则读者不会觉得"厚积薄发"，只会觉得"作者在故意折磨主角"。

---

## D12 叙事视角与文笔风格

**定义**：谁在讲、离人物多远、叙述是否可信，以及句法、词汇、段落、描写、对话、幽默等构成的"文字声音"。在网文里，清晰、画面感、代入感与节奏通常比辞藻堆砌更重要。

**应提取的信息**：

- POV：第一/第三人称；限知/全知；单/多视角；切换频率与标记方式；叙述者是否可靠；叙事距离；时态（如适用）。
- 声音：句子长短、段落长度、口语/书面比例、古风/现代/专业词汇、内心独白比例、叙述态度（冷静、热血、调侃、嘲讽、温情）、金句密度。
- 描写配比：对话、动作、环境、心理、说明各占多少；常用感官通道；镜头感与画面感；战斗描写是否清晰。
- 对话：承担什么功能（推进、揭示、塑造、冲突、喜剧）；潜台词水平；角色区分度；台词长度；"打脸台词"的构造方式。
- 节奏与可读性：手机屏幕上的段落长度、长句比例、术语密度、解释性段落、重复口癖、标点节奏。
- 风格公式：例如"用冷峻克制的限知第三人称 + 短句和器物细节，讲一个缓慢失控的规则怪谈"。
- 可学与不可学：可以学节奏、句法功能、叙述距离、信息释放方式、画面组织；不能照搬标志性句式、专名、意象组合和桥段表达。

**可记录字段**：

```text
D12_narration_style.data
  pov: { type: "first" | "third_limited" | "third_omniscient" | "multiple" | "other", holders: string[], switch_frequency: string, reliability: string, distance: string, tense?: string }
  voice: { register: string, sentence_length: string, paragraph_length: string, monologue_ratio: string, humor_type: string, diction_markers: string[], attitude: string, quotable_density: "低" | "中" | "高" }
  mode_mix: { dialogue: string, action: string, description: string, introspection: string, exposition: string }
  dialogue: { functions: string[], subtext_level: "低" | "中" | "高", differentiation: string, sample_gist: string[] }
  readability_metrics: { avg_paragraph_chars?: number, long_sentence_ratio?: string, term_density?: string, white_space?: string }
  style_formula: string
  signature_devices: { device: string, effect: string, overuse_risk: string }[]
  imitation_boundary: { learnable: string[], do_not_copy: string[] }
```

**对内容创作与知识库的价值**：

- 文风必须服务类型契约和阅读场景。再漂亮的句子，如果挡住冲突、拖慢钩子、增加理解成本，在连载里就是负资产。拆解时要看"风格如何帮助读者更快代入、更清楚看见画面、更顺畅地获得情绪回报"。
- 它帮助新手从"模仿某位大神的腔调"升级为"提炼可用的叙事参数"：把说明拆进动作，把设定拆进使用，把人物态度拆进对话，把长段心理拆进选择。
- 对影视作品而言，这一维要额外做"镜头语言→文字画面"的翻译：剪辑、蒙太奇、反应镜头、留白、配乐情绪，分别对应什么样的段落、转场和心理描写，而不是把画面逐帧写成流水账。

---

## D13 章节级写作技术（场景/对话/战斗/断章）

**定义**：组成连载的最小可复用单元：一个场景、一章、一场战斗、一次对话、一个转场、一个章末钩子。它决定"每一章是否有一口好吃的"。

**应提取的信息**：

- 章节解剖：开头钩子（前 100–300 字）、场景目标、阻碍、转折、回报/进展、章末钩子；全章字数和段落数（如可得）。
- 场景：目标—冲突—转折—结果；"晚进早出"；画面锚点；人物走位；信息藏在动作和对话里，而不是由旁白集中说明。
- 战斗：赌注、规则、双方策略、空间与招式清晰度、升级/反转、代价、战后清算与余波；是否写成"数值播报"或"技能名称对轰"。
- 对话：谈判、挑衅、打脸、告白、解释、结盟等场景的意图、潜台词、施压—回应—围观—升级的节奏；是否存在长篇说明。
- 日常与过渡：日常章承担什么功能（人物关系、休息、铺垫、喜剧、情感账户、世界观质感）；是否用"日常"掩盖不推进。
- 章末钩子类型：危机、谜题、决定、逆转、新信息、新人物/新地图、倒计时、情感债务、承诺兑现前的最后一拍；钩子之后是否真的兑现。
- 移动端排版：段落长度、留白、对话比例、长段落、术语堆叠、scene break 的使用。

**可记录字段**：

```text
D13_chapter_craft.data
  chapter_blueprints: { ref: string, approx_chars?: number, opening_hook: string, scene_goal: string, obstacle: string, turn: string, payoff_or_progress: string, closing_hook: string, hook_type: string, dominant_mode: string, evidence_refs: string[] }[]
  fight_cases: { case_id: string, ref: string, stakes: string, rules_used: string[], beats: string[], turning_point: string, cost: string, aftermath: string, clarity: 1..5, payoff: string }[]
  dialogue_cases: { case_id: string, ref: string, goal: string, participants: string[], tactics: string[], subtext: string, power_shift: string, exit_line_gist: string, function: string }[]
  exposition_cases: { ref: string, info: string, disguise: string, effectiveness: string, dump_risk: "低" | "中" | "高" }[]
  daily_scene_functions: { ref: string, function: string, relation_change: string, payoff_setup: string }[]
  endings: { ref: string, type: string, pull: 1..5, promised_next: string }[]
  mobile_readability: { avg_paragraph_chars?: number, max_paragraph_chars?: number, dialogue_ratio?: string, term_density?: string, notes: string }
```

**对内容创作与知识库的价值**：

- 这是"下一章怎么写"的模块。高层主题和卷结构必须落到一个个可执行的场景动作：这一章从哪一句开始，主角要什么，谁挡他，哪一刻翻转，给读者什么回报，最后一句留什么钩子。
- 它把"打脸、战斗、对话、日常"变成可练习的单元。比如打脸不是主角说一句狠话，而是"铺垫—挑衅—压抑—出手—见证者反应—身份/实力揭露—余波"的完整场景工程。
- 读者在手机上逐章阅读，章末钩子直接影响下一章打开率，段落和说明密度直接影响阅读顺畅度。这个维度最贴近日常码字，也最适合配合模板做刻意练习。

---

## D14 数据反馈与读者批评

**定义**：作品在真实读者市场中的数据曲线、章节弃读点、本章说/书评的高频情绪与批评、口碑与改编反馈，用于验证或修正前 13 个维度的判断，而不是取代文本分析。

**应提取的信息**：

- 数据快照：追读、首订、均订、高订、月票、评分、榜单、完读率、收订比等（如可得）；注明时间点与来源，平台口径可能变化，不要编造。
- 关键节点：黄金三章后、第一次推荐、上架首章、卷末、换地图、重要角色死亡/感情线、结局；这些节点前后数据或评论是否异常。
- 读者反馈编码：爽、燃、泪、笑、惊、惑、弃、骂、催更；高频赞点、高频毒点、争议点、误解点；用短引或概括记录，不整段搬运。
- 弃书/差评原因：节奏拖、主角憋屈、OOC、逻辑硬伤、设定堆砌、感情线处理、断更、烂尾、换地图重复、水字数、价值观冲突。
- 数据与文本的对应：哪个设计可能带来高追读、高首订、后期疲软；只提出假设，不轻易宣布因果。
- 归因边界：平台推荐、作者名气、更新量、题材红利、改编联动、同档期竞争等混杂因素；区分可迁移的创作动作与不可复制的时代/资源红利。

**可记录字段**：

```text
D14_reception_data.data
  data_snapshot: { metric: string, value: string, as_of?: string, source?: string, verified: boolean }[]
  timeline_events: { ref_or_date: string, event: string, data_change?: string, reader_reaction: string, possible_cause: string, confidence: "高" | "中" | "低" }[]
  feedback_codes: { code: "爽" | "燃" | "泪" | "笑" | "惊" | "惑" | "弃" | "骂" | "催更", frequency: "低" | "中" | "高", typical_gist: string, refs: string[] }[]
  praise_patterns: { pattern: string, evidence_refs: string[], link_to_modules: string[] }[]
  critique_patterns: { pattern: string, evidence_refs: string[], link_to_modules: string[], fix_suggestion: string }[]
  drop_off_hypotheses: { point: string, signal: string, hypothesis: string, confidence: "高" | "中" | "低", validation_needed: string }[]
  confounders: string[]
  transferable_vs_contextual: { transferable: string[], contextual: string[] }
```

**对内容创作与知识库的价值**：

- 内容平台是数据反馈相对丰富的平台，学会看追读、首订、均订和本章说，能帮你定位问题发生在开篇、爽点、人物、节奏还是长线引擎，而不是笼统地归结为"文笔不好"。
- 但数据充满噪音和幸存者偏差。拆解别人的成功时，如果只记录"它数据好，所以它的写法对"，很容易学到表象。这个维度要求把数据当作"待解释的结果"，与文本证据、读者评论交叉验证。
- 没有数据时，这一维可以留空并标注"未获取"，但不要用臆测的订阅数或读者评论充数。深拆档建议尽量收集公开评论与作者/编辑复盘，作为对文本判断的校验。

---

## D15 套路库存与原创转化

**定义**：把具体作品中的桥段、设定、人设、节拍，抽象成可检索的"模式卡/反模式卡/实验卡"，并与个人知识库、创作项目连接，完成从"看懂"到"能用"的最后一公里。

**应提取的信息**：

- 三层抽象：事实层（作品里发生了什么）→ 机制层（为什么有效、成立条件、代价、风险）→ 迁移层（换世界观、身份、目标、阻力、方式后怎么用）。
- 模式库存：开篇模式、世界规则、人设原型、关系动力、卷结构、单元引擎、爽点、钩子、文风装置。每条都写成"公式 + 前置条件 + 步骤 + 回报 + 风险 + 反例"。
- 反模式/毒点：哪些常见写法在本作中被成功规避或失败呈现；为什么；读者具体在哪个点不适。
- 组合创新：把 A 的引擎 + B 的人物关系 + C 的基调 + D 的题材元素组合；检查是否只是拼贴，是否仍有一个统一承诺。
- 原创变体：至少写出两个"换皮测试"变体，改变三个以上核心要素（世界、身份、目标、阻力、关系、代价、解决方式、基调），保留机制，不保留表达。
- 个人项目映射：我的书或想写的书，在开篇/卷纲/人物/爽点/文风哪个阶段适用；具体改哪一段；如何验证（试读、对照表、章节实验）。
- 版权边界：不复制原文，不照搬人物、专名、标志性场景、文案和独特表达；区分"思想、风格、结构"与"具体表达"，避免洗稿。

**可记录字段**：

```text
D15_tropes_transfer.data
  pattern_inventory: { pattern_id: string, name: string, category: "premise" | "world_rule" | "character" | "relationship" | "structure" | "opening" | "serial_engine" | "payoff" | "conflict" | "hook" | "emotion" | "style" | "chapter_craft" | "anti_pattern", one_liner: string, examples_refs: string[], frequency: "低" | "中" | "高", genre_fit: string }[]
  originality_variants: { source_pattern_id: string, variant_name: string, changed_elements: string[], new_world: string, new_identity: string, new_goal: string, new_obstacle: string, new_payoff: string, new_cost: string, sketch: string }[]
  anti_patterns: { name: string, what_fails: string, why_readers_reject: string, refs: string[], how_to_avoid: string }[]
  combination_ideas: { combo_formula: string, promise: string, engine: string, risk: string, next_test: string }[]
  project_mappings: { project: string, stage: string, applicable_pattern_ids: string[], proposed_change: string, validation_step: string }[]
  ip_boundary_notes: string[]
```

**对内容创作与知识库的价值**：

- 拆解的终点不是"这本书真好看"，而是"我多了一个能用来写下一本的工具"。这个维度让每拆一部作品，都往你的套路库、反套路库、结构库和实验库里存入可检索的资产。
- 对新人作者，它直接回答"我下一本可以怎么写，但不抄袭"：保留作品验证过的心理机制和节拍，替换世界观、身份、关系、代价和表达，形成自己的组合。
- 当知识库积累到 5–10 部作品后，可以跨作品合并同类卡片，写成"开篇钩子的 8 种用法""打脸的 6 种变体""换地图不崩的 4 个前提"这样的专题页。这时知识开始复利，而不是散落在各篇笔记里。

---
