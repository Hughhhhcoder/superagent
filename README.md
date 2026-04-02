# SuperAgent v3.1

SuperAgent v3.1 is a squad-based OpenClaw orchestrator.

## Architecture

- Main agent: intake, clarify, task profiling, squad planning, cross-squad merge, final gate, report.
- Fixed squads (maker + reviewer):
  - development: `dev-maker` / `dev-reviewer`
  - research: `research-maker` / `research-reviewer`
  - content: `content-maker` / `content-reviewer`

## Core rules

- Route by `TaskProfile` + `SquadPlan` (not a flat task class).
- Development squad is ACP-gated by default.
- Research/content squads are not ACP-gated by default.
- Subagents must assess and use relevant skills when materially helpful.
- Main agent consumes `GroupPacket` outputs, then runs common + task-specific quality gates.
- Heartbeat monitoring tracks main + squad activity and fails the run when liveness checks are missing.
- Subagent idle watchdog is configurable via `--subagent-idle-timeout` (default `300`); if a subagent shows no progress past this window, the role is marked timeout.
- Main agent emits one-line progress updates every 5 minutes: `项目进展百分之{xx}，已完成{xxx}，正在做{yyy}。`
- Progress cadence + truthfulness are hard gates (`ProgressCadence`, `ProgressTruthfulness`); mismatch blocks completion.
- Run end enforces subagent session cleanup (`openclaw sessions cleanup`); cleanup failure blocks completion (`SessionCleanup`).

## CLI

```bash
superagent validate --mission examples/mission.sample.json
superagent run --mission examples/mission.sample.json --agent main
superagent report --run runs/<run-id>.json
```

Exit codes: `0` success, `10` contract, `20` preflight, `30` quality gate, `40` runtime/parse.
