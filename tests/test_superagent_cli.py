import argparse
import datetime as dt
import json
import pathlib
import subprocess
import tempfile
import unittest
import uuid as uuidlib
from unittest import mock

import superagent_cli as cli


def mission_payload(mission: str, context: str = "综合任务") -> dict:
    return {
        "Mission": mission,
        "Context": context,
        "Constraints": "中文输出，必须结构化可执行。",
        "DoD": "输出可执行方案与风险边界。",
        "Output": "结构化结果",
        "Acceptance": "总分>=90，单项>=16",
        "Dependencies": "OpenClaw main 可用",
        "Evidence": "来源/日期/版本/反证",
        "Risk": "信息过期与逻辑误判",
    }


def source(name: str, published_at: str = "2026-03-20", retrieved_at: str = "2026-03-28", source_type: str = "primary", cross: str = "passed") -> dict:
    return {
        "source": name,
        "publishedAt": published_at,
        "retrievedAt": retrieved_at,
        "version": "2026.03",
        "reliability": "high",
        "crossCheck": cross,
        "sourceType": source_type,
        "url": f"https://example.com/{name}",
    }


def research_maker_model(sig: str) -> dict:
    return {
        "MakerOutput": {
            "DecisionQuestion": "如何在预算内放大周年庆声量并提升收益？",
            "DecisionFrame": {
                "audience": "核心玩家+回流玩家",
                "constraints": "预算1000w，90天窗口",
            },
            "Alternatives": [
                "电竞联动主轴",
                "明星跨界主轴",
            ],
            "EvidenceTable": [
                {"claim": "赛事联动可放大讨论度", "claimType": "evidence"},
                {"claim": "跨界可触达泛用户", "claimType": "inference"},
            ],
            "Counterargument": "跨界投放成本高，可能稀释核心用户心智。",
            "Unknowns": ["平台算法波动", "竞品突发活动"],
            "Confidence": "medium",
            "Recommendation": "先电竞后跨界，分阶段推进。",
        },
        "SkillPlan": [
            {
                "name": "market-research",
                "role": "maker",
                "relevance_reason": "需要验证市场与竞品态势",
                "impact_if_used": "提高证据质量",
                "not_used_reason": "",
            }
        ],
        "SkillsUsed": [
            {
                "name": "market-research",
                "role": "maker",
                "relevance_reason": "收集和交叉验证信息",
                "impact_if_used": "形成可追溯结论",
                "not_used_reason": "",
            }
        ],
        "EvidenceIndex": [
            source("r1", source_type="primary", cross="passed"),
            source("r2", source_type="secondary", cross="passed"),
            source("r3", source_type="secondary", cross="pending"),
        ],
        "ResidualRisks": ["预算挤压导致执行打折"],
        "NextActions": ["进入内容制作小队"],
        "FreshnessAudit": {
            "asOfDate": "2026-03-28",
            "historicalBaseline": "2024-2025",
            "versionBaseline": "campaign-v1",
            "networkStatus": "online",
            "sources": [
                source("r1", source_type="primary", cross="passed"),
                source("r2", source_type="secondary", cross="passed"),
                source("r3", source_type="secondary", cross="pending"),
            ],
        },
        "HistoryVersionFusion": {
            "latestSituation": "近期平台流量侧重短视频",
            "historyTrajectory": "历年节点活动以赛事联动为主",
            "versionDelta": "从单平台到多平台投放",
            "realityMapping": "预算与组织能力限制并行推进",
        },
        "HandoffSummary": "研究结论可供内容小队直接转化",
        "ExecutionMode": cli.DEFAULT_EXECUTION_MODE,
        "ExecutionAttestation": {
            "mode": cli.DEFAULT_EXECUTION_MODE,
            "cliVersion": cli.SUPERAGENT_VERSION,
            "runSignature": sig,
        },
    }


def content_maker_model(sig: str, subtype: str = "video_script") -> dict:
    return {
        "MakerOutput": {
            "ContentBrief": {
                "platform": "B站",
                "audience": "LOL核心玩家",
                "goal": "提升讨论与转化",
            },
            "AngleOptions": [
                "十五年情怀线",
                "赛事高光线",
                "玩家共创线",
            ],
            "BeatSheet": "开场钩子->情怀铺垫->活动机制->福利收束",
            "Hooks": ["15年，谁还记得第一次五杀？", "从S赛到峡谷，我们一直在", "这次周年庆，轮到你上场"],
            "Draft": "完整脚本正文",
            "CTA": "立即预约周年活动并领取福利",
            "ClaimLedger": [
                {"claim": "赛事联动提升声量", "tag": "evidence"},
                {"claim": "明星联动扩大破圈", "tag": "inference"},
            ],
            "PublishPackage": {
                "CTA": "预约活动",
                "Headline": "英雄联盟国服15周年庆",
                "Subheadline": "一起见证峡谷十五年",
                "ProofBlock": "历年活动数据摘要",
                "ObjectionHandling": "预算分配与ROI解释",
                "CTAHierarchy": "预约>分享>转化",
            },
            "ContentSubtype": subtype,
        },
        "SkillPlan": [
            {
                "name": "script-structuring",
                "role": "maker",
                "relevance_reason": "需要快速形成可拍摄脚本",
                "impact_if_used": "保证结构与节奏",
                "not_used_reason": "",
            }
        ],
        "SkillsUsed": [
            {
                "name": "script-structuring",
                "role": "maker",
                "relevance_reason": "组织钩子与节奏",
                "impact_if_used": "提升可发布性",
                "not_used_reason": "",
            }
        ],
        "EvidenceIndex": [
            source("c1", source_type="primary", cross="passed"),
            source("c2", source_type="secondary", cross="passed"),
            source("c3", source_type="secondary", cross="pending"),
        ],
        "ResidualRisks": ["平台审核节奏变化"],
        "NextActions": ["联动开发落地页"],
        "FreshnessAudit": {
            "asOfDate": "2026-03-28",
            "historicalBaseline": "2024-2025",
            "versionBaseline": "content-v2",
            "networkStatus": "online",
            "sources": [
                source("c1", source_type="primary", cross="passed"),
                source("c2", source_type="secondary", cross="passed"),
                source("c3", source_type="secondary", cross="pending"),
            ],
        },
        "HistoryVersionFusion": {
            "latestSituation": "短视频平台偏好强钩子开场",
            "historyTrajectory": "往年周年庆高传播内容以UGC共创为主",
            "versionDelta": "脚本从单版本扩展到多平台改写",
            "realityMapping": "需匹配法务审核与制作周期",
        },
        "HandoffSummary": "内容包可直接进入发布排期",
        "ExecutionMode": cli.DEFAULT_EXECUTION_MODE,
        "ExecutionAttestation": {
            "mode": cli.DEFAULT_EXECUTION_MODE,
            "cliVersion": cli.SUPERAGENT_VERSION,
            "runSignature": sig,
        },
    }


def dev_maker_model(sig: str) -> dict:
    return {
        "MakerOutput": {
            "ImplementationPlan": "修复回调重试幂等与超时逻辑",
            "PatchSummary": "修改 payment callback handler 与 retry guard",
            "TestSummary": "新增单测3个，回归测试通过",
            "RegressionRisks": ["高并发下重试风暴"],
        },
        "SkillPlan": [
            {
                "name": "repo-inspection",
                "role": "maker",
                "relevance_reason": "定位真实改动点",
                "impact_if_used": "减少误改",
                "not_used_reason": "",
            }
        ],
        "SkillsUsed": [
            {
                "name": "repo-inspection",
                "role": "maker",
                "relevance_reason": "确认代码上下文",
                "impact_if_used": "补丁更准确",
                "not_used_reason": "",
            }
        ],
        "EvidenceIndex": [source("d1", source_type="primary", cross="passed")],
        "ResidualRisks": ["灰度期间监控抖动"],
        "NextActions": ["上线灰度并观察"],
        "FreshnessAudit": {
            "asOfDate": "2026-03-28",
            "historicalBaseline": "2025Q4",
            "versionBaseline": "service-v12",
            "networkStatus": "online",
            "sources": [source("d1", source_type="primary", cross="passed")],
        },
        "HistoryVersionFusion": {
            "latestSituation": "当前服务v12",
            "historyTrajectory": "v10-v11曾出现同类问题",
            "versionDelta": "本次补丁聚焦重试策略",
            "realityMapping": "需考虑峰值流量",
        },
        "HandoffSummary": "开发改动可交叉评审",
        "ExecutionMode": cli.DEFAULT_EXECUTION_MODE,
        "ExecutionAttestation": {
            "mode": cli.DEFAULT_EXECUTION_MODE,
            "cliVersion": cli.SUPERAGENT_VERSION,
            "runSignature": sig,
        },
    }


def reviewer_model(sig: str, status: str = "approved", required_changes=None, inadequate_skill: bool = False) -> dict:
    if required_changes is None:
        required_changes = []
    return {
        "ReviewVerdict": {
            "status": status,
            "requiredChanges": required_changes,
            "reason": "review-result",
        },
        "SkillUseAssessment": {
            "reviewerVerdict": "inadequate" if inadequate_skill else "adequate",
            "notes": "skill usage checked",
        },
        "SkillsUsed": [
            {
                "name": "quality-review",
                "role": "reviewer",
                "relevance_reason": "评审maker产出完整性",
                "impact_if_used": "发现缺口",
                "not_used_reason": "",
            }
        ],
        "QCRecord": {"gate": "reviewer-gate", "passed": status == "approved"},
        "HandoffSummary": "review done",
        "ExecutionMode": cli.DEFAULT_EXECUTION_MODE,
        "ExecutionAttestation": {
            "mode": cli.DEFAULT_EXECUTION_MODE,
            "cliVersion": cli.SUPERAGENT_VERSION,
            "runSignature": sig,
        },
    }


def parsed_payload(model_obj: dict, run_id: str = "run-x", session_id: str = "sid-x", session_key: str = "") -> dict:
    payload = {
        "openclaw": {"runId": run_id},
        "modelJson": model_obj,
        "sessionId": session_id,
        "rawTranscript": "{}",
    }
    if session_key:
        payload["acpSession"] = {"sessionKey": session_key, "clientSessionId": session_id}
        payload["acpTranscriptDigest"] = "sha256:abc123:len=10"
    return payload


class SuperAgentCliV3Tests(unittest.TestCase):
    def test_resolve_final_blocking_reason_prefers_runtime_timeout(self):
        reason = cli.resolve_final_blocking_reason(
            quality_gate_passed=False,
            current_reason="source_unreachable",
            last_runtime_reason="agent_timeout",
        )
        self.assertEqual(reason, "agent_timeout")

    def test_resolve_final_blocking_reason_fallbacks(self):
        reason = cli.resolve_final_blocking_reason(
            quality_gate_passed=False,
            current_reason="quality_gate_failed",
            last_runtime_reason="source_unreachable",
        )
        self.assertEqual(reason, "source_unreachable")
        reason2 = cli.resolve_final_blocking_reason(
            quality_gate_passed=False,
            current_reason="",
            last_runtime_reason="",
        )
        self.assertEqual(reason2, "quality_gate_failed")
        reason3 = cli.resolve_final_blocking_reason(
            quality_gate_passed=True,
            current_reason="agent_timeout",
            last_runtime_reason="agent_timeout",
        )
        self.assertEqual(reason3, "")

    def test_validate_mission_contract_missing(self):
        errors = cli.validate_mission_contract({"Mission": "x"})
        self.assertIn("Missing required key: Context", errors)

    def test_task_profile_and_squad_plan_routing(self):
        pure_content = mission_payload("写一版周年庆视频脚本并输出发布包")
        pure_research = mission_payload("做竞品定价与用户分层调研报告")
        pure_dev = mission_payload("修复支付回调 bug 并补测试")
        research_content = mission_payload("做市场调研并产出视频脚本")
        dev_content = mission_payload("修复支付回调并写发布文案")
        tri = mission_payload("修复接口，做市场调研，并产出视频脚本")

        profile_content = cli.classify_task_profile(pure_content)
        profile_research = cli.classify_task_profile(pure_research)
        profile_dev = cli.classify_task_profile(pure_dev)
        profile_rc = cli.classify_task_profile(research_content)
        profile_dc = cli.classify_task_profile(dev_content)
        profile_tri = cli.classify_task_profile(tri)

        self.assertEqual(profile_content["domains"], ["content"])
        self.assertEqual(profile_research["domains"], ["research"])
        self.assertEqual(profile_dev["domains"], ["development"])
        self.assertEqual(profile_content["contentSubtype"], "video_script")

        plan_rc = cli.build_squad_plan(profile_rc)
        plan_dc = cli.build_squad_plan(profile_dc)
        plan_tri = cli.build_squad_plan(profile_tri)

        rc_names = [s["name"] for s in plan_rc["squads"]]
        dc_names = [s["name"] for s in plan_dc["squads"]]
        tri_names = [s["name"] for s in plan_tri["squads"]]

        self.assertEqual(rc_names, ["research", "content"])
        self.assertEqual(dc_names, ["development", "content"])
        self.assertEqual(tri_names, ["development", "research", "content"])

        rc_content = [s for s in plan_rc["squads"] if s["name"] == "content"][0]
        dc_content = [s for s in plan_dc["squads"] if s["name"] == "content"][0]
        tri_content = [s for s in plan_tri["squads"] if s["name"] == "content"][0]

        self.assertEqual(rc_content["dependsOn"], ["research"])
        self.assertEqual(dc_content["dependsOn"], ["development"])
        self.assertEqual(sorted(tri_content["dependsOn"]), ["development", "research"])

    def test_acp_routing_and_session_key(self):
        dev_profile = cli.classify_task_profile(mission_payload("修复支付回调 bug"))
        research_profile = cli.classify_task_profile(mission_payload("做市场调研报告"))
        mixed_non_dev_profile = cli.classify_task_profile(mission_payload("做市场调研并写视频脚本"))

        dev_plan = cli.build_squad_plan(dev_profile)
        research_plan = cli.build_squad_plan(research_profile)
        mixed_non_dev_plan = cli.build_squad_plan(mixed_non_dev_profile)

        self.assertEqual(cli.derive_execution_path(dev_plan), "acp")
        self.assertEqual(cli.derive_execution_path(research_plan), "agent")
        self.assertEqual(cli.derive_execution_path(mixed_non_dev_plan), "agent")

        k1 = cli.derive_acp_session_key("run-a", "dev-maker")
        k2 = cli.derive_acp_session_key("run-a", "dev-reviewer")
        self.assertIn("run-a", k1)
        self.assertIn("dev-maker", k1)
        self.assertIn("run-a", k2)
        self.assertIn("dev-reviewer", k2)
        self.assertNotEqual(k1, k2)

    def test_parse_openclaw_agent_output_timeout_payload(self):
        payload = {
            "runId": "run-timeout",
            "status": "ok",
            "result": {
                "payloads": [
                    {
                        "text": "Request timed out before a response was generated. Please try again.",
                        "mediaUrl": None,
                    }
                ],
                "meta": {"agentMeta": {"sessionId": "sid-timeout"}},
            },
        }
        with self.assertRaises(ValueError) as ctx:
            cli.parse_openclaw_agent_output(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(str(ctx.exception), "payload_timeout")

    def test_effective_role_subprocess_timeout(self):
        self.assertEqual(cli.effective_role_subprocess_timeout(1), 15)
        self.assertEqual(cli.effective_role_subprocess_timeout(8), 15)
        self.assertEqual(cli.effective_role_subprocess_timeout(20), 25)

    def test_run_via_agent_uses_effective_timeout(self):
        payload = {
            "runId": "run-ok",
            "status": "ok",
            "result": {
                "payloads": [{"text": "{\"ok\":true}", "mediaUrl": None}],
                "meta": {"agentMeta": {"sessionId": "sid-ok"}},
            },
        }
        completed = cli.subprocess.CompletedProcess(
            args=["openclaw"],
            returncode=0,
            stdout=json.dumps(payload, ensure_ascii=False),
            stderr="",
        )
        with mock.patch("superagent_cli._run_subprocess", return_value=completed) as mocked_subprocess:
            ok, parsed, err = cli.run_via_agent(
                agent_id="main",
                prompt="json only",
                timeout=8,
                thinking="high",
                session_id="sid-1",
            )
        self.assertTrue(ok)
        self.assertEqual(err, "")
        self.assertTrue(isinstance(parsed.get("modelJson"), dict))
        self.assertEqual(mocked_subprocess.call_args.kwargs.get("timeout"), 15)

    def test_run_via_agent_subprocess_timeout_returns_agent_timeout(self):
        with mock.patch("superagent_cli._run_subprocess", side_effect=subprocess.TimeoutExpired(cmd=["openclaw"], timeout=15)):
            ok, parsed, err = cli.run_via_agent(
                agent_id="main",
                prompt="json only",
                timeout=8,
                thinking="high",
                session_id="sid-1",
            )
        self.assertFalse(ok)
        self.assertEqual(parsed, {})
        self.assertIn("agent_timeout:", err)

    def test_run_sessions_cleanup_handles_runtime_error(self):
        with mock.patch("superagent_cli._run_subprocess", side_effect=FileNotFoundError("openclaw not found")):
            result = cli.run_sessions_cleanup(agent_id="main")
        self.assertFalse(result["ok"])
        self.assertIn("openclaw sessions cleanup --agent main", result["command"])
        self.assertIn("not found", result["error"])

    def test_run_role_execution_retries_once_on_retryable_error(self):
        with mock.patch(
            "superagent_cli.run_via_agent",
            side_effect=[
                (False, {"rawTranscript": "timeout"}, "agent_timeout: response timed out before valid JSON payload"),
                (
                    True,
                    parsed_payload(
                        reviewer_model("sig", status="approved"),
                        run_id="retry-run",
                        session_id="retry-sid",
                    ),
                    "",
                ),
            ],
        ) as mocked_agent:
            ok, parsed, err, path = cli.run_role_execution(
                role_key="research-reviewer",
                requires_acp=False,
                run_id="run-retry",
                agent_id="main",
                prompt="only json",
                timeout=30,
                thinking="high",
                session_id="",
                reset_session=True,
            )

        self.assertTrue(ok)
        self.assertEqual(err, "")
        self.assertEqual(path, "agent")
        self.assertEqual(mocked_agent.call_count, 2)
        self.assertTrue(isinstance(parsed.get("modelJson"), dict))
        first_call = mocked_agent.call_args_list[0].kwargs
        self.assertEqual(first_call.get("session_id"), "superagent:agent:run-retry:a1:research-reviewer")

    def test_run_role_execution_caps_timeout_by_subagent_idle_timeout(self):
        with mock.patch(
            "superagent_cli.run_via_agent",
            return_value=(
                True,
                parsed_payload(
                    reviewer_model("sig", status="approved"),
                    run_id="cap-run",
                    session_id="cap-sid",
                ),
                "",
            ),
        ) as mocked_agent:
            ok, parsed, err, path = cli.run_role_execution(
                role_key="research-reviewer",
                requires_acp=False,
                run_id="run-cap",
                agent_id="main",
                prompt="only json",
                timeout=90,
                thinking="high",
                session_id="",
                reset_session=True,
                subagent_idle_timeout=12,
            )
        self.assertTrue(ok)
        self.assertEqual(err, "")
        self.assertEqual(path, "agent")
        first_call = mocked_agent.call_args_list[0].kwargs
        self.assertEqual(first_call.get("timeout"), 12)
        self.assertTrue(isinstance(parsed.get("modelJson"), dict))

    def test_run_role_execution_retries_on_runtime_lock_error(self):
        with mock.patch(
            "superagent_cli.run_via_agent",
            side_effect=[
                (False, {}, "agent_runtime_error: session file locked (timeout 10000ms)"),
                (
                    True,
                    parsed_payload(
                        reviewer_model("sig", status="approved"),
                        run_id="retry-runtime",
                        session_id="retry-runtime-sid",
                    ),
                    "",
                ),
            ],
        ) as mocked_agent:
            ok, parsed, err, path = cli.run_role_execution(
                role_key="content-reviewer",
                requires_acp=False,
                run_id="run-lock",
                agent_id="main",
                prompt="only json",
                timeout=30,
                thinking="high",
                session_id="",
                reset_session=True,
            )
        self.assertTrue(ok)
        self.assertEqual(err, "")
        self.assertEqual(path, "agent")
        self.assertEqual(mocked_agent.call_count, 2)
        first_call = mocked_agent.call_args_list[0].kwargs
        self.assertEqual(first_call.get("session_id"), "superagent:agent:run-lock:a1:content-reviewer")
        self.assertTrue(isinstance(parsed.get("modelJson"), dict))

    def test_run_squad_cycle_reviewer_approve_first_pass(self):
        sig = "sig-1"
        mission = mission_payload("做市场调研")
        profile = cli.classify_task_profile(mission)
        squad = {
            "name": "research",
            "makerKey": "research-maker",
            "reviewerKey": "research-reviewer",
            "requiresACP": False,
            "dependsOn": [],
        }

        with mock.patch(
            "superagent_cli.run_via_agent",
            side_effect=[
                (True, parsed_payload(research_maker_model(sig), run_id="a1"), ""),
                (True, parsed_payload(reviewer_model(sig, status="approved"), run_id="a2"), ""),
            ],
        ):
            packet, failures, blocking = cli.run_squad_cycle(
                squad_assignment=squad,
                mission=mission,
                task_profile=profile,
                freshness_policy=cli.derive_freshness_policy(mission, profile),
                execution_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": sig},
                run_id="run-1",
                agent_id="main",
                timeout=30,
                base_thinking="high",
                session_id="",
                attempt_no=1,
                failed_checks=[],
            )

        self.assertEqual(packet["status"], "approved")
        self.assertFalse(failures)
        self.assertEqual(blocking, "")

    def test_run_squad_cycle_rework_then_approve(self):
        sig = "sig-2"
        mission = mission_payload("做市场调研")
        profile = cli.classify_task_profile(mission)
        squad = {
            "name": "research",
            "makerKey": "research-maker",
            "reviewerKey": "research-reviewer",
            "requiresACP": False,
            "dependsOn": [],
        }

        with mock.patch(
            "superagent_cli.run_via_agent",
            side_effect=[
                (True, parsed_payload(research_maker_model(sig), run_id="b1"), ""),
                (True, parsed_payload(reviewer_model(sig, status="rejected_with_required_changes", required_changes=["补充反证"]), run_id="b2"), ""),
                (True, parsed_payload(research_maker_model(sig), run_id="b3"), ""),
                (True, parsed_payload(reviewer_model(sig, status="approved"), run_id="b4"), ""),
            ],
        ):
            packet, failures, _ = cli.run_squad_cycle(
                squad_assignment=squad,
                mission=mission,
                task_profile=profile,
                freshness_policy=cli.derive_freshness_policy(mission, profile),
                execution_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": sig},
                run_id="run-2",
                agent_id="main",
                timeout=30,
                base_thinking="high",
                session_id="",
                attempt_no=1,
                failed_checks=[],
            )

        self.assertEqual(packet["status"], "approved")
        self.assertFalse(failures)

    def test_run_squad_cycle_reject_twice_escalate(self):
        sig = "sig-3"
        mission = mission_payload("做市场调研")
        profile = cli.classify_task_profile(mission)
        squad = {
            "name": "research",
            "makerKey": "research-maker",
            "reviewerKey": "research-reviewer",
            "requiresACP": False,
            "dependsOn": [],
        }

        with mock.patch(
            "superagent_cli.run_via_agent",
            side_effect=[
                (True, parsed_payload(research_maker_model(sig), run_id="c1"), ""),
                (True, parsed_payload(reviewer_model(sig, status="rejected_with_required_changes", required_changes=["补充替代方案"]), run_id="c2"), ""),
                (True, parsed_payload(research_maker_model(sig), run_id="c3"), ""),
                (True, parsed_payload(reviewer_model(sig, status="rejected_with_required_changes", required_changes=["仍不充分"]), run_id="c4"), ""),
            ],
        ):
            packet, failures, _ = cli.run_squad_cycle(
                squad_assignment=squad,
                mission=mission,
                task_profile=profile,
                freshness_policy=cli.derive_freshness_policy(mission, profile),
                execution_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": sig},
                run_id="run-3",
                agent_id="main",
                timeout=30,
                base_thinking="high",
                session_id="",
                attempt_no=1,
                failed_checks=[],
            )

        self.assertEqual(packet["status"], "escalate_to_main")
        self.assertTrue(failures)

    def test_research_gate_missing_required_fields(self):
        packet = {
            "makerOutput": {
                "DecisionQuestion": "Q",
                "Alternatives": ["only-one"],
                "EvidenceTable": [{"claim": "x", "claimType": "evidence"}],
                "Counterargument": "",
                "Unknowns": [],
                "Confidence": "",
            }
        }
        checks = cli.validate_research_packet(packet)
        mapping = {c["name"]: c["passed"] for c in checks}
        self.assertFalse(mapping["ResearchGate.Alternatives"])
        self.assertFalse(mapping["ResearchGate.Counterargument"])
        self.assertFalse(mapping["ResearchGate.Unknowns"])

    def test_content_gate_missing_required_fields_and_subtype(self):
        packet = {
            "makerOutput": {
                "ContentBrief": {},
                "AngleOptions": ["a"],
                "Outline": "",
                "ClaimLedger": [],
                "CTA": "",
                "PublishPackage": {},
                "Hooks": ["h1"],
                "BeatSheet": "",
            }
        }
        checks = cli.validate_content_packet(packet, "video_script")
        mapping = {c["name"]: c["passed"] for c in checks}
        self.assertFalse(mapping["ContentGate.ContentBrief"])
        self.assertFalse(mapping["ContentGate.AngleOptions"])
        self.assertFalse(mapping["ContentGate.ClaimLedger"])
        self.assertFalse(mapping["ContentGate.Subtype.video_script.hooks"])

        landing_checks = cli.validate_content_packet(packet, "landing_page")
        landing_map = {c["name"]: c["passed"] for c in landing_checks}
        self.assertFalse(landing_map["ContentGate.Subtype.landing_page.headline"])

    def test_development_gate_missing_test_summary_fails(self):
        run_id = "run-dev"
        packet = {
            "makerKey": "dev-maker",
            "reviewerKey": "dev-reviewer",
            "executionPath": "acp",
            "acpSession": {
                "maker": {"sessionKey": f"superagent:acp:{run_id}:dev-maker"},
                "reviewer": {"sessionKey": f"superagent:acp:{run_id}:dev-reviewer"},
            },
            "makerOutput": {
                "ImplementationPlan": "plan",
                "PatchSummary": "patch",
                "TestSummary": "",
                "RegressionRisks": ["risk"],
            },
            "reviewVerdict": {"status": "approved"},
        }
        checks = cli.validate_development_packet(packet, run_id, requires_acp=True)
        mapping = {c["name"]: c["passed"] for c in checks}
        self.assertFalse(mapping["DevelopmentGate.TestSummary"])

    def test_skill_usage_checks(self):
        pass_packet = {
            "skillsUsed": [
                {
                    "name": "writing",
                    "role": "maker",
                    "relevance_reason": "提高文案质量",
                    "impact_if_used": "结构更完整",
                    "not_used_reason": "",
                }
            ],
            "skillUseAssessment": {"reviewerVerdict": "adequate"},
        }
        self.assertTrue(cli.assess_relevant_skill_use(pass_packet)["passed"])

        justified_skip_packet = {
            "skillsUsed": [
                {
                    "name": "market-research",
                    "role": "maker",
                    "relevance_reason": "任务不需要外部研究",
                    "impact_if_used": "",
                    "not_used_reason": "no_material_skill_available",
                }
            ],
            "skillUseAssessment": {"reviewerVerdict": "adequate"},
        }
        self.assertTrue(cli.assess_relevant_skill_use(justified_skip_packet)["passed"])

        fail_packet = {
            "skillsUsed": [
                {
                    "name": "writing",
                    "role": "maker",
                    "relevance_reason": "",
                    "impact_if_used": "",
                    "not_used_reason": "",
                }
            ],
            "skillUseAssessment": {"reviewerVerdict": "inadequate"},
        }
        self.assertFalse(cli.assess_relevant_skill_use(fail_packet)["passed"])

    def test_heartbeat_checks_fail_when_log_missing(self):
        plan = {
            "squads": [
                {
                    "name": "research",
                    "makerKey": "research-maker",
                    "reviewerKey": "research-reviewer",
                    "requiresACP": False,
                    "dependsOn": [],
                }
            ]
        }
        result = cli.evaluate_heartbeat_checks([], plan, max_idle_seconds=180)
        self.assertFalse(result["passed"])
        self.assertTrue(any(item["name"] == "HeartbeatLogExists" and not item["passed"] for item in result["checks"]))

    def test_heartbeat_checks_pass_with_main_and_squad_activity(self):
        plan = {
            "squads": [
                {
                    "name": "research",
                    "makerKey": "research-maker",
                    "reviewerKey": "research-reviewer",
                    "requiresACP": False,
                    "dependsOn": [],
                }
            ]
        }
        heartbeat = []
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="Intake", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="Clarify", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="BuildTaskProfile", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="BuildSquadPlan", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="RunSquads", status="attempt_started")
        cli.emit_heartbeat(heartbeat, actor="research-maker", scope="squad", squad="research", role="maker", phase="MakerDraft", status="completed")
        cli.emit_heartbeat(heartbeat, actor="research-reviewer", scope="squad", squad="research", role="reviewer", phase="ReviewerGate", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="FinalGate", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="Report", status="completed")
        result = cli.evaluate_heartbeat_checks(heartbeat, plan, max_idle_seconds=180)
        self.assertTrue(result["passed"])

    def test_progress_tracker_percent_and_sentence(self):
        plan = {
            "squads": [
                {
                    "name": "research",
                    "makerKey": "research-maker",
                    "reviewerKey": "research-reviewer",
                    "requiresACP": False,
                    "dependsOn": [],
                },
                {
                    "name": "content",
                    "makerKey": "content-maker",
                    "reviewerKey": "content-reviewer",
                    "requiresACP": False,
                    "dependsOn": ["research"],
                },
            ]
        }
        tracker = cli.ProgressTracker(plan)
        tracker.observe_heartbeat({"at": "2026-03-30T00:00:00+00:00", "actor": "main", "scope": "main", "phase": "Intake", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""})
        tracker.observe_heartbeat({"at": "2026-03-30T00:00:01+00:00", "actor": "main", "scope": "main", "phase": "Clarify", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""})
        tracker.observe_heartbeat({"at": "2026-03-30T00:00:02+00:00", "actor": "research-reviewer", "scope": "squad", "phase": "GroupVerdict", "status": "approved", "attemptNo": 1, "squad": "research", "role": "reviewer", "details": ""})

        snapshot = tracker.snapshot(at="2026-03-30T00:00:03+00:00")
        self.assertEqual(snapshot["percent"], 33)
        self.assertEqual(snapshot["completed"], "research小队通过评审")
        sentence = cli.format_progress_sentence(snapshot["percent"], snapshot["completed"], snapshot["inProgress"])
        self.assertTrue(sentence.startswith("项目进展百分之33，已完成research小队通过评审，正在做"))

    def test_progress_cadence_and_truthfulness_checks(self):
        plan = {
            "squads": [
                {
                    "name": "research",
                    "makerKey": "research-maker",
                    "reviewerKey": "research-reviewer",
                    "requiresACP": False,
                    "dependsOn": [],
                }
            ]
        }
        base = dt.datetime(2026, 3, 30, 0, 0, tzinfo=dt.timezone.utc)
        heartbeat = [
            {"at": (base + dt.timedelta(seconds=0)).isoformat(), "actor": "main", "scope": "main", "phase": "Intake", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=1)).isoformat(), "actor": "main", "scope": "main", "phase": "Clarify", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=2)).isoformat(), "actor": "main", "scope": "main", "phase": "BuildTaskProfile", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=3)).isoformat(), "actor": "main", "scope": "main", "phase": "BuildSquadPlan", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=30)).isoformat(), "actor": "main", "scope": "main", "phase": "RunSquads", "status": "attempt_started", "attemptNo": 1, "squad": "", "role": "", "details": "Initial"},
            {"at": (base + dt.timedelta(seconds=90)).isoformat(), "actor": "research-reviewer", "scope": "squad", "phase": "GroupVerdict", "status": "approved", "attemptNo": 1, "squad": "research", "role": "reviewer", "details": ""},
            {"at": (base + dt.timedelta(seconds=100)).isoformat(), "actor": "main", "scope": "main", "phase": "CrossSquadMerge", "status": "completed", "attemptNo": 1, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=110)).isoformat(), "actor": "main", "scope": "main", "phase": "FinalGate", "status": "completed", "attemptNo": 1, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=120)).isoformat(), "actor": "main", "scope": "main", "phase": "Report", "status": "completed", "attemptNo": 1, "squad": "", "role": "", "details": ""},
        ]

        def make_report(offset: int, source: str) -> dict:
            report_time = base + dt.timedelta(seconds=offset)
            snapshot = cli.build_progress_snapshot_at(heartbeat, plan, report_time)
            return {
                "at": report_time.isoformat(),
                "percent": snapshot["percent"],
                "completed": snapshot["completed"],
                "inProgress": snapshot["inProgress"],
                "sentence": cli.format_progress_sentence(snapshot["percent"], snapshot["completed"], snapshot["inProgress"]),
                "source": source,
                "heartbeatEventCount": snapshot["heartbeatEventCount"],
                "attemptNo": snapshot["attemptNo"],
            }

        reports_ok = [
            make_report(0, "startup"),
            make_report(300, "timer"),
            make_report(600, "final"),
        ]
        result_ok = cli.evaluate_progress_checks(
            progress_reports=reports_ok,
            heartbeat_log=heartbeat,
            squad_plan=plan,
            interval_seconds=300,
            allowed_drift_seconds=5,
            require_final_report=True,
        )
        self.assertTrue(result_ok["passed"])

        reports_bad_gap = [make_report(0, "startup"), make_report(306, "timer"), make_report(600, "final")]
        result_bad_gap = cli.evaluate_progress_checks(
            progress_reports=reports_bad_gap,
            heartbeat_log=heartbeat,
            squad_plan=plan,
            interval_seconds=300,
            allowed_drift_seconds=5,
            require_final_report=True,
        )
        self.assertFalse(result_bad_gap["passed"])
        self.assertFalse(next(item["passed"] for item in result_bad_gap["checks"] if item["name"] == "ProgressCadence"))

        reports_bad_truth = list(reports_ok)
        reports_bad_truth[1] = dict(reports_bad_truth[1])
        reports_bad_truth[1]["percent"] = reports_bad_truth[1]["percent"] + 1
        result_bad_truth = cli.evaluate_progress_checks(
            progress_reports=reports_bad_truth,
            heartbeat_log=heartbeat,
            squad_plan=plan,
            interval_seconds=300,
            allowed_drift_seconds=5,
            require_final_report=True,
        )
        self.assertFalse(result_bad_truth["passed"])
        self.assertFalse(next(item["passed"] for item in result_bad_truth["checks"] if item["name"] == "ProgressTruthfulness"))

    def test_artifact_contains_v3_fields(self):
        mission = mission_payload("做市场调研并产出视频脚本")
        profile = cli.classify_task_profile(mission)
        plan = cli.build_squad_plan(profile)

        packet_research = {
            "squad": "research",
            "makerKey": "research-maker",
            "reviewerKey": "research-reviewer",
            "executionPath": "agent",
            "status": "approved",
            "makerOutput": research_maker_model("sig")["MakerOutput"],
            "reviewVerdict": {"status": "approved"},
            "skillsUsed": reviewer_model("sig")["SkillsUsed"] + research_maker_model("sig")["SkillsUsed"],
            "skillUseAssessment": {"reviewerVerdict": "adequate"},
            "evidenceIndex": research_maker_model("sig")["EvidenceIndex"],
            "residualRisks": ["risk-r"],
            "nextActions": ["to-content"],
            "freshnessAudit": research_maker_model("sig")["FreshnessAudit"],
            "historyVersionFusion": research_maker_model("sig")["HistoryVersionFusion"],
            "acpSession": {"maker": {}, "reviewer": {}},
        }
        packet_content = {
            "squad": "content",
            "makerKey": "content-maker",
            "reviewerKey": "content-reviewer",
            "executionPath": "agent",
            "status": "approved",
            "makerOutput": content_maker_model("sig")["MakerOutput"],
            "reviewVerdict": {"status": "approved"},
            "skillsUsed": reviewer_model("sig")["SkillsUsed"] + content_maker_model("sig")["SkillsUsed"],
            "skillUseAssessment": {"reviewerVerdict": "adequate"},
            "evidenceIndex": content_maker_model("sig")["EvidenceIndex"],
            "residualRisks": ["risk-c"],
            "nextActions": ["publish"],
            "freshnessAudit": content_maker_model("sig")["FreshnessAudit"],
            "historyVersionFusion": content_maker_model("sig")["HistoryVersionFusion"],
            "acpSession": {"maker": {}, "reviewer": {}},
        }

        artifact = cli.build_run_artifact(
            mission=mission,
            task_profile=profile,
            squad_plan=plan,
            group_packets=[packet_research, packet_content],
            agent_id="main",
            run_id="run-artifact",
            started_at="2026-03-28T00:00:00+00:00",
            freshness_policy=cli.derive_freshness_policy(mission, profile),
            execution_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": "sig"},
            returned_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": "sig"},
            attempts=[],
            blocking_reason_hint="",
            progress_reports=[
                {
                    "at": "2026-03-28T00:00:00+00:00",
                    "percent": 0,
                    "completed": "无",
                    "inProgress": "等待下一步",
                    "sentence": "项目进展百分之0，已完成无，正在做等待下一步。",
                    "source": "startup",
                    "heartbeatEventCount": 0,
                    "attemptNo": 0,
                }
            ],
            progress_require_final_report=False,
        )

        self.assertIn("taskProfile", artifact)
        self.assertIn("squadPlan", artifact)
        self.assertIn("groupPackets", artifact)
        self.assertIn("taskSpecificScores", artifact)
        self.assertIn("gateSummary", artifact)
        self.assertIn("skillUseSummary", artifact)
        self.assertIn("heartbeatLog", artifact)
        self.assertIn("heartbeatSummary", artifact)
        self.assertIn("progressReports", artifact)
        self.assertIn("progressSummary", artifact)
        self.assertIn("sessionCleanup", artifact)
        self.assertIn("heartbeatConfig", artifact)
        self.assertIn("subagentIdleTimeoutSeconds", artifact["heartbeatConfig"])

    def test_progress_hard_fail_sets_blocking_reason(self):
        mission = mission_payload("做市场调研")
        profile = cli.classify_task_profile(mission)
        plan = cli.build_squad_plan(profile)
        packet_research = {
            "squad": "research",
            "makerKey": "research-maker",
            "reviewerKey": "research-reviewer",
            "executionPath": "agent",
            "status": "approved",
            "makerOutput": research_maker_model("sig")["MakerOutput"],
            "reviewVerdict": {"status": "approved"},
            "skillsUsed": reviewer_model("sig")["SkillsUsed"] + research_maker_model("sig")["SkillsUsed"],
            "skillUseAssessment": {"reviewerVerdict": "adequate"},
            "evidenceIndex": research_maker_model("sig")["EvidenceIndex"],
            "residualRisks": ["risk-r"],
            "nextActions": ["done"],
            "freshnessAudit": research_maker_model("sig")["FreshnessAudit"],
            "historyVersionFusion": research_maker_model("sig")["HistoryVersionFusion"],
            "acpSession": {"maker": {}, "reviewer": {}},
        }
        heartbeat = []
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="Intake", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="Clarify", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="BuildTaskProfile", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="BuildSquadPlan", status="completed")
        cli.emit_heartbeat(heartbeat, actor="research-maker", scope="squad", squad="research", role="maker", phase="MakerDraft", status="completed")
        cli.emit_heartbeat(heartbeat, actor="research-reviewer", scope="squad", squad="research", role="reviewer", phase="ReviewerGate", status="completed")
        cli.emit_heartbeat(heartbeat, actor="research-reviewer", scope="squad", squad="research", role="reviewer", phase="GroupVerdict", status="approved")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="CrossSquadMerge", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="FinalGate", status="completed")
        cli.emit_heartbeat(heartbeat, actor="main", scope="main", phase="Report", status="completed")

        artifact = cli.build_run_artifact(
            mission=mission,
            task_profile=profile,
            squad_plan=plan,
            group_packets=[packet_research],
            agent_id="main",
            run_id="run-progress-fail",
            started_at="2026-03-28T00:00:00+00:00",
            freshness_policy=cli.derive_freshness_policy(mission, profile),
            execution_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": "sig"},
            returned_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": "sig"},
            attempts=[],
            blocking_reason_hint="",
            heartbeat_log=heartbeat,
            progress_reports=[],
            progress_require_final_report=True,
        )
        self.assertFalse(artifact["qualityGatePassed"])
        self.assertEqual(artifact["blockingReason"], "progress_reporting_failed")

    def test_session_cleanup_hard_fail_sets_blocking_reason(self):
        mission = mission_payload("做市场调研")
        profile = cli.classify_task_profile(mission)
        plan = cli.build_squad_plan(profile)
        packet_research = {
            "squad": "research",
            "makerKey": "research-maker",
            "reviewerKey": "research-reviewer",
            "executionPath": "agent",
            "status": "approved",
            "makerOutput": research_maker_model("sig")["MakerOutput"],
            "reviewVerdict": {"status": "approved"},
            "skillsUsed": reviewer_model("sig")["SkillsUsed"] + research_maker_model("sig")["SkillsUsed"],
            "skillUseAssessment": {"reviewerVerdict": "adequate"},
            "evidenceIndex": research_maker_model("sig")["EvidenceIndex"],
            "residualRisks": ["risk-r"],
            "nextActions": ["done"],
            "freshnessAudit": research_maker_model("sig")["FreshnessAudit"],
            "historyVersionFusion": research_maker_model("sig")["HistoryVersionFusion"],
            "acpSession": {"maker": {}, "reviewer": {}},
        }

        base = dt.datetime(2026, 3, 30, 0, 0, tzinfo=dt.timezone.utc)
        heartbeat = [
            {"at": (base + dt.timedelta(seconds=0)).isoformat(), "actor": "main", "scope": "main", "phase": "Intake", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=1)).isoformat(), "actor": "main", "scope": "main", "phase": "Clarify", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=2)).isoformat(), "actor": "main", "scope": "main", "phase": "BuildTaskProfile", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=3)).isoformat(), "actor": "main", "scope": "main", "phase": "BuildSquadPlan", "status": "completed", "attemptNo": 0, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=30)).isoformat(), "actor": "main", "scope": "main", "phase": "RunSquads", "status": "attempt_started", "attemptNo": 1, "squad": "", "role": "", "details": "Initial"},
            {"at": (base + dt.timedelta(seconds=60)).isoformat(), "actor": "research-maker", "scope": "squad", "phase": "MakerDraft", "status": "completed", "attemptNo": 1, "squad": "research", "role": "maker", "details": ""},
            {"at": (base + dt.timedelta(seconds=90)).isoformat(), "actor": "research-reviewer", "scope": "squad", "phase": "ReviewerGate", "status": "completed", "attemptNo": 1, "squad": "research", "role": "reviewer", "details": ""},
            {"at": (base + dt.timedelta(seconds=100)).isoformat(), "actor": "research-reviewer", "scope": "squad", "phase": "GroupVerdict", "status": "approved", "attemptNo": 1, "squad": "research", "role": "reviewer", "details": ""},
            {"at": (base + dt.timedelta(seconds=120)).isoformat(), "actor": "main", "scope": "main", "phase": "CrossSquadMerge", "status": "completed", "attemptNo": 1, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=140)).isoformat(), "actor": "main", "scope": "main", "phase": "FinalGate", "status": "completed", "attemptNo": 1, "squad": "", "role": "", "details": ""},
            {"at": (base + dt.timedelta(seconds=160)).isoformat(), "actor": "main", "scope": "main", "phase": "Report", "status": "completed", "attemptNo": 1, "squad": "", "role": "", "details": ""},
        ]

        def make_report(offset: int, source_name: str) -> dict:
            report_time = base + dt.timedelta(seconds=offset)
            snapshot = cli.build_progress_snapshot_at(heartbeat, plan, report_time)
            return {
                "at": report_time.isoformat(),
                "percent": snapshot["percent"],
                "completed": snapshot["completed"],
                "inProgress": snapshot["inProgress"],
                "sentence": cli.format_progress_sentence(snapshot["percent"], snapshot["completed"], snapshot["inProgress"]),
                "source": source_name,
                "heartbeatEventCount": snapshot["heartbeatEventCount"],
                "attemptNo": snapshot["attemptNo"],
            }

        reports = [
            make_report(0, "startup"),
            make_report(300, "timer"),
            make_report(600, "final"),
        ]

        artifact = cli.build_run_artifact(
            mission=mission,
            task_profile=profile,
            squad_plan=plan,
            group_packets=[packet_research],
            agent_id="main",
            run_id="run-session-cleanup-fail",
            started_at="2026-03-30T00:00:00+00:00",
            freshness_policy=cli.derive_freshness_policy(mission, profile),
            execution_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": "sig"},
            returned_attestation={"mode": cli.DEFAULT_EXECUTION_MODE, "cliVersion": cli.SUPERAGENT_VERSION, "runSignature": "sig"},
            attempts=[],
            blocking_reason_hint="",
            heartbeat_log=heartbeat,
            progress_reports=reports,
            progress_require_final_report=True,
            session_cleanup={"ok": False, "command": "openclaw sessions cleanup --agent main", "stderr": "cleanup failed"},
            require_session_cleanup=True,
        )
        self.assertFalse(artifact["qualityGatePassed"])
        self.assertEqual(artifact["blockingReason"], "session_cleanup_failed")
        self.assertFalse(artifact["gateSummary"]["sessionCleanupPassed"])
        session_check = [
            item
            for item in artifact["enforcementChecks"]
            if isinstance(item, dict) and item.get("name") == "SessionCleanup"
        ][0]
        self.assertFalse(session_check["passed"])

    def test_cmd_run_research_plus_content_uses_agent_path_only(self):
        mission = mission_payload("先做市场调研，再产出视频脚本")
        with tempfile.TemporaryDirectory() as tmp:
            mission_path = pathlib.Path(tmp) / "mission.json"
            output_dir = pathlib.Path(tmp) / "out"
            mission_path.write_text(json.dumps(mission, ensure_ascii=False), encoding="utf-8")
            output_dir.mkdir(parents=True, exist_ok=True)

            run_id = "11111111-1111-1111-1111-111111111111"
            sig = "22222222-2222-2222-2222-222222222222"

            args = argparse.Namespace(
                mission=str(mission_path),
                agent="main",
                session_id="",
                timeout=30,
                thinking="xhigh",
                max_attempts=1,
                auto_fix_config=False,
                output=str(output_dir),
            )

            with mock.patch("superagent_cli.preflight_openclaw", return_value=(True, "ok")), mock.patch(
                "superagent_cli.run_via_agent",
                side_effect=[
                    (True, parsed_payload(research_maker_model(sig), run_id="r-maker"), ""),
                    (True, parsed_payload(reviewer_model(sig, status="approved"), run_id="r-review"), ""),
                    (True, parsed_payload(content_maker_model(sig), run_id="c-maker"), ""),
                    (True, parsed_payload(reviewer_model(sig, status="approved"), run_id="c-review"), ""),
                ],
            ) as mock_agent, mock.patch("superagent_cli.run_via_acp") as mock_acp, mock.patch(
                "superagent_cli.run_sessions_cleanup",
                return_value={"ok": True, "command": "openclaw sessions cleanup --agent main", "stdout": "", "stderr": "", "error": ""},
            ), mock.patch(
                "superagent_cli.uuid.uuid4",
                side_effect=[uuidlib.UUID(run_id), uuidlib.UUID(sig)],
            ):
                code = cli.cmd_run(args)

            self.assertEqual(code, cli.EXIT_OK)
            self.assertTrue(mock_agent.called)
            mock_acp.assert_not_called()
            artifact = json.loads((output_dir / f"{run_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(artifact["executionPath"], "agent")
            self.assertIn("progressReports", artifact)
            self.assertIn("progressSummary", artifact)
            self.assertGreaterEqual(len(artifact["progressReports"]), 2)
            self.assertTrue(artifact["progressReports"][0]["sentence"].startswith("项目进展百分之"))

    def test_cmd_run_dev_plus_content_hybrid_and_dev_uses_acp(self):
        mission = mission_payload("修复支付回调并产出视频脚本")
        with tempfile.TemporaryDirectory() as tmp:
            mission_path = pathlib.Path(tmp) / "mission.json"
            output_dir = pathlib.Path(tmp) / "out"
            mission_path.write_text(json.dumps(mission, ensure_ascii=False), encoding="utf-8")
            output_dir.mkdir(parents=True, exist_ok=True)

            run_id = "33333333-3333-3333-3333-333333333333"
            sig = "44444444-4444-4444-4444-444444444444"

            args = argparse.Namespace(
                mission=str(mission_path),
                agent="main",
                session_id="",
                timeout=30,
                thinking="xhigh",
                max_attempts=1,
                auto_fix_config=False,
                output=str(output_dir),
            )

            with mock.patch("superagent_cli.preflight_openclaw", return_value=(True, "ok")), mock.patch(
                "superagent_cli.run_via_acp",
                side_effect=[
                    (
                        True,
                        parsed_payload(
                            dev_maker_model(sig),
                            run_id="d-maker",
                            session_id="acp-dm",
                            session_key=f"superagent:acp:{run_id}:dev-maker",
                        ),
                        "",
                    ),
                    (
                        True,
                        parsed_payload(
                            reviewer_model(sig, status="approved"),
                            run_id="d-review",
                            session_id="acp-dr",
                            session_key=f"superagent:acp:{run_id}:dev-reviewer",
                        ),
                        "",
                    ),
                ],
            ) as mock_acp, mock.patch(
                "superagent_cli.run_via_agent",
                side_effect=[
                    (True, parsed_payload(content_maker_model(sig), run_id="c-maker"), ""),
                    (True, parsed_payload(reviewer_model(sig, status="approved"), run_id="c-review"), ""),
                ],
            ) as mock_agent, mock.patch(
                "superagent_cli.run_sessions_cleanup",
                return_value={"ok": True, "command": "openclaw sessions cleanup --agent main", "stdout": "", "stderr": "", "error": ""},
            ), mock.patch(
                "superagent_cli.uuid.uuid4",
                side_effect=[uuidlib.UUID(run_id), uuidlib.UUID(sig)],
            ):
                code = cli.cmd_run(args)

            self.assertEqual(code, cli.EXIT_OK)
            self.assertTrue(mock_acp.called)
            self.assertTrue(mock_agent.called)
            artifact = json.loads((output_dir / f"{run_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(artifact["executionPath"], "hybrid")
            self.assertIn("progressReports", artifact)
            self.assertGreaterEqual(len(artifact["progressReports"]), 2)

    def test_cmd_run_dev_only_acp(self):
        mission = mission_payload("修复支付回调 bug 并补测试")
        with tempfile.TemporaryDirectory() as tmp:
            mission_path = pathlib.Path(tmp) / "mission.json"
            output_dir = pathlib.Path(tmp) / "out"
            mission_path.write_text(json.dumps(mission, ensure_ascii=False), encoding="utf-8")
            output_dir.mkdir(parents=True, exist_ok=True)

            run_id = "55555555-5555-5555-5555-555555555555"
            sig = "66666666-6666-6666-6666-666666666666"

            args = argparse.Namespace(
                mission=str(mission_path),
                agent="main",
                session_id="",
                timeout=30,
                thinking="xhigh",
                max_attempts=1,
                auto_fix_config=False,
                output=str(output_dir),
            )

            with mock.patch("superagent_cli.preflight_openclaw", return_value=(True, "ok")), mock.patch(
                "superagent_cli.run_via_acp",
                side_effect=[
                    (
                        True,
                        parsed_payload(
                            dev_maker_model(sig),
                            run_id="dev-maker",
                            session_id="acp-m",
                            session_key=f"superagent:acp:{run_id}:dev-maker",
                        ),
                        "",
                    ),
                    (
                        True,
                        parsed_payload(
                            reviewer_model(sig, status="approved"),
                            run_id="dev-review",
                            session_id="acp-r",
                            session_key=f"superagent:acp:{run_id}:dev-reviewer",
                        ),
                        "",
                    ),
                ],
            ) as mock_acp, mock.patch("superagent_cli.run_via_agent") as mock_agent, mock.patch(
                "superagent_cli.run_sessions_cleanup",
                return_value={"ok": True, "command": "openclaw sessions cleanup --agent main", "stdout": "", "stderr": "", "error": ""},
            ), mock.patch(
                "superagent_cli.uuid.uuid4",
                side_effect=[uuidlib.UUID(run_id), uuidlib.UUID(sig)],
            ):
                code = cli.cmd_run(args)

            self.assertEqual(code, cli.EXIT_OK)
            self.assertTrue(mock_acp.called)
            mock_agent.assert_not_called()
            artifact = json.loads((output_dir / f"{run_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(artifact["executionPath"], "acp")
            self.assertIn("progressReports", artifact)
            self.assertGreaterEqual(len(artifact["progressReports"]), 2)


if __name__ == "__main__":
    unittest.main()
