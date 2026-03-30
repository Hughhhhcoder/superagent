# SuperAgent v3.1

**EN**: A squad-based OpenClaw orchestration skill with strict gates for evidence, attestation, heartbeat, and deterministic progress reporting.  
**中文**：一个固定小队编排的 OpenClaw 技能，内置证据、签名、心跳、以及“可审计的确定性进度简报”强约束。

## At A Glance | 核心概览

| Item | English | 中文 |
| --- | --- | --- |
| Main role | Main agent orchestrates only: clarify, profile, plan, merge, final gate, report | 主 Agent 只做编排：澄清、建模、规划、汇总、终审、报告 |
| Fixed squads | `development`, `research`, `content` (maker + reviewer) | 固定三小队：开发/调研/内容（maker + reviewer） |
| Dev execution | Development squad is ACP-required by default | 开发小队默认必须走 ACP |
| Skill policy | Subagents must assess/use relevant skills and justify skips | 子代理必须评估/使用相关技能，未使用需给合规理由 |
| Progress reporting | One-line real progress every 5 minutes (startup + interval + final) | 每 5 分钟一句真实进度（启动即报 + 周期播报 + 完成收尾） |

## Architecture | 架构

### Main Agent State Machine
`Intake -> Clarify -> BuildTaskProfile -> BuildSquadPlan -> RunSquads -> CollectGroupPackets -> CrossSquadMerge -> FinalGate -> Report`

### Squad Mini-Cycle
`SquadStart -> MakerDraft -> ReviewerGate -> Rework(optional) -> ReviewerRecheck(optional) -> GroupVerdict -> EmitGroupPacket`

### Fixed Role Keys
- `dev-maker`, `dev-reviewer`
- `research-maker`, `research-reviewer`
- `content-maker`, `content-reviewer`

## Workflow Diagram | 工作流程图

```mermaid
flowchart TD
  U["User Request / 用户需求"] --> I["Intake / 接收任务"]
  I --> C["Clarify / 澄清任务"]
  C --> TP["BuildTaskProfile / 构建任务画像"]
  TP --> SP["BuildSquadPlan / 构建小队计划"]
  SP --> RS["RunSquads / 执行小队"]

  RS --> DEV["Development Squad / 开发小队<br/>dev-maker -> dev-reviewer (ACP by default)"]
  RS --> RES["Research Squad / 调研小队<br/>research-maker -> research-reviewer"]
  RS --> CON["Content Squad / 内容小队<br/>content-maker -> content-reviewer"]

  DEV --> GP["GroupPacket / 小队结果包"]
  RES --> GP
  CON --> GP

  GP --> CG["CollectGroupPackets / 收集结果包"]
  CG --> XM["CrossSquadMerge / 跨小队合并"]
  XM --> FG["FinalGate / 最终质量门"]
  FG --> RP["Report / 结果报告"]

  RS -. "Heartbeat / 心跳" .-> HB["Heartbeat Checks / 心跳校验"]
  RS -. "Every 5 min / 每5分钟" .-> PR["Progress Reporter / 进度简报<br/>项目进展百分之xx，已完成xxx，正在做xxx。"]
  PR --> FG
  HB --> FG
```

## Deterministic Progress Reporting | 确定性进度简报

Progress sentence template:

```text
项目进展百分之{xx}，已完成{xxx}，正在做{yyy}。
```

Rules:
- Progress percentage is computed from real orchestration milestones only (not model self-report).
- Milestones include:
  - Main milestones: `Intake/Clarify/BuildTaskProfile/BuildSquadPlan/CrossSquadMerge/FinalGate/Report`
  - Squad milestones: each squad `GroupPacket approved`
- Hard checks:
  - `ProgressCadence` (startup + every 300s + final, with small drift allowance)
  - `ProgressTruthfulness` (sentence fields must match heartbeat-derived snapshot)
- Any progress check failure blocks completion (`EXIT_QUALITY=30`).

## Quality & Enforcement | 质量与强约束

- Common gates:
  - execution mode + attestation consistency
  - freshness/history/version/reality checks
  - heartbeat liveness checks
  - relevant skill usage checks
- Task-specific gates:
  - DevelopmentGate
  - ResearchGate
  - ContentGate
- Scoring gate: total `>= 90` and each dimension `>= 16/20`.

## CLI Quick Start | 快速开始

```bash
# 1) Validate mission contract
superagent validate --mission examples/mission.sample.json

# 2) Run orchestration
superagent run --mission examples/mission.sample.json --agent main --timeout 300 --max-attempts 3

# 3) Render report from artifact
superagent report --run runs/<run-id>.json
```

Common options:
- `--thinking high|xhigh`
- `--heartbeat-max-idle 180`
- `--auto-fix-config`
- `--output <path>`

## Mission Contract | 输入契约

Required keys:
- `Mission`
- `Context`
- `Constraints`
- `DoD`
- `Output`
- `Acceptance`
- `Dependencies`
- `Evidence`
- `Risk`

## Run Artifact Highlights | 运行工件重点字段

- `taskProfile`
- `squadPlan`
- `groupPackets`
- `enforcementChecks`
- `finalVerdict`
- `heartbeatLog` / `heartbeatSummary`
- `progressReports` / `progressSummary`

## Exit Codes | 退出码

| Code | Meaning |
| --- | --- |
| `0` | Success |
| `10` | Mission contract validation failed |
| `20` | OpenClaw preflight failed |
| `30` | Quality gate failed |
| `40` | Runtime or parse failure |

## Repository Layout | 仓库结构

```text
.
├── SKILL.md
├── skill.json
├── _meta.json
├── superagent
├── superagent_cli.py
├── examples/mission.sample.json
└── tests/test_superagent_cli.py
```

## Local Test | 本地测试

```bash
python3 -m unittest -v tests/test_superagent_cli.py
```

## Notes | 说明

- No offline simulation fallback.  
  不提供离线模拟回退，运行必须走真实 OpenClaw 调用链路。
- Main agent consumes squad `GroupPacket` outputs, not raw draft noise.  
  主 Agent 只消费小队 `GroupPacket`，不消费小队内部草稿噪声。
