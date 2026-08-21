# SuperAgent v3.1

> A squad-based OpenClaw orchestrator for development, research, and content work—with explicit contracts, maker/reviewer loops, evidence gates, and auditable run artifacts.

SuperAgent turns a structured mission into a routed execution plan. The main agent handles intake, clarification, task profiling, squad planning, cross-squad merge, and the final gate; fixed maker/reviewer squads perform the work and return normalized `GroupPacket` results.

The detailed Chinese operating contract lives in [SKILL.md](SKILL.md). The repository is intentionally a small, dependency-free Python CLI rather than a hosted service.

## What it solves

Agent orchestration often fails silently: work is routed to the wrong role, evidence is stale, reviewers are skipped, progress claims are unverifiable, or sessions remain open after a run. SuperAgent makes those conditions explicit and blocks completion when the required evidence is missing.

## Architecture

```text
Mission JSON
    │
    ▼
Intake → Clarify → TaskProfile → SquadPlan
                                  │
             ┌────────────────────┼────────────────────┐
             ▼                    ▼                    ▼
       development            research              content
       dev-maker              research-maker        content-maker
       dev-reviewer           research-reviewer     content-reviewer
             └────────────────────┼────────────────────┘
                                  ▼
                 GroupPackets → CrossSquadMerge → FinalGate → Report
```

The three fixed squads are:

| Squad | Maker / reviewer | Default execution path | Main output |
| --- | --- | --- | --- |
| `development` | `dev-maker` / `dev-reviewer` | ACP required | implementation plan, patch/test summary, regression risks |
| `research` | `research-maker` / `research-reviewer` | OpenClaw agent | decision frame, alternatives, evidence table, recommendation |
| `content` | `content-maker` / `content-reviewer` | OpenClaw agent | brief, angles, draft/beat sheet, claim ledger, publish package |

Routing is based on `TaskProfile` and `SquadPlan`, not a single flat task label. A task containing development work is ACP-gated; research and content work do not require ACP by default.

## Guarantees and quality gates

- **Mission contract:** every run starts from the required `Mission`, `Context`, `Constraints`, `DoD`, `Output`, `Acceptance`, `Dependencies`, `Evidence`, and `Risk` fields.
- **Maker/reviewer loop:** each squad can be reworked once and rechecked once; a remaining conflict is escalated instead of hidden.
- **Skill awareness:** makers and reviewers record `SkillPlan`, `SkillsUsed`, and `SkillUseAssessment`. Missing relevant skill use fails the gate.
- **Evidence discipline:** freshness, historical baseline, version delta, reality mapping, source URLs, publication dates, retrieval dates, and cross-checks are recorded in the packet.
- **Development safety:** development work runs through isolated ACP session keys containing both the run ID and role key.
- **Retry and escalation:** runs support up to three attempts; retries force `xhigh` thinking and carry failed checks into the next prompt.
- **Liveness:** main and squad heartbeat events are monitored; missing heartbeats and subagent idle timeouts block completion.
- **Truthful progress:** a one-line progress report is emitted at startup, every five minutes, and at the end. Cadence and truthfulness are separate quality checks.
- **Session hygiene:** the run ends with `openclaw sessions cleanup`; failed cleanup is recorded and blocks a successful result.
- **Score gate:** the final verdict requires a total score of at least `90` and every rubric dimension to be at least `16`.

## Requirements

- Python 3.10 or newer.
- OpenClaw installed and available as `openclaw` on `PATH`.
- A configured OpenClaw `main` agent and reachable channel probe for `run`.
- ACP support for missions that route to the `development` squad.
- Network access when a mission requires current external sources; the CLI records freshness metadata but does not invent missing evidence.

`validate` only checks the mission contract. `run` additionally performs OpenClaw preflight (`openclaw config validate` and channel probing) before starting agents.

## Quickstart

```bash
git clone https://github.com/Hughhhhcoder/superagent.git
cd superagent

# Validate the included mission contract without starting OpenClaw agents.
./superagent validate --mission examples/mission.sample.json

# Run the orchestration and write a JSON RunArtifact under runs/.
./superagent run --mission examples/mission.sample.json --agent main

# Render a human-readable report from the resulting artifact.
./superagent report --run runs/<run-id>.json
```

The included mission routes to `research` and `content`, so it demonstrates cross-squad handoff without requiring the development ACP path. To validate a development mission, include implementation-oriented language in `Mission`/`Context` and make sure ACP is available.

If OpenClaw configuration needs the supported automatic repair flow, opt in explicitly:

```bash
./superagent run \
  --mission examples/mission.sample.json \
  --agent main \
  --auto-fix-config
```

`--auto-fix-config` may change OpenClaw configuration. Review that behavior before using it in automation.

## Mission contract

The input is a UTF-8 JSON object. The required keys are intentionally explicit:

| Key | Purpose |
| --- | --- |
| `Mission` | The decision or delivery request to execute. |
| `Context` | Background, audience, and operating conditions. |
| `Constraints` | Language, scope, time, budget, or policy boundaries. |
| `DoD` | Definition of done. |
| `Output` | Required artifact shape. |
| `Acceptance` | Quality and acceptance criteria. |
| `Dependencies` | Required tools, agents, channels, or data. |
| `Evidence` | Evidence standard and traceability requirements. |
| `Risk` | Known uncertainty and risk boundaries. |

See [examples/mission.sample.json](examples/mission.sample.json) for a complete research + content example.

## CLI reference

```text
superagent validate --mission <file>
superagent run --mission <file> [options]
superagent report --run <run-artifact.json>
```

Useful `run` options:

| Option | Default | Description |
| --- | --- | --- |
| `--agent` | `main` | OpenClaw agent ID. |
| `--session-id` | empty | Reuse an existing OpenClaw session when supported. |
| `--timeout` | `300` | Role execution timeout in seconds. |
| `--thinking` | `xhigh` | Initial thinking level: `high` or `xhigh`. Retries force `xhigh`. |
| `--max-attempts` | `3` | Maximum automatic remediation attempts: `1`–`3`. |
| `--heartbeat-max-idle` | `180` | Maximum accepted heartbeat gap in seconds. |
| `--subagent-idle-timeout` | `300` | No-progress timeout for a subagent role. |
| `--auto-fix-config` | off | Run OpenClaw doctor repair when preflight fails. |
| `--output` | `runs/` | Artifact file path or output directory. |

Exit codes:

| Code | Meaning |
| --- | --- |
| `0` | Run completed and passed the final gate. |
| `10` | Mission contract is invalid. |
| `20` | OpenClaw preflight failed. |
| `30` | A quality gate failed. |
| `40` | Runtime or payload parsing failed. |

## RunArtifact

Every `run` writes a JSON artifact containing the execution evidence, including:

- `taskProfile` and `squadPlan`;
- normalized `groupPackets` from maker/reviewer squads;
- `finalVerdict` and `enforcementChecks`;
- retry `attempts` and failed checks carried between attempts;
- `heartbeatLog`, `heartbeatSummary`, and `progressReports`;
- `sessionCleanup` status;
- `blockingReason` when the final gate does not pass.

The `report` command reads this artifact without contacting OpenClaw and prints a concise Markdown report.

## Repository map

```text
.
├── superagent                 # executable CLI shim
├── superagent_cli.py          # orchestration and quality-gate implementation
├── SKILL.md                   # detailed Chinese operating contract
├── examples/mission.sample.json
├── runs/                      # sample RunArtifact JSON files
├── tests/test_superagent_cli.py
├── skill.json                 # skill metadata
└── _meta.json                 # package metadata
```

## Development and tests

The CLI uses Python's standard library only; no package installation is required for the local test suite.

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile superagent_cli.py
```

When changing routing or quality gates, update the corresponding tests and the contract in `SKILL.md` together. Do not add secrets, provider credentials, or production transcripts to mission files or checked-in run artifacts.

## Security and operational boundaries

SuperAgent invokes the local `openclaw` executable and delegates work to configured agents. It is an orchestration layer, not a sandbox: review the mission, agent permissions, channel configuration, and `--auto-fix-config` behavior before running it against sensitive repositories or production systems.

The run artifact records evidence and operational metadata for auditability. Keep external source URLs and mission content free of credentials or personal data that should not be committed.

## License

This repository does not currently declare a license. Unless a license file is added, the code is not granted for copying, modification, or distribution by default.
