# 作品参考：知识包与知识卡字段规范

> 何时加载：生成、修改或校验 `02_知识包.json`、知识卡、六张账本时读取。
> 机器校验：`python scripts/validate_pack.py <知识包.json>`。校验失败必须修复后重新校验；不允许带错交付。

## 1. 顶层结构

```json
{
  "schema_version": "1.0",
  "pack_id": "KP-YYYYMMDD-NNN",
  "created_at": "YYYY-MM-DD",
  "mode": "quick | standard | deep | targeted",
  "source": {},
  "scores": {},
  "modules": {},
  "knowledge_cards": [],
  "ledgers": {},
  "quality_check": {}
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `schema_version` | string | 是 | 固定 `"1.0"` |
| `pack_id` | string | 是 | 知识包编号，如 `KP-20261231-001` |
| `created_at` | string | 是 | `YYYY-MM-DD` |
| `mode` | enum | 是 | `quick` / `standard` / `deep` / `targeted` |
| `source` | object | 是 | 作品信息与证据索引 |
| `scores` | object | 是 | 8 项评分与理由 |
| `modules` | object | 是 | D00–D15 中已完成的模块；快拆/专项可缺省未做模块 |
| `knowledge_cards` | array | 是 | 原子知识卡 |
| `ledgers` | object | 是 | 六张账本，全部键必须存在，可为空数组 |
| `quality_check` | object | 是 | 质量门结果 |

## 2. `source` 结构

```json
{
  "work_id": "W-20261231-001",
  "title": "",
  "creator": "",
  "source_type": "novel | film | tv | anime | comic | other",
  "year": 2020,
  "version_note": "",
  "coverage": {"covered": [], "omitted": [], "completion": "full | partial | sample", "spoiler_level": "none | partial | full"},
  "materials": [],
  "evidence_index": [
    {"ref": "S-001", "locator": "第1章 / 第1集 00:03:20", "note": "证据事实概括", "quote": "", "confidence": "high | medium | low"}
  ]
}
```

- `evidence_index` 的 `ref` 必须唯一，格式建议 `S-001` 起递增；`quote` 可省略或空串，若有则 ≤30 字。
- `materials` 写清材料类型：原文节选、全文字数、字幕稿、时间码笔记、公开评论、无材料（模型知识）。
- `completion`: `full` = 全文/全季覆盖；`partial` = 主体覆盖但有缺口；`sample` = 抽样/片段。

## 3. 模块结构

键名固定如下（不要自造键名）：

```text
D00_meta
D01_positioning
D02_world
D03_theme
D04_characters
D05_relations
D06_plot
D07_opening
D08_engine
D09_pacing_payoffs
D10_conflict_suspense
D11_emotion_expectation
D12_narration_style
D13_chapter_craft
D14_reception_data
D15_tropes_transfer
```

每个模块统一结构：

```json
{
  "summary": "3–5 句核心判断，含机制判断，不是剧情复述",
  "data": {},
  "strengths": ["至少 1 条，带证据或机制解释"],
  "risks": ["至少 1 条；确实无明显风险时写‘暂未发现，需更多样本验证’"],
  "transferable_lessons": ["至少 1 条可执行动作，写清用在开篇/人物/卷纲/章节的哪里"],
  "evidence_refs": ["S-001"],
  "confidence": "high | medium | low"
}
```

**各模式必做模块**：

| 模式 | 必做模块 |
|---|---|
| `quick` | D00、D01、D04、D06、D07、D09、D10、D12 |
| `standard` | D00–D13、D15；D14 有数据则填，无数据可省略或填 `summary: "未获取数据"` + `confidence: low` |
| `deep` | D00–D15 全部 |
| `targeted` | 用户指定的 1–3 个模块，键名必须有效 |

**`data` 内部字段**：见 `work_framework.md` 各维度“可记录字段”。校验脚本不强制每个子字段都存在，但 `data` 必须是非空对象，且应覆盖该维度的核心字段；缺失字段用 `null`、空数组或说明性文字，不要删掉结构。

**`evidence_refs` 规则**：

- 每个引用字符串必须能在 `source.evidence_index` 找到。
- 标准/深拆模式下，每个模块至少 1 个有效引用（无材料轻量版请使用 `quick`/`targeted`，不要标 `standard`）。
- 快拆/专项若无材料，允许 `evidence_refs: []`，但 `confidence` 必须为 `medium` 或 `low`，并在 `summary` 或 `risks` 说明“无原文，仅基于公开信息/模型知识”。

## 4. `scores` 结构

> 评分目的与 1–5 分锚点见 `work_guides.md`「三、评分、证据规则与质量门」§1–2；本节只定义 JSON 结构。

```json
{
  "dimensions": {
    "evidence_coverage": {"score": 3, "rationale": "覆盖前3章 + 第一个完整副本 + 结局梗概，中段未读。"},
    "opening_pull": {"score": 4, "rationale": "第一章即有具体麻烦与选择，第三章末给出首个高价值回报。"},
    "payoff_density": {"score": 4, "rationale": "完整单元内每2–3章有一次可感回报，类型有轮换。"},
    "expectation_tension": {"score": 4, "rationale": "主问题与卷内问题交织，章末钩子兑现稳定。"},
    "serial_sustainability": {"score": 3, "rationale": "副本闭环清晰，但中期换地图后出现规则重复。"},
    "character_memorability": {"score": 4, "rationale": "主角有明确底线与代价选择，两名配角有独立欲望。"},
    "style_distinctiveness": {"score": 3, "rationale": "短句节奏清楚，可读性强，但叙述声音可替代性较高。"},
    "transfer_value": {"score": 4, "rationale": "副本规则—资源—结算—新门槛的循环可直接迁移到无限流/游戏异界。"}
  },
  "overall": 3.6,
  "notes": "综合分 = 8 项算术平均。评分衡量拆解价值，不是文学史评价。"
}
```

- 8 个键缺一不可，每项 `score` 为 1–5 的整数，`rationale` 非空。
- `overall` 必须等于平均分（四舍五入到 1 位小数，允许 ±0.06 误差）。
- `evidence_coverage < 3` 时，`overall` 不得高于 4.0；若违反，校验失败。
- 仅在整包需要补充说明时写 `notes`。

## 5. 六张账本

`ledgers` 必须包含全部六个键，值为数组；标准/深拆要求六表非空，快拆至少 3 张非空，专项至少 2 张非空。每张表的条目至少包含以下键（更多字段可自行扩展）：

### 5.1 `promise_ledger`

```json
{"promise": "读者承诺内容", "channel": "简介/开篇/D07", "priority": 1, "made_at": "S-001", "progress": ["已给金手指暗示"], "fulfilled_at": "S-010", "status": "open | partial | fulfilled | broken | deferred", "compensation_if_late": ""}
```

最小校验键：`promise`、`made_at`、`status`（枚举）。

### 5.2 `character_arc`

```json
{"character": "主角名", "initial_state": "起点状态", "desire": "外部目标/内在需要", "flaw": "缺陷/错误信念", "key_choice": "关键选择（含 ref）", "cost": "付出的代价", "end_state": "终点状态", "evidence_refs": ["S-004"]}
```

最小校验键：`character`、`initial_state`、`desire`、`flaw`、`key_choice`、`cost`、`end_state`。

### 5.3 `volume_structure`

```json
{"volume": "第一卷", "goal": "本卷目标", "new_elements": ["新地图", "新力量"], "mini_boss": "卷内主要对手", "midpoint": "中点转折", "climax": "卷高潮", "exit_state": "出口状态", "next_hook": "下一卷钩子", "mainline_progress": "主线推进", "evidence_refs": ["S-008"]}
```

最小校验键：`volume`、`goal`、`new_elements`、`climax`、`exit_state`、`next_hook`。

### 5.4 `payoff_ledger`

```json
{"payoff_id": "P-001", "type": "逆袭打脸/越级反杀/智斗/获得升级/护短/解密/...", "setup": "铺垫（含 ref）", "obstacle": "阻碍", "payoff": "兑现动作/结果", "witnesses": ["见证者/围观者"], "cost": "代价", "aftertaste": "余韵/后续影响", "intensity": 4, "gap_since_last_same_type": "12章", "evidence_refs": ["S-003", "S-006"]}
```

最小校验键：`type`、`setup`、`obstacle`、`payoff`、`witnesses`、`cost`、`aftertaste`、`intensity`（1–5）。`witnesses` 可为空数组（私密爽点/无见证场景），但必须显式存在；`cost` 即使为“无直接代价”也要写明。

### 5.5 `suspense_foreshadow`

```json
{"thread_id": "T-001", "question": "悬念/承诺/伏笔问题", "type": "谜题/危机/身份/关系/倒计时/伏笔", "opened_ref": "S-002", "clues": ["线索1"], "red_herrings": [], "expected_payoff_ref": "S-020", "actual_payoff_ref": "S-021", "status": "open | partial | closed | abandoned", "abandon_reason": ""}
```

最小校验键：`question`、`status`（枚举）。`abandoned` 必须有 `abandon_reason` 或风险说明。

### 5.6 `chapter_blueprints`

```json
{"ref": "第3章 / S5E02 00:12:00", "opening_hook": "开头钩子", "scene_goal": "场景目标", "obstacle": "阻碍", "turn": "转折", "payoff_or_progress": "回报/进展", "closing_hook": "章末钩子", "hook_type": "危机/谜题/决定/逆转/新信息/倒计时/情感债务", "dominant_mode": "战斗/对话/探索/日常/过渡", "evidence_refs": ["S-005"]}
```

最小校验键：`ref`、`opening_hook`、`scene_goal`、`turn`、`payoff_or_progress`、`closing_hook`。

## 6. 知识卡结构

```json
{
  "card_id": "KB-20261231-001-01",
  "title": "给爽点装一个‘见证者’",
  "type": "payoff",
  "one_liner": "同一场胜利，有无见证者，读者的地位反转感差一倍。",
  "source_refs": ["S-004", "S-006"],
  "tags": ["爽点", "打脸", "见证者", "地位反转"],
  "target_genres": ["都市", "玄幻"],
  "applicable_stage": ["开篇", "单元高潮", "卷高潮"],
  "fact": "作品在主角击败对手后，用三组围观者的态度变化完成兑现，而不是只写对手倒下。",
  "mechanism": "读者要的不只是‘主角赢了’，更是‘曾经看轻他的人现在如何看他’。见证者把私人胜负变成公开的地位反转，放大回报。",
  "beat_formula": "1. 公开场合建立轻视/误判 → 2. 对手施压，主角克制或隐藏 → 3. 关键行动揭示实力/身份 → 4. 写2–3组见证者的反应差 → 5. 给胜利一个代价或新麻烦。",
  "preconditions": ["前文已建立旁观者对主角的轻视或误解", "见证者与主角的关系有差异（亲朋/中立/敌对）", "胜利本身符合规则与铺垫"],
  "payoff_or_effect": "尊严、地位、掌控感；读者获得公开承认的情绪回报。",
  "risks": ["围观者集体降智会显得假", "每次都用同一批人惊叹会麻木", "只有反应没有代价会变爽文流水线"],
  "original_variants": [
    {"variant_name": "宗门大比：让最看不起他的外门执事当计分人", "changed_elements": ["世界", "身份", "见证者", "代价"], "new_logline": "被逐出宗门的杂役以对手身份回山门参加大比，负责计分的正是当年赶他走的人。", "sketch": "把公开见证改成‘有权决定他去留的人’，胜利不仅是打赢，还要让对方亲手写下合格。"}
  ],
  "transfer_prompt": "给下一场打脸戏列 3 组见证者，分别写他们胜利前后的一句态度/动作，最后给胜利加一个新麻烦或代价。",
  "novelty": 3,
  "reusability": 5,
  "confidence": "high",
  "status": "draft",
  "related_cards": []
}
```

**必填字段**：`card_id`、`title`、`type`、`one_liner`、`source_refs`、`tags`、`target_genres`、`applicable_stage`、`fact`、`mechanism`、`beat_formula`、`preconditions`、`payoff_or_effect`、`risks`、`original_variants`、`transfer_prompt`、`novelty`、`reusability`、`confidence`、`status`。

**受控词表**：

- `type`: `world_rule` | `theme` | `character` | `relationship` | `structure` | `opening` | `serial_engine` | `payoff` | `conflict` | `hook` | `emotion` | `style` | `chapter_craft` | `trope` | `anti_pattern` | `experiment`
- `confidence`: `high` | `medium` | `low`
- `status`: `draft` | `verified` | `adopted` | `retired`
- `novelty`, `reusability`: 1–5 的整数
- `original_variants[]` 至少 1 个（深拆 ≥2）；每个变体的 `changed_elements` 至少 3 个且不重复；`variant_name`、`sketch` 非空。

**数量要求**：`quick` ≥3；`standard` ≥6；`deep` ≥12；`targeted` ≥2（若只指定 1 个窄模块，可降到 1，但需在 `quality_check.notes` 说明）。校验脚本对 targeted 的最低要求为 1，SKILL 建议 2–5。

## 7. 质量检查结构

```json
{
  "evidence_ok": true,
  "originality_ok": true,
  "data_verified": false,
  "notes": "无公开数据，D14 未展开；证据引用均可在 evidence_index 中定位。"
}
```

- `evidence_ok`、`originality_ok` 必须为 `true`。如果确实未通过，先修复再交付，不要把 `false` 留给用户。
- `data_verified` 表示数据是否核验；无数据时为 `false`，并在 `notes` 写清未获取。
- `notes` 必填字符串，可为空串；建议写抽样、数据缺口、卡片数量例外说明。

## 8. 模板与示例

- 输出模板（拆解报告 / 知识卡 / 完成品节选）：`assets/work_templates.md`
- 可校验示例：`assets/work_example_pack.json`（完整 quick 模式示例，虚构样本，`validate_pack.py` 应 PASS）
- 自建知识包：按本文 §1–7 填写；校验命令 `python scripts/validate_pack.py <path-to-json>`
