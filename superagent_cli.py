#!/usr/bin/env python3
"""SuperAgent v3.1 OpenClaw squad orchestrator CLI."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import uuid
from typing import Any, Dict, List, Tuple

EXIT_OK = 0
EXIT_CONTRACT = 10
EXIT_PREFLIGHT = 20
EXIT_QUALITY = 30
EXIT_RUNTIME = 40

SUPERAGENT_VERSION = "3.1.0"
DEFAULT_EXECUTION_MODE = "superagent-v3.1-cli"
EXECUTION_MODE_REQUIRED = {DEFAULT_EXECUTION_MODE}
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_HEARTBEAT_MAX_IDLE_SECONDS = 180
DEFAULT_PROGRESS_INTERVAL_SECONDS = 300
DEFAULT_PROGRESS_ALLOWED_DRIFT_SECONDS = 5
DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS = 180
MIN_ROLE_SUBPROCESS_TIMEOUT_SECONDS = 15
ROLE_SUBPROCESS_TIMEOUT_GRACE_SECONDS = 5
MAX_ROLE_RETRY_TIMEOUT_SECONDS = 120
STRICT_THINKING_LEVELS = {"high", "xhigh"}
ACP_BLOCKING_REASONS = {"acp_unavailable", "acp_protocol_error", "acp_parse_error"}
RUNTIME_BLOCKING_REASONS = {
    "agent_timeout",
    "agent_runtime_error",
    "agent_parse_error",
    "agent_non_json",
    "acp_unavailable",
    "acp_protocol_error",
    "acp_parse_error",
}
RETRYABLE_ROLE_ERROR_PREFIXES = {
    "agent_timeout",
    "agent_non_json",
    "agent_parse_error",
    "acp_protocol_error",
    "acp_parse_error",
}

STATE_MACHINE = [
    "Intake",
    "Clarify",
    "BuildTaskProfile",
    "BuildSquadPlan",
    "RunSquads",
    "CollectGroupPackets",
    "CrossSquadMerge",
    "FinalGate",
    "Report",
]

MAIN_PROGRESS_MILESTONES = [
    "Intake",
    "Clarify",
    "BuildTaskProfile",
    "BuildSquadPlan",
    "CrossSquadMerge",
    "FinalGate",
    "Report",
]

SQUAD_STATE_MACHINE = [
    "SquadStart",
    "MakerDraft",
    "ReviewerGate",
    "Rework",
    "ReviewerRecheck",
    "GroupVerdict",
    "EmitGroupPacket",
]

REQUIRED_MISSION_KEYS = [
    "Mission",
    "Context",
    "Constraints",
    "DoD",
    "Output",
    "Acceptance",
    "Dependencies",
    "Evidence",
    "Risk",
]

RUBRIC_KEYS = [
    "正确性",
    "完整性",
    "可执行性",
    "风险控制",
    "表达清晰度",
]

ATTEMPT_STAGE_MAP = {
    1: "Initial",
    2: "RetryFix",
    3: "EscalateArbitrate",
}

SQUAD_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "development": {
        "name": "development",
        "makerKey": "dev-maker",
        "reviewerKey": "dev-reviewer",
        "requiresACP": True,
    },
    "research": {
        "name": "research",
        "makerKey": "research-maker",
        "reviewerKey": "research-reviewer",
        "requiresACP": False,
    },
    "content": {
        "name": "content",
        "makerKey": "content-maker",
        "reviewerKey": "content-reviewer",
        "requiresACP": False,
    },
}

REVIEWER_VERDICTS = {
    "approved",
    "rejected_with_required_changes",
    "escalate_to_main",
}

ALLOWED_NOT_USED_REASONS = {
    "no_material_skill_available",
    "skill_not_needed_for_this_subtask",
}

SHORT_HORIZON_KEYWORDS = [
    "活动",
    "投放",
    "竞品动态",
    "近期",
    "短期",
    "campaign",
    "growth",
    "声量",
]

LONG_HORIZON_KEYWORDS = [
    "年度",
    "战略",
    "长期",
    "三年",
    "五年",
    "roadmap",
    "长期路线",
]

DEVELOPMENT_KEYWORDS = [
    "代码",
    "bug",
    "修复",
    "开发",
    "实现",
    "接口",
    "测试",
    "部署",
    "api",
    "backend",
    "frontend",
    "重构",
    "patch",
]

RESEARCH_KEYWORDS = [
    "调研",
    "市场",
    "竞品",
    "用户研究",
    "分析",
    "策略",
    "产品",
    "增长",
    "洞察",
    "报告",
    "行业",
    "定位",
]

CONTENT_KEYWORDS = [
    "内容",
    "文案",
    "脚本",
    "视频",
    "传播",
    "创意",
    "活动策划",
    "营销",
    "标题",
    "发布",
    "落地页",
    "广告",
    "博客",
    "邮件",
]

CONTENT_SUBTYPE_KEYWORDS: Dict[str, List[str]] = {
    "video_script": ["视频脚本", "视频", "script", "分镜", "beat sheet"],
    "social_post": ["社媒", "social post", "帖子", "微博", "小红书", "thread"],
    "landing_page": ["landing page", "落地页", "着陆页"],
    "ad_copy": ["广告文案", "ad copy", "广告"],
    "blog_article": ["博客", "blog", "文章", "长文"],
    "email_sequence": ["邮件序列", "email sequence", "邮件营销", "newsletter"],
}

SQUAD_SKILL_HINTS: Dict[str, List[str]] = {
    "development": [
        "code navigation",
        "repo inspection",
        "testing",
        "debugging",
        "build/patch/review",
    ],
    "research": [
        "market research",
        "product analysis",
        "strategy framing",
        "evidence synthesis",
        "comparison/critique",
    ],
    "content": [
        "writing",
        "editing",
        "script structuring",
        "fact-checking",
        "platform formatting",
        "tone adaptation",
        "content strategy",
    ],
}


def _clean_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def ensure_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    return []


def _looks_like_date(value: str) -> bool:
    text = _clean_str(value)
    if not text:
        return False
    try:
        if "T" in text:
            dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
            return True
        dt.date.fromisoformat(text)
        return True
    except ValueError:
        return False


def _parse_iso_datetime(value: str) -> dt.datetime | None:
    text = _clean_str(value)
    if not text:
        return None
    try:
        if len(text) == 10:
            d = dt.date.fromisoformat(text)
            return dt.datetime.combine(d, dt.time(0, 0), tzinfo=dt.timezone.utc)
        iso = text.replace("Z", "+00:00")
        parsed = dt.datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except ValueError:
        return None


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def format_progress_sentence(percent: int, completed: str, in_progress: str) -> str:
    p = max(0, min(100, int(percent)))
    done = _clean_str(completed) or "无"
    doing = _clean_str(in_progress) or "等待下一步"
    return f"项目进展百分之{p}，已完成{done}，正在做{doing}。"


def _progress_main_key(phase: str) -> str:
    return f"main:{_clean_str(phase)}"


def _progress_squad_key(squad: str) -> str:
    return f"squad:{_clean_str(squad)}:approved"


def _progress_activity_from_event(event: Dict[str, Any]) -> str:
    scope = _clean_str(event.get("scope"))
    phase = _clean_str(event.get("phase"))
    status = _clean_str(event.get("status"))
    squad = _clean_str(event.get("squad"))
    role = _clean_str(event.get("role"))
    actor = _clean_str(event.get("actor"))
    attempt_no = int(event.get("attemptNo") or 0)

    if scope == "main":
        if phase == "RunSquads" and status == "attempt_started":
            if attempt_no > 0:
                return f"第{attempt_no}轮小队执行"
            return "小队执行"
        if phase == "RunSquads" and status == "batch_submitted":
            return "小队批次执行"
        if phase and status in {"started", "submitted", "attempt_started", "batch_submitted"}:
            return phase
        if phase == "FinalGate" and status == "completed":
            return "汇总最终结论"
        if phase == "Report" and status == "completed":
            return "已完成"
        if phase and status == "completed":
            return f"推进{phase}"

    if scope == "squad":
        if not role:
            if "maker" in actor:
                role = "maker"
            elif "reviewer" in actor:
                role = "reviewer"
        role_part = f"{role} " if role else ""
        if squad and phase:
            return f"{squad}小队{role_part}{phase}".strip()
        if squad:
            return f"{squad}小队执行中"

    return "等待下一步"


def _progress_completed_label_from_event(event: Dict[str, Any]) -> str:
    scope = _clean_str(event.get("scope"))
    phase = _clean_str(event.get("phase"))
    status = _clean_str(event.get("status"))
    squad = _clean_str(event.get("squad"))

    if scope == "main" and phase in MAIN_PROGRESS_MILESTONES and status == "completed":
        return phase
    if scope == "squad" and phase == "GroupVerdict" and status == "approved" and squad:
        return f"{squad}小队通过评审"
    return ""


def _progress_milestone_key_from_event(event: Dict[str, Any]) -> str:
    scope = _clean_str(event.get("scope"))
    phase = _clean_str(event.get("phase"))
    status = _clean_str(event.get("status"))
    squad = _clean_str(event.get("squad"))

    if scope == "main" and phase in MAIN_PROGRESS_MILESTONES and status == "completed":
        return _progress_main_key(phase)
    if scope == "squad" and phase == "GroupVerdict" and status == "approved" and squad:
        return _progress_squad_key(squad)
    return ""


class ProgressTracker:
    def __init__(self, squad_plan: Dict[str, Any]) -> None:
        self._lock = threading.Lock()
        self._completed: set[str] = set()
        self._last_completed = "无"
        self._in_progress = "等待下一步"
        self._attempt_no = 0
        self._heartbeat_count = 0
        squads = []
        for item in ensure_list(squad_plan.get("squads")):
            if not isinstance(item, dict):
                continue
            name = _clean_str(item.get("name"))
            if name:
                squads.append(name)
        self._squad_names = squads
        self._total_milestones = len(MAIN_PROGRESS_MILESTONES) + len(self._squad_names)

    def observe_heartbeat(self, event: Dict[str, Any]) -> None:
        if not isinstance(event, dict):
            return
        with self._lock:
            self._heartbeat_count += 1
            attempt_no = int(event.get("attemptNo") or 0)
            if attempt_no > 0:
                self._attempt_no = attempt_no

            activity = _progress_activity_from_event(event)
            if activity:
                self._in_progress = activity

            key = _progress_milestone_key_from_event(event)
            if key and key not in self._completed:
                self._completed.add(key)
                label = _progress_completed_label_from_event(event)
                if label:
                    self._last_completed = label

            if _clean_str(event.get("phase")) == "Report" and _clean_str(event.get("status")) == "completed":
                self._in_progress = "已完成"

    def snapshot(self, at: str = "") -> Dict[str, Any]:
        with self._lock:
            total = max(1, int(self._total_milestones))
            completed_count = min(len(self._completed), total)
            percent = int((completed_count * 100) // total)
            completed = self._last_completed or "无"
            in_progress = self._in_progress or "等待下一步"
            attempt_no = int(self._attempt_no)
            heartbeat_count = int(self._heartbeat_count)

        return {
            "at": _clean_str(at) or now_iso(),
            "percent": percent,
            "completed": completed,
            "inProgress": in_progress,
            "attemptNo": attempt_no,
            "heartbeatEventCount": heartbeat_count,
            "completedCount": completed_count,
            "totalMilestones": total,
        }


class ProgressReporter:
    def __init__(
        self,
        *,
        tracker: ProgressTracker,
        sink: List[Dict[str, Any]],
        interval_seconds: int = DEFAULT_PROGRESS_INTERVAL_SECONDS,
        heartbeat_log: List[Dict[str, Any]] | None = None,
        print_func: Any = print,
        clock: Any = None,
    ) -> None:
        self._tracker = tracker
        self._sink = sink
        self._interval_seconds = max(1, int(interval_seconds))
        self._heartbeat_log = heartbeat_log if heartbeat_log is not None else []
        self._print = print_func
        self._clock = clock if clock is not None else (lambda: dt.datetime.now(dt.timezone.utc))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_report_at: dt.datetime | None = None

    def _emit(self, source: str) -> Dict[str, Any]:
        now = self._clock()
        stamp = now.isoformat()
        snap = self._tracker.snapshot(at=stamp)
        sentence = format_progress_sentence(
            snap.get("percent", 0),
            snap.get("completed", ""),
            snap.get("inProgress", ""),
        )
        entry = {
            "at": stamp,
            "percent": int(snap.get("percent", 0)),
            "completed": _clean_str(snap.get("completed")),
            "inProgress": _clean_str(snap.get("inProgress")),
            "sentence": sentence,
            "source": _clean_str(source),
            "heartbeatEventCount": int(snap.get("heartbeatEventCount", 0)),
            "attemptNo": int(snap.get("attemptNo", 0)),
        }
        with self._lock:
            self._sink.append(entry)
            self._last_report_at = now
        self._print(sentence)
        return entry

    def start(self) -> None:
        if self._thread is not None:
            return
        self._emit("startup")
        self._thread = threading.Thread(target=self._run_loop, name="superagent-progress-reporter", daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        while not self._stop_event.wait(1.0):
            now = self._clock()
            with self._lock:
                last = self._last_report_at
            if last is None:
                continue
            if (now - last).total_seconds() >= self._interval_seconds:
                self._emit("timer")

    def stop(self, *, final_report: bool = True) -> None:
        if final_report:
            self._emit("final")
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


def build_progress_snapshot_at(
    heartbeat_log: List[Dict[str, Any]],
    squad_plan: Dict[str, Any],
    at: dt.datetime,
) -> Dict[str, Any]:
    tracker = ProgressTracker(squad_plan)
    ordered = sorted(
        [item for item in ensure_list(heartbeat_log) if isinstance(item, dict)],
        key=lambda item: _parse_iso_datetime(_clean_str(item.get("at"))) or dt.datetime.min.replace(tzinfo=dt.timezone.utc),
    )
    for item in ordered:
        event_time = _parse_iso_datetime(_clean_str(item.get("at")))
        if event_time is None:
            continue
        if event_time <= at:
            tracker.observe_heartbeat(item)
    return tracker.snapshot(at=at.isoformat())


def evaluate_progress_checks(
    *,
    progress_reports: List[Dict[str, Any]],
    heartbeat_log: List[Dict[str, Any]],
    squad_plan: Dict[str, Any],
    interval_seconds: int = DEFAULT_PROGRESS_INTERVAL_SECONDS,
    allowed_drift_seconds: int = DEFAULT_PROGRESS_ALLOWED_DRIFT_SECONDS,
    require_final_report: bool = False,
) -> Dict[str, Any]:
    reports = [item for item in ensure_list(progress_reports) if isinstance(item, dict)]
    checks: List[Dict[str, Any]] = []

    exists = bool(reports)
    checks.append(
        {
            "name": "ProgressReportsExist",
            "passed": exists,
            "details": f"reports={len(reports)}",
        }
    )
    if not exists:
        return {
            "passed": False,
            "checks": checks,
            "summary": {
                "intervalSeconds": int(interval_seconds),
                "reportCount": 0,
                "maxGapSeconds": 0,
                "cadencePassed": False,
                "truthfulnessPassed": False,
            },
        }

    parsed_reports: List[Tuple[dt.datetime, Dict[str, Any]]] = []
    invalid_times = 0
    for item in reports:
        parsed = _parse_iso_datetime(_clean_str(item.get("at")))
        if parsed is None:
            invalid_times += 1
            continue
        parsed_reports.append((parsed, item))

    parsed_reports.sort(key=lambda pair: pair[0])
    startup_seen = any(_clean_str(item.get("source")) == "startup" for item in reports)
    final_seen = any(_clean_str(item.get("source")) == "final" for item in reports)
    startup_ok = startup_seen
    final_ok = final_seen if require_final_report else True
    first_source_ok = bool(parsed_reports) and _clean_str(parsed_reports[0][1].get("source")) == "startup"

    max_gap = 0
    for idx in range(1, len(parsed_reports)):
        gap = int((parsed_reports[idx][0] - parsed_reports[idx - 1][0]).total_seconds())
        if gap > max_gap:
            max_gap = gap

    max_allowed_gap = int(interval_seconds) + int(allowed_drift_seconds)
    cadence_ok = bool(parsed_reports)
    if require_final_report and len(parsed_reports) < 2:
        cadence_ok = False
    if max_gap > max_allowed_gap:
        cadence_ok = False
    if not first_source_ok:
        cadence_ok = False
    if not startup_ok:
        cadence_ok = False
    if require_final_report and not final_ok:
        cadence_ok = False
    if invalid_times:
        cadence_ok = False

    checks.append(
        {
            "name": "ProgressCadence",
            "passed": cadence_ok,
            "details": (
                f"startup={startup_ok}, final={final_ok}, firstSourceStartup={first_source_ok}, "
                f"maxGap={max_gap}, limit={max_allowed_gap}, invalidTimes={invalid_times}"
            ),
        }
    )

    mismatches: List[str] = []
    for report_time, report in parsed_reports:
        expected = build_progress_snapshot_at(heartbeat_log, squad_plan, report_time)
        expected_percent = int(expected.get("percent", 0))
        expected_completed = _clean_str(expected.get("completed"))
        expected_in_progress = _clean_str(expected.get("inProgress"))
        expected_attempt_no = int(expected.get("attemptNo", 0))
        expected_heartbeat_count = int(expected.get("heartbeatEventCount", 0))
        expected_sentence = format_progress_sentence(expected_percent, expected_completed, expected_in_progress)

        if int(report.get("percent", -1)) != expected_percent:
            mismatches.append(f"{report.get('at')}:percent")
        if _clean_str(report.get("completed")) != expected_completed:
            mismatches.append(f"{report.get('at')}:completed")
        if _clean_str(report.get("inProgress")) != expected_in_progress:
            mismatches.append(f"{report.get('at')}:inProgress")
        if int(report.get("attemptNo", -1)) != expected_attempt_no:
            mismatches.append(f"{report.get('at')}:attemptNo")
        if int(report.get("heartbeatEventCount", -1)) != expected_heartbeat_count:
            mismatches.append(f"{report.get('at')}:heartbeatEventCount")
        if _clean_str(report.get("sentence")) != expected_sentence:
            mismatches.append(f"{report.get('at')}:sentence")

    truth_ok = (not mismatches) and (invalid_times == 0) and bool(parsed_reports)
    checks.append(
        {
            "name": "ProgressTruthfulness",
            "passed": truth_ok,
            "details": "ok" if truth_ok else "; ".join(mismatches),
        }
    )

    passed = all(bool(item.get("passed")) for item in checks)
    return {
        "passed": passed,
        "checks": checks,
        "summary": {
            "intervalSeconds": int(interval_seconds),
            "reportCount": len(reports),
            "maxGapSeconds": int(max_gap),
            "cadencePassed": cadence_ok,
            "truthfulnessPassed": truth_ok,
        },
    }


def emit_heartbeat(
    sink: List[Dict[str, Any]] | None,
    *,
    actor: str,
    phase: str,
    status: str,
    scope: str,
    attempt_no: int = 0,
    squad: str = "",
    role: str = "",
    details: str = "",
    progress_tracker: ProgressTracker | None = None,
) -> Dict[str, Any]:
    event = {
        "at": now_iso(),
        "actor": _clean_str(actor),
        "scope": _clean_str(scope),
        "phase": _clean_str(phase),
        "status": _clean_str(status),
        "attemptNo": int(attempt_no) if attempt_no else 0,
        "squad": _clean_str(squad),
        "role": _clean_str(role),
        "details": _clean_str(details),
    }
    if sink is None:
        if progress_tracker is not None:
            progress_tracker.observe_heartbeat(event)
        return event
    sink.append(event)
    if progress_tracker is not None:
        progress_tracker.observe_heartbeat(event)
    return event


def evaluate_heartbeat_checks(
    heartbeat_log: List[Dict[str, Any]],
    squad_plan: Dict[str, Any],
    max_idle_seconds: int,
) -> Dict[str, Any]:
    events = [item for item in ensure_list(heartbeat_log) if isinstance(item, dict)]
    checks: List[Dict[str, Any]] = []
    alerts: List[str] = []

    log_exists = bool(events)
    checks.append(
        {
            "name": "HeartbeatLogExists",
            "passed": log_exists,
            "details": f"events={len(events)}",
        }
    )
    if not events:
        return {
            "passed": False,
            "checks": checks,
            "alerts": ["heartbeat log is empty"],
            "actorsSeen": [],
            "maxObservedGapSeconds": 0,
        }

    main_required_phases = {"Intake", "Clarify", "BuildTaskProfile", "BuildSquadPlan", "RunSquads", "FinalGate"}
    main_events = [item for item in events if _clean_str(item.get("actor")) == "main"]
    main_seen_phases = {_clean_str(item.get("phase")) for item in main_events if _clean_str(item.get("phase"))}
    missing_main = sorted(main_required_phases - main_seen_phases)
    main_ok = not missing_main
    checks.append(
        {
            "name": "HeartbeatMainCoverage",
            "passed": main_ok,
            "details": "ok" if main_ok else f"missing phases: {', '.join(missing_main)}",
        }
    )
    if missing_main:
        alerts.append(f"main heartbeat missing phases: {', '.join(missing_main)}")

    squad_checks_ok = True
    for squad in ensure_list(squad_plan.get("squads")):
        if not isinstance(squad, dict):
            continue
        squad_name = _clean_str(squad.get("name"))
        maker_key = _clean_str(squad.get("makerKey"))
        reviewer_key = _clean_str(squad.get("reviewerKey"))

        maker_seen = any(
            _clean_str(item.get("actor")) == maker_key
            and _clean_str(item.get("phase")) in {"MakerDraft", "Rework"}
            and _clean_str(item.get("status")) in {"submitted", "completed", "failed"}
            for item in events
        )
        reviewer_seen = any(
            _clean_str(item.get("actor")) == reviewer_key
            and _clean_str(item.get("phase")) in {"ReviewerGate", "ReviewerRecheck"}
            and _clean_str(item.get("status")) in {"submitted", "completed", "failed"}
            for item in events
        )

        squad_ok = maker_seen and reviewer_seen
        squad_checks_ok = squad_checks_ok and squad_ok
        checks.append(
            {
                "name": f"HeartbeatSquadCoverage.{squad_name}",
                "passed": squad_ok,
                "details": (
                    "ok"
                    if squad_ok
                    else f"maker_seen={maker_seen}, reviewer_seen={reviewer_seen}"
                ),
            }
        )
        if not squad_ok:
            alerts.append(f"{squad_name} heartbeat incomplete (maker_seen={maker_seen}, reviewer_seen={reviewer_seen})")

    parsed_times = []
    for item in events:
        parsed = _parse_iso_datetime(_clean_str(item.get("at")))
        if parsed is not None:
            parsed_times.append(parsed)
    parsed_times.sort()

    max_gap = 0
    if len(parsed_times) > 1:
        for idx in range(1, len(parsed_times)):
            gap = int((parsed_times[idx] - parsed_times[idx - 1]).total_seconds())
            if gap > max_gap:
                max_gap = gap

    staleness_ok = max_gap <= int(max_idle_seconds)
    checks.append(
        {
            "name": "HeartbeatStaleness",
            "passed": staleness_ok,
            "details": f"maxGapSeconds={max_gap}, limit={max_idle_seconds}",
        }
    )
    if not staleness_ok:
        alerts.append(f"heartbeat max gap exceeded: {max_gap}s > {max_idle_seconds}s")

    actors_seen = sorted({_clean_str(item.get("actor")) for item in events if _clean_str(item.get("actor"))})
    passed = all(bool(item.get("passed")) for item in checks)
    return {
        "passed": passed,
        "checks": checks,
        "alerts": alerts,
        "actorsSeen": actors_seen,
        "maxObservedGapSeconds": max_gap,
    }


def _mission_text(mission: Dict[str, Any]) -> str:
    parts = [
        _clean_str(mission.get("Mission")),
        _clean_str(mission.get("Context")),
        _clean_str(mission.get("Output")),
        _clean_str(mission.get("Constraints")),
    ]
    return " ".join(item for item in parts if item).lower()


def detect_content_subtype(mission: Dict[str, Any]) -> str | None:
    text = _mission_text(mission)
    for subtype, keywords in CONTENT_SUBTYPE_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            return subtype
    return None


def classify_task_profile(mission: Dict[str, Any]) -> Dict[str, Any]:
    text = _mission_text(mission)
    scores = {
        "development": sum(1 for kw in DEVELOPMENT_KEYWORDS if kw in text),
        "research": sum(1 for kw in RESEARCH_KEYWORDS if kw in text),
        "content": sum(1 for kw in CONTENT_KEYWORDS if kw in text),
    }
    content_subtype = detect_content_subtype(mission)

    domains = [domain for domain in ("development", "research", "content") if scores[domain] > 0]
    if content_subtype and "content" not in domains:
        domains.append("content")
    if not domains:
        domains = ["research"]

    primary_domain = max(domains, key=lambda key: scores.get(key, 0))
    requires_acp = "development" in domains

    return {
        "primaryDomain": primary_domain,
        "domains": domains,
        "contentSubtype": content_subtype,
        "requiresACP": requires_acp,
    }


def build_squad_plan(task_profile: Dict[str, Any]) -> Dict[str, Any]:
    domains = [
        _clean_str(item).lower()
        for item in ensure_list(task_profile.get("domains"))
        if _clean_str(item).lower() in SQUAD_TEMPLATES
    ]
    if not domains:
        domains = ["research"]

    squads: List[Dict[str, Any]] = []
    for domain in ("development", "research", "content"):
        if domain not in domains:
            continue
        template = SQUAD_TEMPLATES[domain]
        depends_on: List[str] = []
        if domain == "content":
            if "research" in domains:
                depends_on.append("research")
            if "development" in domains:
                depends_on.append("development")

        squads.append(
            {
                "name": template["name"],
                "makerKey": template["makerKey"],
                "reviewerKey": template["reviewerKey"],
                "requiresACP": bool(template["requiresACP"]),
                "dependsOn": depends_on,
            }
        )

    return {"squads": squads}


def build_execution_batches(squad_plan: Dict[str, Any], max_parallel: int = 3) -> List[List[Dict[str, Any]]]:
    squads = [item for item in ensure_list(squad_plan.get("squads")) if isinstance(item, dict)]
    if not squads:
        return []

    index = {item.get("name"): idx for idx, item in enumerate(squads)}
    pending = {item.get("name"): dict(item) for item in squads if _clean_str(item.get("name"))}
    completed: set[str] = set()
    batches: List[List[Dict[str, Any]]] = []

    while pending:
        ready = []
        for name, item in pending.items():
            depends = [d for d in ensure_list(item.get("dependsOn")) if _clean_str(d)]
            if all(dep in completed for dep in depends):
                ready.append(item)

        if not ready:
            # Defensive fallback: break potential cycle by ordered draining.
            ready = [pending[name] for name in sorted(pending.keys(), key=lambda n: index.get(n, 0))]

        ready.sort(key=lambda item: index.get(item.get("name"), 0))
        batch = ready[:max_parallel]
        batches.append(batch)

        for item in batch:
            name = _clean_str(item.get("name"))
            if name:
                completed.add(name)
                pending.pop(name, None)

    return batches


def derive_execution_path(squad_plan: Dict[str, Any]) -> str:
    squads = [item for item in ensure_list(squad_plan.get("squads")) if isinstance(item, dict)]
    if not squads:
        return "agent"
    has_acp = any(bool(item.get("requiresACP")) for item in squads)
    has_agent = any(not bool(item.get("requiresACP")) for item in squads)
    if has_acp and has_agent:
        return "hybrid"
    if has_acp:
        return "acp"
    return "agent"


def derive_freshness_policy(mission: Dict[str, Any], task_profile: Dict[str, Any]) -> Dict[str, Any]:
    text = _mission_text(mission)
    has_short = any(keyword in text for keyword in SHORT_HORIZON_KEYWORDS)
    has_long = any(keyword in text for keyword in LONG_HORIZON_KEYWORDS)

    if has_short and not has_long:
        return {
            "mode": "short-horizon",
            "windowDays": 90,
            "reason": "Detected near-term/campaign style intent.",
            "primaryDomain": _clean_str(task_profile.get("primaryDomain")),
            "domains": ensure_list(task_profile.get("domains")),
        }
    if has_long and not has_short:
        return {
            "mode": "long-horizon",
            "windowDays": 180,
            "reason": "Detected annual/strategy horizon intent.",
            "primaryDomain": _clean_str(task_profile.get("primaryDomain")),
            "domains": ensure_list(task_profile.get("domains")),
        }
    return {
        "mode": "standard-horizon",
        "windowDays": 120,
        "reason": "Default adaptive window for mixed/unclear horizon.",
        "primaryDomain": _clean_str(task_profile.get("primaryDomain")),
        "domains": ensure_list(task_profile.get("domains")),
    }


def attempt_stage(attempt_no: int) -> str:
    return ATTEMPT_STAGE_MAP.get(attempt_no, ATTEMPT_STAGE_MAP[3])


def derive_acp_session_key(run_id: str, role_key: str) -> str:
    rk = _clean_str(role_key) or "role"
    return f"superagent:acp:{run_id}:{rk}"


def derive_agent_session_key(run_id: str, role_key: str, attempt_no: int) -> str:
    rk = _clean_str(role_key) or "role"
    no = max(1, int(attempt_no))
    return f"superagent:agent:{run_id}:a{no}:{rk}"


def transcript_digest(text: str) -> str:
    payload = text.encode("utf-8", errors="ignore")
    digest = hashlib.sha256(payload).hexdigest()[:16]
    return f"sha256:{digest}:len={len(payload)}"


def _extract_client_session_id(output: str) -> str:
    match = re.search(r"Session:\s*([A-Za-z0-9._:-]+)", output)
    return match.group(1) if match else ""


def load_json_file(path: str) -> Dict[str, Any]:
    p = pathlib.Path(path)
    text = p.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON parse failed: {p}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Mission file must be a JSON object")
    return data


def validate_mission_contract(data: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    for key in REQUIRED_MISSION_KEYS:
        if key not in data:
            errors.append(f"Missing required key: {key}")
            continue
        value = data.get(key)
        if value is None:
            errors.append(f"Key cannot be null: {key}")
        elif isinstance(value, str) and not value.strip():
            errors.append(f"Key cannot be empty string: {key}")
    return errors


def _run_subprocess(
    args: List[str],
    timeout: int = 600,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def effective_role_subprocess_timeout(requested_timeout: int) -> int:
    requested = max(1, int(requested_timeout))
    return max(
        MIN_ROLE_SUBPROCESS_TIMEOUT_SECONDS,
        requested + ROLE_SUBPROCESS_TIMEOUT_GRACE_SECONDS,
    )


_SESSION_LOCK_RE = re.compile(
    r"session file locked \(timeout \d+ms\): pid=(\d+)\s+([^\s\"']+\.jsonl\.lock)"
)


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _extract_session_lock_hints(message: str) -> List[Tuple[int, str]]:
    hints: List[Tuple[int, str]] = []
    for pid_text, path in _SESSION_LOCK_RE.findall(_clean_str(message)):
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        hints.append((pid, _clean_str(path)))
    return hints


def cleanup_stale_session_locks(error_message: str) -> Dict[str, Any]:
    removed: List[str] = []
    kept_alive: List[str] = []
    missing: List[str] = []
    invalid: List[str] = []
    for pid, lock_path in _extract_session_lock_hints(error_message):
        p = pathlib.Path(lock_path)
        if not p.exists():
            missing.append(str(p))
            continue
        if _pid_exists(pid):
            kept_alive.append(f"pid={pid}:{p}")
            continue
        try:
            p.unlink()
            removed.append(str(p))
        except OSError:
            invalid.append(f"unlink_failed:{p}")
    return {
        "removed": removed,
        "keptAlive": kept_alive,
        "missing": missing,
        "errors": invalid,
    }


def run_sessions_cleanup(agent_id: str = "main") -> Dict[str, Any]:
    cmd = ["openclaw", "sessions", "cleanup"]
    if _clean_str(agent_id):
        cmd.extend(["--agent", _clean_str(agent_id)])
    try:
        proc = _run_subprocess(cmd, timeout=180)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "command": " ".join(cmd),
            "stdout": "",
            "stderr": "",
            "error": _clean_str(str(exc))[:800],
        }
    return {
        "ok": proc.returncode == 0,
        "command": " ".join(cmd),
        "stdout": (proc.stdout or "").strip()[:800],
        "stderr": (proc.stderr or "").strip()[:800],
        "error": "",
    }


def preflight_openclaw(auto_fix_config: bool) -> Tuple[bool, str]:
    validate_cmd = ["openclaw", "config", "validate"]
    validate = _run_subprocess(validate_cmd, timeout=120)
    if validate.returncode == 0:
        probe = _run_subprocess(["openclaw", "channels", "status", "--probe"], timeout=180)
        if probe.returncode == 0:
            return True, "OpenClaw config valid; channels probe passed"
        restart = _run_subprocess(["openclaw", "gateway", "restart"], timeout=180)
        probe2 = _run_subprocess(["openclaw", "channels", "status", "--probe"], timeout=180)
        if restart.returncode == 0 and probe2.returncode == 0:
            return True, "OpenClaw config valid; gateway restarted; channels probe passed"
        return (
            False,
            "OpenClaw channels probe failed after gateway restart.\n"
            f"probe stderr:\n{probe2.stderr.strip()}\nprobe stdout:\n{probe2.stdout.strip()}",
        )

    message = (
        "OpenClaw config validate failed. "
        "Run `openclaw doctor --fix --non-interactive --yes` or pass --auto-fix-config.\n"
        f"stderr:\n{validate.stderr.strip()}\nstdout:\n{validate.stdout.strip()}"
    )
    if not auto_fix_config:
        return False, message

    fix_cmd = ["openclaw", "doctor", "--fix", "--non-interactive", "--yes"]
    fixed = _run_subprocess(fix_cmd, timeout=300)
    if fixed.returncode != 0:
        return (
            False,
            "OpenClaw auto-fix failed.\n"
            f"stderr:\n{fixed.stderr.strip()}\nstdout:\n{fixed.stdout.strip()}",
        )

    validate2 = _run_subprocess(validate_cmd, timeout=120)
    if validate2.returncode != 0:
        return (
            False,
            "OpenClaw config still invalid after auto-fix.\n"
            f"stderr:\n{validate2.stderr.strip()}\nstdout:\n{validate2.stdout.strip()}",
        )
    probe = _run_subprocess(["openclaw", "channels", "status", "--probe"], timeout=180)
    if probe.returncode == 0:
        return True, "OpenClaw config auto-fixed and valid; channels probe passed"

    restart = _run_subprocess(["openclaw", "gateway", "restart"], timeout=180)
    probe2 = _run_subprocess(["openclaw", "channels", "status", "--probe"], timeout=180)
    if restart.returncode == 0 and probe2.returncode == 0:
        return True, "OpenClaw config auto-fixed and valid; gateway restarted; channels probe passed"
    return (
        False,
        "OpenClaw channels probe failed after auto-fix and gateway restart.\n"
        f"probe stderr:\n{probe2.stderr.strip()}\nprobe stdout:\n{probe2.stdout.strip()}",
    )


def extract_first_json_object(text: str) -> Dict[str, Any]:
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            data, _ = decoder.raw_decode(text[i:])
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    raise ValueError("No JSON object found in model output")


def _error_prefix(message: str) -> str:
    return _clean_str(message).split(":", 1)[0]


def _is_retryable_role_error(message: str) -> bool:
    prefix = _error_prefix(message)
    if prefix in RETRYABLE_ROLE_ERROR_PREFIXES:
        return True
    if prefix == "agent_runtime_error":
        lowered = _clean_str(message).lower()
        if "session file locked" in lowered or "gateway timeout" in lowered or "timed out" in lowered:
            return True
    return False


def _tighten_prompt_for_retry(prompt: str, error_message: str) -> str:
    suffix = [
        "",
        "上一次响应不可解析或超时，请严格遵守：",
        "1) 只输出一个 JSON 对象；",
        "2) 不要 markdown 代码块；",
        "3) 不要解释文本；",
        f"4) 上一次错误：{_clean_str(error_message)}",
    ]
    return f"{prompt}\n" + "\n".join(suffix)


def normalize_dimension_scores(raw: Any) -> Dict[str, int]:
    if not isinstance(raw, dict):
        return {k: 0 for k in RUBRIC_KEYS}
    result: Dict[str, int] = {}
    for key in RUBRIC_KEYS:
        value = raw.get(key, 0)
        try:
            iv = int(value)
        except (TypeError, ValueError):
            iv = 0
        result[key] = max(0, min(20, iv))
    return result


def normalize_freshness_audit(raw: Any) -> Dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    sources: List[Dict[str, str]] = []
    for item in ensure_list(data.get("sources")):
        if not isinstance(item, dict):
            continue
        sources.append(
            {
                "source": _clean_str(item.get("source")),
                "publishedAt": _clean_str(item.get("publishedAt")),
                "retrievedAt": _clean_str(item.get("retrievedAt")),
                "version": _clean_str(item.get("version")),
                "reliability": _clean_str(item.get("reliability")),
                "crossCheck": _clean_str(item.get("crossCheck")),
                "sourceType": _clean_str(item.get("sourceType")),
                "url": _clean_str(item.get("url")),
            }
        )
    return {
        "asOfDate": _clean_str(data.get("asOfDate")),
        "historicalBaseline": _clean_str(data.get("historicalBaseline")),
        "versionBaseline": _clean_str(data.get("versionBaseline")),
        "networkStatus": _clean_str(data.get("networkStatus")),
        "sources": sources,
    }


def normalize_execution_attestation(raw: Any) -> Dict[str, str]:
    data = raw if isinstance(raw, dict) else {}
    return {
        "mode": _clean_str(data.get("mode")),
        "cliVersion": _clean_str(data.get("cliVersion")),
        "runSignature": _clean_str(data.get("runSignature")),
    }


def normalize_history_version_fusion(raw: Any) -> Dict[str, str]:
    data = raw if isinstance(raw, dict) else {}
    return {
        "latestSituation": _clean_str(data.get("latestSituation")),
        "historyTrajectory": _clean_str(data.get("historyTrajectory")),
        "versionDelta": _clean_str(data.get("versionDelta")),
        "realityMapping": _clean_str(data.get("realityMapping")),
    }


def _is_critical_work_unit(unit: Dict[str, Any]) -> bool:
    if unit.get("critical") is True:
        return True
    if unit.get("blocking") is True:
        return True
    priority = _clean_str(unit.get("priority")).lower()
    return priority in {"p0", "high", "critical", "urgent"}


def _work_unit_thinking(unit: Dict[str, Any]) -> str:
    for key in ("thinking", "thinkMode", "reasoning", "reasoningEffort", "think"):
        if key in unit:
            return _clean_str(unit.get(key)).lower()
    return ""


def _external_fact_required(task_profile: Dict[str, Any]) -> bool:
    domains = {str(item).lower() for item in ensure_list(task_profile.get("domains"))}
    return "research" in domains or "content" in domains


def parse_openclaw_agent_output(stdout_text: str) -> Dict[str, Any]:
    try:
        root = json.loads(stdout_text)
    except json.JSONDecodeError:
        root = extract_first_json_object(stdout_text)
    if not isinstance(root, dict):
        raise ValueError("openclaw agent --json returned non-object")

    result = root.get("result")
    if not isinstance(result, dict):
        raise ValueError("openclaw output missing result")

    payloads = result.get("payloads")
    if not isinstance(payloads, list) or not payloads:
        raise ValueError("openclaw output missing payloads")

    text = ""
    for item in payloads:
        if not isinstance(item, dict):
            continue
        candidate = item.get("text")
        if isinstance(candidate, str) and candidate.strip():
            text = candidate
            break
    if not text:
        raise ValueError("openclaw output payload text missing")

    try:
        model_json = extract_first_json_object(text)
    except ValueError as exc:
        lowered = text.lower()
        if "timed out" in lowered or "timeout" in lowered:
            raise ValueError("payload_timeout") from exc
        snippet = text.replace("\n", " ")[:220]
        raise ValueError(f"payload_not_json:{snippet}") from exc

    meta = result.get("meta", {})
    agent_meta = meta.get("agentMeta", {}) if isinstance(meta, dict) else {}

    return {
        "openclaw": root,
        "modelJson": model_json,
        "sessionId": _clean_str(agent_meta.get("sessionId")),
        "rawTranscript": stdout_text,
    }


def run_via_agent(
    *,
    agent_id: str,
    prompt: str,
    timeout: int,
    thinking: str,
    session_id: str,
) -> Tuple[bool, Dict[str, Any], str]:
    cmd = [
        "openclaw",
        "agent",
        "--agent",
        agent_id,
        "--message",
        prompt,
        "--json",
        "--timeout",
        str(timeout),
    ]
    if session_id:
        cmd.extend(["--session-id", session_id])
    cmd.extend(["--thinking", thinking])

    def invoke() -> subprocess.CompletedProcess[str]:
        try:
            return _run_subprocess(cmd, timeout=effective_role_subprocess_timeout(timeout))
        except subprocess.TimeoutExpired:
            raise TimeoutError(f"openclaw agent subprocess timed out after {effective_role_subprocess_timeout(timeout)}s")

    try:
        proc = invoke()
    except TimeoutError as exc:
        return False, {}, f"agent_timeout: {exc}"
    if proc.returncode != 0:
        message = proc.stderr.strip() or proc.stdout.strip() or "openclaw agent failed"
        lowered = message.lower()
        if "session file locked" in lowered or "gateway timeout" in lowered:
            cleanup_stale_session_locks(message)
            run_sessions_cleanup(agent_id=agent_id)
            _run_subprocess(["openclaw", "gateway", "restart"], timeout=180)
            try:
                proc = invoke()
            except TimeoutError as exc:
                return False, {}, f"agent_timeout: {exc}"
            if proc.returncode == 0:
                message = ""
            else:
                message = proc.stderr.strip() or proc.stdout.strip() or message
        if proc.returncode != 0:
            return False, {}, f"agent_runtime_error: {message}"

    try:
        parsed = parse_openclaw_agent_output(proc.stdout)
    except Exception as exc:  # noqa: BLE001
        message = _clean_str(str(exc))
        raw = {"rawTranscript": proc.stdout}
        if message == "payload_timeout":
            return False, raw, "agent_timeout: response timed out before valid JSON payload"
        if message.startswith("payload_not_json:"):
            return False, raw, f"agent_non_json: {message.split(':', 1)[1]}"
        return False, raw, f"agent_parse_error: {message}"
    return True, parsed, ""


def run_via_acp(
    *,
    run_id: str,
    role_key: str,
    prompt: str,
    timeout: int,
    reset_session: bool = True,
) -> Tuple[bool, Dict[str, Any], str]:
    session_key = derive_acp_session_key(run_id, role_key)
    cmd = [
        "openclaw",
        "acp",
        "client",
        "--server",
        "openclaw",
        "--server-args",
        "acp",
        "--server-args",
        "--session",
        "--server-args",
        session_key,
    ]
    if reset_session:
        cmd.extend(["--server-args", "--reset-session"])
    cmd.extend(["--cwd", str(pathlib.Path.cwd())])

    try:
        proc = _run_subprocess(
            cmd,
            timeout=effective_role_subprocess_timeout(timeout),
            input_text=f"{prompt}\nexit\n",
        )
    except subprocess.TimeoutExpired:
        return False, {
            "acpSession": {"sessionKey": session_key, "clientSessionId": ""},
            "acpTranscriptDigest": "",
        }, f"acp_unavailable: openclaw acp subprocess timed out after {effective_role_subprocess_timeout(timeout)}s"
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    digest = transcript_digest(combined)
    client_session_id = _extract_client_session_id(combined)

    acp_meta = {
        "acpSession": {"sessionKey": session_key, "clientSessionId": client_session_id},
        "acpTranscriptDigest": digest,
    }

    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or "acp client failed"
        return False, acp_meta, f"acp_unavailable: {detail}"

    if "ACP error" in combined or "ACP_SESSION_INIT_FAILED" in combined:
        return False, acp_meta, "acp_unavailable: ACP session init failed"

    if not combined.strip():
        return False, acp_meta, "acp_protocol_error: empty ACP output"

    try:
        model_json = extract_first_json_object(combined)
    except Exception as exc:  # noqa: BLE001
        return False, acp_meta, f"acp_parse_error: {exc}"

    parsed = {
        "openclaw": {"runId": f"acp:{client_session_id or session_key}"},
        "modelJson": model_json,
        "sessionId": client_session_id or session_key,
        "rawTranscript": combined,
        **acp_meta,
    }
    return True, parsed, ""


def build_role_prompt(
    *,
    role_key: str,
    squad_name: str,
    phase: str,
    mission: Dict[str, Any],
    task_profile: Dict[str, Any],
    squad_assignment: Dict[str, Any],
    freshness_policy: Dict[str, Any],
    execution_attestation: Dict[str, str],
    attempt_no: int,
    failed_checks: List[str],
    maker_output: Dict[str, Any] | None = None,
    required_changes: List[str] | None = None,
) -> str:
    compact = {"ensure_ascii": False, "separators": (",", ":")}
    mission_json = json.dumps(mission, **compact)
    task_profile_json = json.dumps(task_profile, **compact)
    squad_json = json.dumps(squad_assignment, **compact)
    freshness_json = json.dumps(freshness_policy, **compact)
    att_json = json.dumps(execution_attestation, **compact)
    failed_json = json.dumps(failed_checks, **compact)
    maker_json = json.dumps(maker_output or {}, **compact)
    changes_json = json.dumps(required_changes or [], **compact)
    skill_hints = ", ".join(SQUAD_SKILL_HINTS.get(squad_name, []))

    base = [
        f"你是 SuperAgent v{SUPERAGENT_VERSION} 的子角色 {role_key}。",
        f"小队: {squad_name}，阶段: {phase}，轮次: Attempt#{attempt_no}。",
        "必须输出单个 JSON 对象，不要 markdown，不要额外文本。",
        "你必须评估并在必要时使用相关 skills；禁止仪式化空调用。",
        "可参考的相关 skills 类型：" + (skill_hints or "(none listed)"),
        "SkillPlan/SkillsUsed/SkillUseAssessment 必须结构化回传。",
        f"ExecutionMode 必须是 {DEFAULT_EXECUTION_MODE}，ExecutionAttestation 必须回传并保持 runSignature 一致。",
        "MissionContract:",
        mission_json,
        "TaskProfile:",
        task_profile_json,
        "SquadAssignment:",
        squad_json,
        "FreshnessPolicy:",
        freshness_json,
        "ExecutionAttestation:",
        att_json,
        "上轮失败项:",
        failed_json,
    ]

    if phase in {"ReviewerGate", "ReviewerRecheck"}:
        base.extend(
            [
                "以下是 maker 输出：",
                maker_json,
                "必须返回字段：ReviewVerdict(status=approved|rejected_with_required_changes|escalate_to_main),",
                "SkillUseAssessment, SkillsUsed, QCRecord, HandoffSummary, ExecutionMode, ExecutionAttestation。",
            ]
        )
    else:
        base.extend(
            [
                "若是 Rework，必须优先修复 required changes：",
                changes_json,
                "返回字段：MakerOutput, SkillPlan, SkillsUsed, EvidenceIndex, ResidualRisks, NextActions,",
                "FreshnessAudit, HistoryVersionFusion, HandoffSummary, ExecutionMode, ExecutionAttestation。",
            ]
        )

    return "\n".join(base)


def normalize_review_verdict(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, str):
        status = _clean_str(raw).lower()
        return {
            "status": status if status in REVIEWER_VERDICTS else "escalate_to_main",
            "requiredChanges": [],
            "reason": "",
        }

    data = raw if isinstance(raw, dict) else {}
    status = _clean_str(data.get("status") or data.get("verdict")).lower()
    if status not in REVIEWER_VERDICTS:
        status = "escalate_to_main"

    required_changes = [
        _clean_str(item)
        for item in ensure_list(data.get("requiredChanges") or data.get("required_changes"))
        if _clean_str(item)
    ]
    return {
        "status": status,
        "requiredChanges": required_changes,
        "reason": _clean_str(data.get("reason") or data.get("details")),
    }


def normalize_skill_record(item: Any, default_role: str) -> Dict[str, str]:
    data = item if isinstance(item, dict) else {}
    return {
        "name": _clean_str(data.get("name")),
        "role": _clean_str(data.get("role")) or default_role,
        "relevance_reason": _clean_str(data.get("relevance_reason") or data.get("why")),
        "impact_if_used": _clean_str(data.get("impact_if_used") or data.get("impact")),
        "not_used_reason": _clean_str(data.get("not_used_reason") or data.get("skipReason")),
    }


def normalize_skill_list(items: Any, default_role: str) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    for item in ensure_list(items):
        rec = normalize_skill_record(item, default_role)
        if any(rec.values()):
            result.append(rec)
    return result


def _thinking_for_role(role_key: str, attempt_no: int, base_thinking: str) -> str:
    if attempt_no > 1:
        return "xhigh"
    if role_key.startswith("dev-"):
        return "xhigh"
    return base_thinking


def run_role_execution(
    *,
    role_key: str,
    requires_acp: bool,
    run_id: str,
    agent_id: str,
    prompt: str,
    timeout: int,
    thinking: str,
    session_id: str,
    reset_session: bool,
    attempt_no: int = 1,
    subagent_idle_timeout: int = DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS,
) -> Tuple[bool, Dict[str, Any], str, str]:
    max_rounds = 2
    round_no = 0
    current_prompt = prompt
    current_timeout = int(timeout)
    current_reset_session = bool(reset_session)
    role_budget_seconds = max(
        45,
        effective_role_subprocess_timeout(timeout) * max_rounds + 10,
    )
    role_start = time.monotonic()

    while round_no < max_rounds:
        elapsed = int(time.monotonic() - role_start)
        remaining_budget = role_budget_seconds - elapsed
        if remaining_budget <= 0:
            prefix = "acp_unavailable" if requires_acp else "agent_timeout"
            return False, {}, f"{prefix}: role execution budget exceeded ({role_budget_seconds}s)", "acp" if requires_acp else "agent"
        round_no += 1
        call_timeout = max(1, min(current_timeout, remaining_budget))
        idle_timeout = max(1, int(subagent_idle_timeout))
        if idle_timeout > 0:
            call_timeout = min(call_timeout, idle_timeout)

        if requires_acp:
            ok, parsed, err = run_via_acp(
                run_id=run_id,
                role_key=role_key,
                prompt=current_prompt,
                timeout=call_timeout,
                reset_session=current_reset_session,
            )
            path = "acp"
        else:
            effective_session_id = _clean_str(session_id) or derive_agent_session_key(run_id, role_key, attempt_no)
            ok, parsed, err = run_via_agent(
                agent_id=agent_id,
                prompt=current_prompt,
                timeout=call_timeout,
                thinking=thinking,
                session_id=effective_session_id,
            )
            path = "agent"

        if ok:
            return True, parsed, "", path

        if round_no < max_rounds and _is_retryable_role_error(err):
            current_prompt = _tighten_prompt_for_retry(current_prompt, err)
            current_timeout = min(
                MAX_ROLE_RETRY_TIMEOUT_SECONDS,
                max(current_timeout + 10, int(current_timeout * 1.5)),
            )
            current_reset_session = False
            continue

        return False, parsed, err, path

    return False, {}, "role_execution_unreachable", "acp" if requires_acp else "agent"


def _safe_model(parsed: Dict[str, Any]) -> Dict[str, Any]:
    data = parsed.get("modelJson") if isinstance(parsed, dict) else {}
    return data if isinstance(data, dict) else {}


def _merge_unique_str(*lists: Any) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for values in lists:
        for item in ensure_list(values):
            text = _clean_str(item)
            if text and text not in seen:
                seen.add(text)
                out.append(text)
    return out


def _first_dict(*values: Any) -> Dict[str, Any]:
    for value in values:
        if isinstance(value, dict) and value:
            return dict(value)
    return {}


def run_squad_cycle(
    *,
    squad_assignment: Dict[str, Any],
    mission: Dict[str, Any],
    task_profile: Dict[str, Any],
    freshness_policy: Dict[str, Any],
    execution_attestation: Dict[str, str],
    run_id: str,
    agent_id: str,
    timeout: int,
    base_thinking: str,
    session_id: str,
    attempt_no: int,
    failed_checks: List[str],
    heartbeat_log: List[Dict[str, Any]] | None = None,
    progress_tracker: ProgressTracker | None = None,
    subagent_idle_timeout: int = DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS,
) -> Tuple[Dict[str, Any], List[str], str]:
    squad_name = _clean_str(squad_assignment.get("name"))
    maker_key = _clean_str(squad_assignment.get("makerKey"))
    reviewer_key = _clean_str(squad_assignment.get("reviewerKey"))
    requires_acp = bool(squad_assignment.get("requiresACP"))

    packet: Dict[str, Any] = {
        "squad": squad_name,
        "makerKey": maker_key,
        "reviewerKey": reviewer_key,
        "status": "escalate_to_main",
        "makerOutput": {},
        "reviewVerdict": {"status": "escalate_to_main", "requiredChanges": [], "reason": "not_executed"},
        "skillPlan": [],
        "skillsUsed": [],
        "skillUseAssessment": {},
        "evidenceIndex": [],
        "residualRisks": [],
        "nextActions": [],
        "handoffSummary": "",
        "executionPath": "acp" if requires_acp else "agent",
        "acpSession": {"maker": {}, "reviewer": {}},
        "runtimeErrors": [],
        "phaseTimeline": [],
        "heartbeatEvents": [],
        "freshnessAudit": {},
        "historyVersionFusion": {},
    }

    local_failures: List[str] = []
    blocking_reason = ""

    def mark_phase(phase: str, status: str) -> None:
        packet["phaseTimeline"].append({"phase": phase, "status": status})
        role = ""
        actor = "main"
        if phase in {"MakerDraft", "Rework"}:
            actor = maker_key
            role = "maker"
        elif phase in {"ReviewerGate", "ReviewerRecheck"}:
            actor = reviewer_key
            role = "reviewer"
        elif phase in {"GroupVerdict", "EmitGroupPacket"}:
            actor = reviewer_key or maker_key or "main"
            role = "reviewer"

        event = {
            "at": now_iso(),
            "actor": actor,
            "scope": "squad",
            "phase": phase,
            "status": status,
            "attemptNo": attempt_no,
            "squad": squad_name,
            "role": role,
            "details": "",
        }
        packet["heartbeatEvents"].append(event)
        emit_heartbeat(
            heartbeat_log,
            actor=actor,
            phase=phase,
            status=status,
            scope="squad",
            attempt_no=attempt_no,
            squad=squad_name,
            role=role,
            progress_tracker=progress_tracker,
        )

    def fail_with(role: str, error: str) -> Tuple[Dict[str, Any], List[str], str]:
        nonlocal blocking_reason
        packet["status"] = "escalate_to_main"
        packet["reviewVerdict"] = {
            "status": "escalate_to_main",
            "requiredChanges": [],
            "reason": f"{role} failed: {error}",
        }
        packet["runtimeErrors"].append(error)
        local_failures.append(error)
        prefix = _clean_str(error).split(":", 1)[0]
        if prefix in ACP_BLOCKING_REASONS:
            blocking_reason = prefix
        elif prefix in {"agent_timeout", "agent_runtime_error", "agent_parse_error", "agent_non_json"}:
            blocking_reason = prefix
        return packet, local_failures, blocking_reason

    mark_phase("SquadStart", "completed")

    maker_prompt = build_role_prompt(
        role_key=maker_key,
        squad_name=squad_name,
        phase="MakerDraft",
        mission=mission,
        task_profile=task_profile,
        squad_assignment=squad_assignment,
        freshness_policy=freshness_policy,
        execution_attestation=execution_attestation,
        attempt_no=attempt_no,
        failed_checks=failed_checks,
    )

    mark_phase("MakerDraft", "submitted")
    maker_ok, maker_parsed, maker_err, maker_path = run_role_execution(
        role_key=maker_key,
        requires_acp=requires_acp,
        run_id=run_id,
        agent_id=agent_id,
        prompt=maker_prompt,
        timeout=timeout,
        thinking=_thinking_for_role(maker_key, attempt_no, base_thinking),
        session_id=session_id,
        reset_session=(attempt_no == 1),
        attempt_no=attempt_no,
        subagent_idle_timeout=subagent_idle_timeout,
    )
    if not maker_ok:
        mark_phase("MakerDraft", "failed")
        return fail_with(maker_key, maker_err)

    mark_phase("MakerDraft", "completed")
    maker_model = _safe_model(maker_parsed)
    maker_output = _first_dict(maker_model.get("MakerOutput"), maker_model.get("makerOutput"), maker_model)
    packet["makerOutput"] = maker_output
    packet["skillPlan"] = normalize_skill_list(maker_model.get("SkillPlan"), "maker")
    packet["skillsUsed"] = normalize_skill_list(maker_model.get("SkillsUsed"), "maker")
    packet["evidenceIndex"] = ensure_list(maker_model.get("EvidenceIndex"))
    packet["residualRisks"] = ensure_list(maker_model.get("ResidualRisks"))
    packet["nextActions"] = ensure_list(maker_model.get("NextActions"))
    packet["handoffSummary"] = _clean_str(maker_model.get("HandoffSummary") or maker_model.get("handoffSummary"))
    packet["freshnessAudit"] = normalize_freshness_audit(maker_model.get("FreshnessAudit"))
    packet["historyVersionFusion"] = normalize_history_version_fusion(maker_model.get("HistoryVersionFusion"))

    if maker_path == "acp":
        packet["acpSession"]["maker"] = maker_parsed.get("acpSession", {})

    reviewer_prompt = build_role_prompt(
        role_key=reviewer_key,
        squad_name=squad_name,
        phase="ReviewerGate",
        mission=mission,
        task_profile=task_profile,
        squad_assignment=squad_assignment,
        freshness_policy=freshness_policy,
        execution_attestation=execution_attestation,
        attempt_no=attempt_no,
        failed_checks=failed_checks,
        maker_output=maker_output,
    )

    mark_phase("ReviewerGate", "submitted")
    reviewer_ok, reviewer_parsed, reviewer_err, reviewer_path = run_role_execution(
        role_key=reviewer_key,
        requires_acp=requires_acp,
        run_id=run_id,
        agent_id=agent_id,
        prompt=reviewer_prompt,
        timeout=timeout,
        thinking=_thinking_for_role(reviewer_key, attempt_no, base_thinking),
        session_id=session_id,
        reset_session=(attempt_no == 1),
        attempt_no=attempt_no,
        subagent_idle_timeout=subagent_idle_timeout,
    )
    if not reviewer_ok:
        mark_phase("ReviewerGate", "failed")
        return fail_with(reviewer_key, reviewer_err)
    mark_phase("ReviewerGate", "completed")

    reviewer_model = _safe_model(reviewer_parsed)
    packet["skillsUsed"].extend(normalize_skill_list(reviewer_model.get("SkillsUsed"), "reviewer"))
    packet["skillUseAssessment"] = _first_dict(reviewer_model.get("SkillUseAssessment"), reviewer_model.get("skillUseAssessment"))

    if reviewer_path == "acp":
        packet["acpSession"]["reviewer"] = reviewer_parsed.get("acpSession", {})

    verdict = normalize_review_verdict(reviewer_model.get("ReviewVerdict") or reviewer_model.get("reviewVerdict"))

    if verdict["status"] == "approved":
        mark_phase("GroupVerdict", "approved")
        packet["status"] = "approved"
        packet["reviewVerdict"] = verdict
        mark_phase("EmitGroupPacket", "completed")
        return packet, local_failures, blocking_reason

    if verdict["status"] == "rejected_with_required_changes":
        mark_phase("Rework", "submitted")
        rework_prompt = build_role_prompt(
            role_key=maker_key,
            squad_name=squad_name,
            phase="Rework",
            mission=mission,
            task_profile=task_profile,
            squad_assignment=squad_assignment,
            freshness_policy=freshness_policy,
            execution_attestation=execution_attestation,
            attempt_no=attempt_no,
            failed_checks=failed_checks,
            required_changes=verdict.get("requiredChanges", []),
        )
        rework_ok, rework_parsed, rework_err, rework_path = run_role_execution(
            role_key=maker_key,
            requires_acp=requires_acp,
            run_id=run_id,
            agent_id=agent_id,
            prompt=rework_prompt,
            timeout=timeout,
            thinking="xhigh",
            session_id=session_id,
            reset_session=False,
            attempt_no=attempt_no,
            subagent_idle_timeout=subagent_idle_timeout,
        )
        if not rework_ok:
            mark_phase("Rework", "failed")
            return fail_with(maker_key, rework_err)

        mark_phase("Rework", "completed")
        rework_model = _safe_model(rework_parsed)
        rework_output = _first_dict(rework_model.get("MakerOutput"), rework_model.get("makerOutput"), rework_model)
        packet["makerOutput"] = rework_output
        packet["skillPlan"] = normalize_skill_list(rework_model.get("SkillPlan"), "maker")
        packet["skillsUsed"].extend(normalize_skill_list(rework_model.get("SkillsUsed"), "maker"))
        packet["evidenceIndex"] = ensure_list(rework_model.get("EvidenceIndex")) or packet["evidenceIndex"]
        packet["residualRisks"] = ensure_list(rework_model.get("ResidualRisks")) or packet["residualRisks"]
        packet["nextActions"] = ensure_list(rework_model.get("NextActions")) or packet["nextActions"]
        packet["freshnessAudit"] = normalize_freshness_audit(rework_model.get("FreshnessAudit") or packet["freshnessAudit"])
        packet["historyVersionFusion"] = normalize_history_version_fusion(rework_model.get("HistoryVersionFusion") or packet["historyVersionFusion"])

        if rework_path == "acp":
            packet["acpSession"]["maker"] = rework_parsed.get("acpSession", packet["acpSession"].get("maker", {}))

        recheck_prompt = build_role_prompt(
            role_key=reviewer_key,
            squad_name=squad_name,
            phase="ReviewerRecheck",
            mission=mission,
            task_profile=task_profile,
            squad_assignment=squad_assignment,
            freshness_policy=freshness_policy,
            execution_attestation=execution_attestation,
            attempt_no=attempt_no,
            failed_checks=failed_checks,
            maker_output=rework_output,
        )
        mark_phase("ReviewerRecheck", "submitted")
        recheck_ok, recheck_parsed, recheck_err, recheck_path = run_role_execution(
            role_key=reviewer_key,
            requires_acp=requires_acp,
            run_id=run_id,
            agent_id=agent_id,
            prompt=recheck_prompt,
            timeout=timeout,
            thinking="xhigh",
            session_id=session_id,
            reset_session=False,
            attempt_no=attempt_no,
            subagent_idle_timeout=subagent_idle_timeout,
        )
        if not recheck_ok:
            mark_phase("ReviewerRecheck", "failed")
            return fail_with(reviewer_key, recheck_err)
        mark_phase("ReviewerRecheck", "completed")

        recheck_model = _safe_model(recheck_parsed)
        packet["skillsUsed"].extend(normalize_skill_list(recheck_model.get("SkillsUsed"), "reviewer"))
        packet["skillUseAssessment"] = _first_dict(recheck_model.get("SkillUseAssessment"), recheck_model.get("skillUseAssessment"), packet["skillUseAssessment"])
        if recheck_path == "acp":
            packet["acpSession"]["reviewer"] = recheck_parsed.get("acpSession", packet["acpSession"].get("reviewer", {}))

        verdict2 = normalize_review_verdict(recheck_model.get("ReviewVerdict") or recheck_model.get("reviewVerdict"))
        if verdict2["status"] == "approved":
            packet["status"] = "approved"
            packet["reviewVerdict"] = verdict2
            mark_phase("GroupVerdict", "approved")
            mark_phase("EmitGroupPacket", "completed")
            return packet, local_failures, blocking_reason

        packet["status"] = "escalate_to_main"
        packet["reviewVerdict"] = verdict2
        mark_phase("GroupVerdict", "escalate_to_main")
        mark_phase("EmitGroupPacket", "completed")
        local_failures.append(f"{squad_name}: reviewer recheck not approved")
        return packet, local_failures, blocking_reason

    packet["status"] = "escalate_to_main"
    packet["reviewVerdict"] = verdict
    mark_phase("GroupVerdict", "escalate_to_main")
    mark_phase("EmitGroupPacket", "completed")
    local_failures.append(f"{squad_name}: reviewer escalated")
    return packet, local_failures, blocking_reason


def run_squads(
    *,
    mission: Dict[str, Any],
    task_profile: Dict[str, Any],
    squad_plan: Dict[str, Any],
    freshness_policy: Dict[str, Any],
    execution_attestation: Dict[str, str],
    run_id: str,
    agent_id: str,
    timeout: int,
    base_thinking: str,
    session_id: str,
    attempt_no: int,
    failed_checks: List[str],
    heartbeat_log: List[Dict[str, Any]] | None = None,
    progress_tracker: ProgressTracker | None = None,
    subagent_idle_timeout: int = DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS,
) -> Tuple[List[Dict[str, Any]], List[str], str]:
    packets: List[Dict[str, Any]] = []
    failures: List[str] = []
    blocking_reason = ""

    for batch_idx, batch in enumerate(build_execution_batches(squad_plan, max_parallel=3), start=1):
        emit_heartbeat(
            heartbeat_log,
            actor="main",
            phase="RunSquads",
            status="batch_submitted",
            scope="main",
            attempt_no=attempt_no,
            details=f"batch={batch_idx}, size={len(batch)}",
            progress_tracker=progress_tracker,
        )
        for assignment in batch:
            packet, local_failures, local_block = run_squad_cycle(
                squad_assignment=assignment,
                mission=mission,
                task_profile=task_profile,
                freshness_policy=freshness_policy,
                execution_attestation=execution_attestation,
                run_id=run_id,
                agent_id=agent_id,
                timeout=timeout,
                base_thinking=base_thinking,
                session_id=session_id,
                attempt_no=attempt_no,
                failed_checks=failed_checks,
                heartbeat_log=heartbeat_log,
                progress_tracker=progress_tracker,
                subagent_idle_timeout=subagent_idle_timeout,
            )
            packets.append(packet)
            failures.extend(local_failures)
            if local_block and not blocking_reason:
                blocking_reason = local_block

    return packets, failures, blocking_reason


def assess_relevant_skill_use(packet: Dict[str, Any]) -> Dict[str, Any]:
    skills = normalize_skill_list(packet.get("skillsUsed"), "maker")
    assessment = packet.get("skillUseAssessment") if isinstance(packet.get("skillUseAssessment"), dict) else {}

    problems: List[str] = []
    material_use = False
    justified_skip = False

    if not skills:
        problems.append("skillsUsed missing")

    for idx, item in enumerate(skills, start=1):
        if not item["name"]:
            problems.append(f"skillsUsed#{idx} missing name")
        if not item["role"]:
            problems.append(f"skillsUsed#{idx} missing role")
        if not item["relevance_reason"]:
            problems.append(f"skillsUsed#{idx} missing relevance_reason")
        if not item["impact_if_used"] and not item["not_used_reason"]:
            problems.append(f"skillsUsed#{idx} missing impact_if_used or not_used_reason")

        if item["not_used_reason"]:
            if item["not_used_reason"] not in ALLOWED_NOT_USED_REASONS:
                problems.append(f"skillsUsed#{idx} invalid not_used_reason={item['not_used_reason']}")
            else:
                justified_skip = True
        elif item["impact_if_used"]:
            material_use = True

    reviewer_verdict = _clean_str(assessment.get("reviewerVerdict") or assessment.get("verdict")).lower()
    reviewer_ok = reviewer_verdict not in {"", "inadequate", "failed", "reject", "rejected"}
    if not reviewer_ok:
        problems.append("reviewer marked skill usage inadequate")

    passed = not problems and reviewer_ok and (material_use or justified_skip)
    details = "ok" if passed else "; ".join(problems)
    return {
        "name": "RelevantSkillUse",
        "passed": passed,
        "details": details,
    }


def validate_research_packet(packet: Dict[str, Any]) -> List[Dict[str, Any]]:
    maker = packet.get("makerOutput") if isinstance(packet.get("makerOutput"), dict) else {}
    alternatives = [item for item in ensure_list(maker.get("Alternatives")) if item]
    evidence_table = [item for item in ensure_list(maker.get("EvidenceTable")) if isinstance(item, dict)]
    unknowns = [item for item in ensure_list(maker.get("Unknowns")) if item]

    tag_ok = False
    for row in evidence_table:
        tag = _clean_str(row.get("claimType") or row.get("tag") or row.get("type")).lower()
        if tag in {"evidence", "inference", "guess"}:
            tag_ok = True
            break

    checks = [
        {
            "name": "ResearchGate.DecisionQuestion",
            "passed": bool(_clean_str(maker.get("DecisionQuestion"))),
            "details": "ok" if _clean_str(maker.get("DecisionQuestion")) else "DecisionQuestion missing",
        },
        {
            "name": "ResearchGate.Alternatives",
            "passed": len(alternatives) >= 2,
            "details": f"alternatives={len(alternatives)}",
        },
        {
            "name": "ResearchGate.EvidenceTable",
            "passed": bool(evidence_table) and tag_ok,
            "details": "ok" if evidence_table and tag_ok else "EvidenceTable missing or no evidence/inference/guess tags",
        },
        {
            "name": "ResearchGate.Counterargument",
            "passed": bool(_clean_str(maker.get("Counterargument"))),
            "details": "ok" if _clean_str(maker.get("Counterargument")) else "Counterargument missing",
        },
        {
            "name": "ResearchGate.Unknowns",
            "passed": bool(unknowns),
            "details": "ok" if unknowns else "Unknowns missing",
        },
        {
            "name": "ResearchGate.Confidence",
            "passed": bool(_clean_str(maker.get("Confidence"))),
            "details": "ok" if _clean_str(maker.get("Confidence")) else "Confidence missing",
        },
    ]
    return checks


def _content_subtype_checks(subtype: str | None, maker: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    if not subtype:
        return checks

    subtype = _clean_str(subtype)
    publish = maker.get("PublishPackage") if isinstance(maker.get("PublishPackage"), dict) else {}
    hooks = [item for item in ensure_list(maker.get("Hooks")) if item]
    claim_ledger = ensure_list(maker.get("ClaimLedger"))

    if subtype == "video_script":
        checks.extend(
            [
                {
                    "name": "ContentGate.Subtype.video_script.hooks",
                    "passed": len(hooks) >= 3,
                    "details": f"hooks={len(hooks)}",
                },
                {
                    "name": "ContentGate.Subtype.video_script.beat_sheet",
                    "passed": bool(_clean_str(maker.get("BeatSheet")) or maker.get("BeatSheet")),
                    "details": "ok" if maker.get("BeatSheet") else "BeatSheet missing",
                },
                {
                    "name": "ContentGate.Subtype.video_script.cta",
                    "passed": bool(_clean_str(maker.get("CTA")) or _clean_str(publish.get("CTA"))),
                    "details": "ok" if (_clean_str(maker.get("CTA")) or _clean_str(publish.get("CTA"))) else "CTA missing",
                },
                {
                    "name": "ContentGate.Subtype.video_script.claim_ledger",
                    "passed": bool(claim_ledger),
                    "details": "ok" if claim_ledger else "ClaimLedger missing",
                },
            ]
        )

    if subtype == "landing_page":
        checks.extend(
            [
                {
                    "name": "ContentGate.Subtype.landing_page.headline",
                    "passed": bool(_clean_str(publish.get("Headline")) or _clean_str(maker.get("Headline"))),
                    "details": "ok" if (_clean_str(publish.get("Headline")) or _clean_str(maker.get("Headline"))) else "Headline missing",
                },
                {
                    "name": "ContentGate.Subtype.landing_page.subheadline",
                    "passed": bool(_clean_str(publish.get("Subheadline")) or _clean_str(maker.get("Subheadline"))),
                    "details": "ok" if (_clean_str(publish.get("Subheadline")) or _clean_str(maker.get("Subheadline"))) else "Subheadline missing",
                },
                {
                    "name": "ContentGate.Subtype.landing_page.proof_block",
                    "passed": bool(_clean_str(publish.get("ProofBlock")) or maker.get("ProofBlock")),
                    "details": "ok" if (_clean_str(publish.get("ProofBlock")) or maker.get("ProofBlock")) else "ProofBlock missing",
                },
                {
                    "name": "ContentGate.Subtype.landing_page.objection_handling",
                    "passed": bool(_clean_str(publish.get("ObjectionHandling")) or maker.get("ObjectionHandling")),
                    "details": "ok" if (_clean_str(publish.get("ObjectionHandling")) or maker.get("ObjectionHandling")) else "ObjectionHandling missing",
                },
                {
                    "name": "ContentGate.Subtype.landing_page.cta_hierarchy",
                    "passed": bool(_clean_str(publish.get("CTAHierarchy")) or maker.get("CTAHierarchy")),
                    "details": "ok" if (_clean_str(publish.get("CTAHierarchy")) or maker.get("CTAHierarchy")) else "CTAHierarchy missing",
                },
            ]
        )

    if subtype == "social_post":
        checks.extend(
            [
                {
                    "name": "ContentGate.Subtype.social_post.hook",
                    "passed": bool(_clean_str(maker.get("Hook"))),
                    "details": "ok" if _clean_str(maker.get("Hook")) else "Hook missing",
                },
                {
                    "name": "ContentGate.Subtype.social_post.body",
                    "passed": bool(_clean_str(maker.get("Body"))),
                    "details": "ok" if _clean_str(maker.get("Body")) else "Body missing",
                },
                {
                    "name": "ContentGate.Subtype.social_post.cta",
                    "passed": bool(_clean_str(maker.get("CTA"))),
                    "details": "ok" if _clean_str(maker.get("CTA")) else "CTA missing",
                },
            ]
        )

    if subtype == "ad_copy":
        checks.extend(
            [
                {
                    "name": "ContentGate.Subtype.ad_copy.headline",
                    "passed": bool(_clean_str(maker.get("Headline"))),
                    "details": "ok" if _clean_str(maker.get("Headline")) else "Headline missing",
                },
                {
                    "name": "ContentGate.Subtype.ad_copy.body",
                    "passed": bool(_clean_str(maker.get("Body"))),
                    "details": "ok" if _clean_str(maker.get("Body")) else "Body missing",
                },
                {
                    "name": "ContentGate.Subtype.ad_copy.cta",
                    "passed": bool(_clean_str(maker.get("CTA"))),
                    "details": "ok" if _clean_str(maker.get("CTA")) else "CTA missing",
                },
            ]
        )

    if subtype == "blog_article":
        checks.extend(
            [
                {
                    "name": "ContentGate.Subtype.blog_article.title",
                    "passed": bool(_clean_str(maker.get("Title"))),
                    "details": "ok" if _clean_str(maker.get("Title")) else "Title missing",
                },
                {
                    "name": "ContentGate.Subtype.blog_article.body",
                    "passed": bool(_clean_str(maker.get("Draft")) or maker.get("Sections")),
                    "details": "ok" if (_clean_str(maker.get("Draft")) or maker.get("Sections")) else "Draft/Sections missing",
                },
                {
                    "name": "ContentGate.Subtype.blog_article.cta",
                    "passed": bool(_clean_str(maker.get("CTA"))),
                    "details": "ok" if _clean_str(maker.get("CTA")) else "CTA missing",
                },
            ]
        )

    if subtype == "email_sequence":
        emails = ensure_list(maker.get("Emails"))
        checks.extend(
            [
                {
                    "name": "ContentGate.Subtype.email_sequence.emails",
                    "passed": len(emails) >= 3,
                    "details": f"emails={len(emails)}",
                },
                {
                    "name": "ContentGate.Subtype.email_sequence.cta",
                    "passed": bool(_clean_str(maker.get("CTA"))),
                    "details": "ok" if _clean_str(maker.get("CTA")) else "CTA missing",
                },
            ]
        )

    return checks


def validate_content_packet(packet: Dict[str, Any], content_subtype: str | None) -> List[Dict[str, Any]]:
    maker = packet.get("makerOutput") if isinstance(packet.get("makerOutput"), dict) else {}
    brief = maker.get("ContentBrief") if isinstance(maker.get("ContentBrief"), dict) else {}
    angle_options = [item for item in ensure_list(maker.get("AngleOptions")) if item]
    claim_ledger = [item for item in ensure_list(maker.get("ClaimLedger")) if item]

    platform = _clean_str(brief.get("platform"))
    audience = _clean_str(brief.get("audience"))
    goal = _clean_str(brief.get("goal"))
    outline_or_beat = maker.get("Outline") or maker.get("BeatSheet")
    cta = _clean_str(maker.get("CTA"))
    publishable = maker.get("PublishPackage") if isinstance(maker.get("PublishPackage"), dict) else {}

    checks = [
        {
            "name": "ContentGate.ContentBrief",
            "passed": bool(platform and audience and goal),
            "details": "ok" if (platform and audience and goal) else "ContentBrief needs platform/audience/goal",
        },
        {
            "name": "ContentGate.AngleOptions",
            "passed": len(angle_options) >= 3,
            "details": f"angleOptions={len(angle_options)}",
        },
        {
            "name": "ContentGate.Structure",
            "passed": bool(outline_or_beat),
            "details": "ok" if outline_or_beat else "Outline or BeatSheet missing",
        },
        {
            "name": "ContentGate.ClaimLedger",
            "passed": bool(claim_ledger),
            "details": "ok" if claim_ledger else "ClaimLedger missing",
        },
        {
            "name": "ContentGate.CTA",
            "passed": bool(cta or _clean_str(publishable.get("CTA"))),
            "details": "ok" if (cta or _clean_str(publishable.get("CTA"))) else "CTA missing",
        },
        {
            "name": "ContentGate.Publishability",
            "passed": bool(publishable),
            "details": "ok" if publishable else "PublishPackage missing",
        },
    ]
    checks.extend(_content_subtype_checks(content_subtype, maker))
    return checks


def validate_development_packet(packet: Dict[str, Any], run_id: str, requires_acp: bool) -> List[Dict[str, Any]]:
    maker = packet.get("makerOutput") if isinstance(packet.get("makerOutput"), dict) else {}
    review = packet.get("reviewVerdict") if isinstance(packet.get("reviewVerdict"), dict) else {}
    checks = [
        {
            "name": "DevelopmentGate.ImplementationPlan",
            "passed": bool(_clean_str(maker.get("ImplementationPlan"))),
            "details": "ok" if _clean_str(maker.get("ImplementationPlan")) else "ImplementationPlan missing",
        },
        {
            "name": "DevelopmentGate.PatchSummary",
            "passed": bool(_clean_str(maker.get("PatchSummary"))),
            "details": "ok" if _clean_str(maker.get("PatchSummary")) else "PatchSummary missing",
        },
        {
            "name": "DevelopmentGate.TestSummary",
            "passed": bool(_clean_str(maker.get("TestSummary"))),
            "details": "ok" if _clean_str(maker.get("TestSummary")) else "TestSummary missing",
        },
        {
            "name": "DevelopmentGate.RegressionRisks",
            "passed": bool(ensure_list(maker.get("RegressionRisks")) or _clean_str(maker.get("RegressionRisks"))),
            "details": "ok" if (ensure_list(maker.get("RegressionRisks")) or _clean_str(maker.get("RegressionRisks"))) else "RegressionRisks missing",
        },
        {
            "name": "DevelopmentGate.ReviewVerdict",
            "passed": _clean_str(review.get("status")) in REVIEWER_VERDICTS,
            "details": "ok" if _clean_str(review.get("status")) in REVIEWER_VERDICTS else "ReviewVerdict missing or invalid",
        },
    ]

    if requires_acp:
        path_ok = _clean_str(packet.get("executionPath")) == "acp"
        maker_session = packet.get("acpSession", {}).get("maker", {}) if isinstance(packet.get("acpSession"), dict) else {}
        reviewer_session = packet.get("acpSession", {}).get("reviewer", {}) if isinstance(packet.get("acpSession"), dict) else {}
        maker_key = _clean_str(packet.get("makerKey"))
        reviewer_key = _clean_str(packet.get("reviewerKey"))
        maker_session_key = _clean_str(maker_session.get("sessionKey"))
        reviewer_session_key = _clean_str(reviewer_session.get("sessionKey"))

        checks.extend(
            [
                {
                    "name": "DevelopmentGate.AcpPath",
                    "passed": path_ok,
                    "details": "ok" if path_ok else f"executionPath={packet.get('executionPath')}",
                },
                {
                    "name": "DevelopmentGate.AcpMakerSession",
                    "passed": bool(maker_session_key and run_id in maker_session_key and maker_key in maker_session_key),
                    "details": "ok" if (maker_session_key and run_id in maker_session_key and maker_key in maker_session_key) else f"maker session invalid: {maker_session_key}",
                },
                {
                    "name": "DevelopmentGate.AcpReviewerSession",
                    "passed": bool(reviewer_session_key and run_id in reviewer_session_key and reviewer_key in reviewer_session_key),
                    "details": "ok" if (reviewer_session_key and run_id in reviewer_session_key and reviewer_key in reviewer_session_key) else f"reviewer session invalid: {reviewer_session_key}",
                },
            ]
        )

    return checks


def evaluate_task_specific_checks(
    *,
    task_profile: Dict[str, Any],
    squad_plan: Dict[str, Any],
    group_packets: List[Dict[str, Any]],
    run_id: str,
) -> Dict[str, Any]:
    by_squad = {
        _clean_str(item.get("squad")): item
        for item in group_packets
        if isinstance(item, dict) and _clean_str(item.get("squad"))
    }

    checks: List[Dict[str, Any]] = []
    task_scores: Dict[str, int] = {}

    for squad in ensure_list(squad_plan.get("squads")):
        if not isinstance(squad, dict):
            continue
        name = _clean_str(squad.get("name"))
        packet = by_squad.get(name)
        if not packet:
            checks.append(
                {
                    "name": f"{name}.GroupPacket",
                    "passed": False,
                    "details": "GroupPacket missing",
                }
            )
            task_scores[name] = 0
            continue

        local_checks: List[Dict[str, Any]] = []
        if name == "research":
            local_checks.extend(validate_research_packet(packet))
        elif name == "content":
            local_checks.extend(validate_content_packet(packet, _clean_str(task_profile.get("contentSubtype")) or None))
        elif name == "development":
            local_checks.extend(validate_development_packet(packet, run_id, requires_acp=bool(squad.get("requiresACP"))))

        local_pass = all(bool(item.get("passed")) for item in local_checks)
        task_scores[name] = 20 if local_pass else 10
        checks.extend(local_checks)

    passed = all(bool(item.get("passed")) for item in checks)
    return {
        "passed": passed,
        "checks": checks,
        "taskSpecificScores": task_scores,
    }


def _aggregate_evidence_sources(group_packets: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    sources: List[Dict[str, str]] = []
    for packet in group_packets:
        if not isinstance(packet, dict):
            continue
        for item in ensure_list(packet.get("evidenceIndex")):
            if not isinstance(item, dict):
                continue
            source = {
                "source": _clean_str(item.get("source")),
                "publishedAt": _clean_str(item.get("publishedAt")),
                "retrievedAt": _clean_str(item.get("retrievedAt")),
                "version": _clean_str(item.get("version")),
                "reliability": _clean_str(item.get("reliability")),
                "crossCheck": _clean_str(item.get("crossCheck")),
                "sourceType": _clean_str(item.get("sourceType")),
                "url": _clean_str(item.get("url")),
            }
            if source["source"] or source["url"]:
                sources.append(source)

    if not sources:
        return []

    unique: List[Dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for source in sources:
        key = (source["source"].lower(), source["url"].lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(source)
    return unique


def _aggregate_freshness_audit(
    task_profile: Dict[str, Any],
    group_packets: List[Dict[str, Any]],
) -> Dict[str, Any]:
    seed: Dict[str, Any] = {}
    for packet in group_packets:
        if not isinstance(packet, dict):
            continue
        candidate = normalize_freshness_audit(packet.get("freshnessAudit"))
        if candidate.get("asOfDate"):
            seed = candidate
            break

    if not seed:
        today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        seed = {
            "asOfDate": today,
            "historicalBaseline": "",
            "versionBaseline": "",
            "networkStatus": "online",
            "sources": [],
        }

    seed["sources"] = _aggregate_evidence_sources(group_packets)
    if _external_fact_required(task_profile) and not _clean_str(seed.get("historicalBaseline")):
        seed["historicalBaseline"] = "latest + history"
    if _external_fact_required(task_profile) and not _clean_str(seed.get("versionBaseline")):
        seed["versionBaseline"] = "versioned sources"
    if not _clean_str(seed.get("networkStatus")):
        seed["networkStatus"] = "online"

    return normalize_freshness_audit(seed)


def _aggregate_history_version_fusion(group_packets: List[Dict[str, Any]]) -> Dict[str, str]:
    for packet in group_packets:
        if not isinstance(packet, dict):
            continue
        fusion = normalize_history_version_fusion(packet.get("historyVersionFusion"))
        if any(fusion.values()):
            return fusion

    return {
        "latestSituation": "",
        "historyTrajectory": "",
        "versionDelta": "",
        "realityMapping": "",
    }


def evaluate_common_enforcement(
    *,
    mission: Dict[str, Any],
    task_profile: Dict[str, Any],
    squad_plan: Dict[str, Any],
    group_packets: List[Dict[str, Any]],
    work_units: List[Dict[str, Any]],
    freshness_policy: Dict[str, Any],
    expected_attestation: Dict[str, str],
    returned_attestation: Dict[str, str],
    execution_mode: str,
    run_id: str,
    heartbeat_log: List[Dict[str, Any]] | None = None,
    heartbeat_max_idle_seconds: int = DEFAULT_HEARTBEAT_MAX_IDLE_SECONDS,
    progress_reports: List[Dict[str, Any]] | None = None,
    progress_interval_seconds: int = DEFAULT_PROGRESS_INTERVAL_SECONDS,
    progress_require_final_report: bool = False,
    session_cleanup: Dict[str, Any] | None = None,
    require_session_cleanup: bool = False,
) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    blocking_reason = ""

    packets_by_squad = {
        _clean_str(item.get("squad")): item
        for item in group_packets
        if isinstance(item, dict) and _clean_str(item.get("squad"))
    }

    acp_required_squads = [
        item for item in ensure_list(squad_plan.get("squads")) if isinstance(item, dict) and bool(item.get("requiresACP"))
    ]

    acp_execution_ok = True
    for squad in acp_required_squads:
        packet = packets_by_squad.get(_clean_str(squad.get("name")))
        if not packet or _clean_str(packet.get("executionPath")) != "acp":
            acp_execution_ok = False
            break

    checks.append(
        {
            "name": "AcpExecution",
            "passed": acp_execution_ok,
            "details": "ok" if acp_execution_ok else "development squad must run on ACP",
        }
    )
    if not acp_execution_ok and not blocking_reason:
        blocking_reason = "quality_gate_failed"

    acp_session_ok = True
    for squad in acp_required_squads:
        name = _clean_str(squad.get("name"))
        packet = packets_by_squad.get(name)
        if not isinstance(packet, dict):
            acp_session_ok = False
            continue
        acp_session = packet.get("acpSession") if isinstance(packet.get("acpSession"), dict) else {}
        maker_key = _clean_str(packet.get("makerKey"))
        reviewer_key = _clean_str(packet.get("reviewerKey"))
        maker_session_key = _clean_str(acp_session.get("maker", {}).get("sessionKey"))
        reviewer_session_key = _clean_str(acp_session.get("reviewer", {}).get("sessionKey"))
        if not (run_id in maker_session_key and maker_key in maker_session_key):
            acp_session_ok = False
        if not (run_id in reviewer_session_key and reviewer_key in reviewer_session_key):
            acp_session_ok = False

    checks.append(
        {
            "name": "AcpSessionIsolation",
            "passed": acp_session_ok,
            "details": "ok" if acp_session_ok else "ACP session key must include runId and roleKey",
        }
    )
    if not acp_session_ok and not blocking_reason:
        blocking_reason = "quality_gate_failed"

    execution_mode_ok = _clean_str(execution_mode).lower() in EXECUTION_MODE_REQUIRED
    checks.append(
        {
            "name": "ExecutionMode",
            "passed": execution_mode_ok,
            "details": f"ExecutionMode={execution_mode}",
        }
    )
    if not execution_mode_ok and not blocking_reason:
        blocking_reason = "quality_gate_failed"

    expected_norm = normalize_execution_attestation(expected_attestation)
    returned_norm = normalize_execution_attestation(returned_attestation)
    mismatch: List[str] = []
    for field in ("mode", "cliVersion", "runSignature"):
        if _clean_str(expected_norm.get(field)) != _clean_str(returned_norm.get(field)):
            mismatch.append(field)
    att_ok = not mismatch
    checks.append(
        {
            "name": "ExecutionAttestation",
            "passed": att_ok,
            "details": "ok" if att_ok else f"mismatch fields: {','.join(mismatch)}",
        }
    )
    if not att_ok and not blocking_reason:
        blocking_reason = "quality_gate_failed"

    freshness = _aggregate_freshness_audit(task_profile, group_packets)
    freshness_errors: List[str] = []
    stale_found = False
    source_unreachable = False
    network_status = _clean_str(freshness.get("networkStatus")).lower()
    if network_status != "online":
        freshness_errors.append(f"networkStatus must be online, got: {network_status or 'missing'}")
        blocking_reason = "offline"

    as_of_dt = _parse_iso_datetime(freshness.get("asOfDate", ""))
    if as_of_dt is None:
        freshness_errors.append("asOfDate missing or invalid")

    window_days = int(freshness_policy.get("windowDays", 120))
    for idx, source in enumerate(ensure_list(freshness.get("sources")), start=1):
        if not isinstance(source, dict):
            freshness_errors.append(f"source#{idx} invalid")
            source_unreachable = True
            continue

        missing = [
            field
            for field in (
                "source",
                "publishedAt",
                "retrievedAt",
                "version",
                "reliability",
                "crossCheck",
                "sourceType",
                "url",
            )
            if not _clean_str(source.get(field))
        ]
        if missing:
            freshness_errors.append(f"source#{idx} missing {','.join(missing)}")
            source_unreachable = True

        published_dt = _parse_iso_datetime(source.get("publishedAt", ""))
        retrieved_dt = _parse_iso_datetime(source.get("retrievedAt", ""))
        if as_of_dt is not None and published_dt is not None:
            delta_days = (as_of_dt - published_dt).days
            if delta_days < 0 or delta_days > window_days:
                stale_found = True
                freshness_errors.append(f"source#{idx} publishedAt outside window({window_days}d)")
        elif _clean_str(source.get("publishedAt")):
            freshness_errors.append(f"source#{idx} invalid publishedAt")

        if as_of_dt is not None and retrieved_dt is not None:
            if retrieved_dt < (as_of_dt - dt.timedelta(days=7)):
                stale_found = True
                freshness_errors.append(f"source#{idx} retrievedAt older than asOfDate-7d")
        elif _clean_str(source.get("retrievedAt")):
            freshness_errors.append(f"source#{idx} invalid retrievedAt")

    external_fact_required = _external_fact_required(task_profile)
    min_sources = 3 if external_fact_required else 1
    if len(ensure_list(freshness.get("sources"))) < min_sources:
        freshness_errors.append(f"sources must contain at least {min_sources} items")
        source_unreachable = True

    unique_sources = {
        (_clean_str(item.get("source")).lower(), _clean_str(item.get("url")).lower())
        for item in ensure_list(freshness.get("sources"))
        if isinstance(item, dict)
    }
    if len(unique_sources) < len(ensure_list(freshness.get("sources"))):
        freshness_errors.append("sources must be unique")
        source_unreachable = True

    if external_fact_required:
        if not _clean_str(freshness.get("historicalBaseline")):
            freshness_errors.append("historicalBaseline missing")
        if not _clean_str(freshness.get("versionBaseline")):
            freshness_errors.append("versionBaseline missing")

        primary_count = sum(
            1
            for item in ensure_list(freshness.get("sources"))
            if isinstance(item, dict)
            and _clean_str(item.get("sourceType")).lower() in {"primary", "official", "first-party", "一手", "官方"}
        )
        cross_pass_count = sum(
            1
            for item in ensure_list(freshness.get("sources"))
            if isinstance(item, dict)
            and _clean_str(item.get("crossCheck")).lower() in {"passed", "pass", "true", "yes", "通过"}
        )
        if primary_count < 1:
            freshness_errors.append("at least one primary source is required")
        if cross_pass_count < 1:
            freshness_errors.append("at least one source must have crossCheck=passed")

    checks.append(
        {
            "name": "FreshnessAudit",
            "passed": not freshness_errors,
            "details": "ok" if not freshness_errors else "; ".join(freshness_errors),
        }
    )

    if not blocking_reason:
        if source_unreachable:
            blocking_reason = "source_unreachable"
        elif stale_found:
            blocking_reason = "stale_sources"

    fusion = _aggregate_history_version_fusion(group_packets)
    fusion_missing = [key for key, value in fusion.items() if not value]
    checks.append(
        {
            "name": "HistoryVersionFusion",
            "passed": not fusion_missing,
            "details": "ok" if not fusion_missing else f"missing {','.join(fusion_missing)}",
        }
    )
    if fusion_missing and not blocking_reason:
        blocking_reason = "quality_gate_failed"

    bad_thinking: List[str] = []
    if not work_units:
        bad_thinking.append("WorkUnits missing")
    else:
        for idx, unit in enumerate(work_units, start=1):
            if not isinstance(unit, dict):
                bad_thinking.append(f"workUnit#{idx}:invalid")
                continue
            level = _work_unit_thinking(unit)
            unit_id = _clean_str(unit.get("id")) or f"workUnit#{idx}"
            if level not in STRICT_THINKING_LEVELS:
                bad_thinking.append(f"{unit_id}:{level or 'missing'}")
                continue
            if _is_critical_work_unit(unit) and level != "xhigh":
                bad_thinking.append(f"{unit_id}:critical_requires_xhigh")

    checks.append(
        {
            "name": "CriticalThinking",
            "passed": not bad_thinking,
            "details": "ok" if not bad_thinking else ", ".join(bad_thinking),
        }
    )
    if bad_thinking and not blocking_reason:
        blocking_reason = "quality_gate_failed"

    skill_checks = [assess_relevant_skill_use(packet) for packet in group_packets]
    skill_ok = all(bool(item.get("passed")) for item in skill_checks)
    checks.append(
        {
            "name": "RelevantSkillUse",
            "passed": skill_ok,
            "details": "ok" if skill_ok else "; ".join(item.get("details", "") for item in skill_checks if not item.get("passed")),
        }
    )
    if not skill_ok and not blocking_reason:
        blocking_reason = "quality_gate_failed"

    heartbeat_eval = evaluate_heartbeat_checks(
        heartbeat_log=ensure_list(heartbeat_log),
        squad_plan=squad_plan,
        max_idle_seconds=int(heartbeat_max_idle_seconds),
    )
    checks.extend(ensure_list(heartbeat_eval.get("checks")))
    if not bool(heartbeat_eval.get("passed")) and not blocking_reason:
        blocking_reason = "heartbeat_missing"

    progress_eval = evaluate_progress_checks(
        progress_reports=ensure_list(progress_reports),
        heartbeat_log=ensure_list(heartbeat_log),
        squad_plan=squad_plan,
        interval_seconds=int(progress_interval_seconds),
        allowed_drift_seconds=DEFAULT_PROGRESS_ALLOWED_DRIFT_SECONDS,
        require_final_report=bool(progress_require_final_report),
    )
    checks.extend(ensure_list(progress_eval.get("checks")))
    if not bool(progress_eval.get("passed")):
        blocking_reason = "progress_reporting_failed"

    cleanup_info = session_cleanup if isinstance(session_cleanup, dict) else {}
    cleanup_ok = True
    if require_session_cleanup:
        cleanup_ok = bool(cleanup_info.get("ok"))
    cleanup_details = "skipped"
    if require_session_cleanup:
        if cleanup_ok:
            cleanup_details = "ok"
        else:
            cleanup_details = _clean_str(cleanup_info.get("error")) or _clean_str(cleanup_info.get("stderr")) or "cleanup command failed"

    checks.append(
        {
            "name": "SessionCleanup",
            "passed": cleanup_ok,
            "details": cleanup_details,
        }
    )
    if not cleanup_ok and not blocking_reason:
        blocking_reason = "session_cleanup_failed"

    passed = all(bool(item.get("passed")) for item in checks)
    return {
        "passed": passed,
        "checks": checks,
        "blockingReason": "" if passed else blocking_reason,
        "freshnessAudit": freshness,
        "historyVersionFusion": fusion,
        "heartbeatSummary": {
            "passed": bool(heartbeat_eval.get("passed")),
            "alerts": ensure_list(heartbeat_eval.get("alerts")),
            "actorsSeen": ensure_list(heartbeat_eval.get("actorsSeen")),
            "maxObservedGapSeconds": int(heartbeat_eval.get("maxObservedGapSeconds", 0)),
            "eventCount": len(ensure_list(heartbeat_log)),
            "maxIdleSeconds": int(heartbeat_max_idle_seconds),
        },
        "progressSummary": progress_eval.get("summary", {}),
    }


def build_default_work_units(squad_plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    units: List[Dict[str, Any]] = []
    for squad in ensure_list(squad_plan.get("squads")):
        if not isinstance(squad, dict):
            continue
        name = _clean_str(squad.get("name"))
        maker = _clean_str(squad.get("makerKey"))
        reviewer = _clean_str(squad.get("reviewerKey"))
        requires_acp = bool(squad.get("requiresACP"))

        maker_id = f"{name}-maker"
        reviewer_id = f"{name}-reviewer"
        maker_dep = [f"{_clean_str(dep)}-reviewer" for dep in ensure_list(squad.get("dependsOn")) if _clean_str(dep)]

        units.append(
            {
                "id": maker_id,
                "squad": name,
                "roleKey": maker,
                "critical": requires_acp,
                "dependsOn": maker_dep,
                "thinking": "xhigh" if requires_acp else "high",
            }
        )
        units.append(
            {
                "id": reviewer_id,
                "squad": name,
                "roleKey": reviewer,
                "critical": requires_acp,
                "dependsOn": [maker_id],
                "thinking": "xhigh" if requires_acp else "high",
            }
        )
    return units


def build_state_timeline(start_time: str) -> List[Dict[str, Any]]:
    timeline: List[Dict[str, Any]] = []
    t = dt.datetime.fromisoformat(start_time)
    for idx, state in enumerate(STATE_MACHINE):
        timeline.append(
            {
                "state": state,
                "at": (t + dt.timedelta(seconds=idx)).isoformat(),
                "status": "completed" if state != "RunSquads" else "submitted",
            }
        )
    return timeline


def build_mission_brief(mission: Dict[str, Any], task_profile: Dict[str, Any], squad_plan: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "objective": _clean_str(mission.get("Mission")),
        "context": _clean_str(mission.get("Context")),
        "constraints": _clean_str(mission.get("Constraints")),
        "output": _clean_str(mission.get("Output")),
        "primaryDomain": _clean_str(task_profile.get("primaryDomain")),
        "domains": ensure_list(task_profile.get("domains")),
        "contentSubtype": _clean_str(task_profile.get("contentSubtype")),
        "squads": [_clean_str(item.get("name")) for item in ensure_list(squad_plan.get("squads")) if isinstance(item, dict)],
    }


def summarize_failed_checks(artifact: Dict[str, Any]) -> List[str]:
    failed: List[str] = []
    checks = ensure_list(artifact.get("enforcementChecks"))
    for item in checks:
        if not isinstance(item, dict):
            continue
        if not bool(item.get("passed")):
            name = _clean_str(item.get("name")) or "UnknownCheck"
            detail = _clean_str(item.get("details"))
            failed.append(f"{name}: {detail}" if detail else name)

    verdict = artifact.get("finalVerdict") if isinstance(artifact.get("finalVerdict"), dict) else {}
    if not bool(verdict.get("scorePassed", False)):
        total_score = verdict.get("totalScore", 0)
        failed.append(f"ScoreGate: totalScore={total_score}, need total>=90 and each>=16")
    return failed


def _squad_assignment_from_plan(squad_plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [item for item in ensure_list(squad_plan.get("squads")) if isinstance(item, dict)]


def resolve_final_blocking_reason(
    *,
    quality_gate_passed: bool,
    current_reason: str,
    last_runtime_reason: str,
) -> str:
    if quality_gate_passed:
        return ""
    current = _clean_str(current_reason)
    runtime = _clean_str(last_runtime_reason)
    if runtime and runtime in RUNTIME_BLOCKING_REASONS:
        return runtime
    if runtime and current in {"", "quality_gate_failed"}:
        return runtime
    if current:
        return current
    return "quality_gate_failed"


def build_run_artifact(
    *,
    mission: Dict[str, Any],
    task_profile: Dict[str, Any],
    squad_plan: Dict[str, Any],
    group_packets: List[Dict[str, Any]],
    agent_id: str,
    run_id: str,
    started_at: str,
    freshness_policy: Dict[str, Any],
    execution_attestation: Dict[str, str],
    returned_attestation: Dict[str, str],
    attempts: List[Dict[str, Any]],
    blocking_reason_hint: str,
    heartbeat_log: List[Dict[str, Any]] | None = None,
    heartbeat_config: Dict[str, Any] | None = None,
    progress_reports: List[Dict[str, Any]] | None = None,
    progress_interval_seconds: int = DEFAULT_PROGRESS_INTERVAL_SECONDS,
    progress_require_final_report: bool = False,
    session_cleanup: Dict[str, Any] | None = None,
    require_session_cleanup: bool = False,
) -> Dict[str, Any]:
    mission_brief = build_mission_brief(mission, task_profile, squad_plan)
    work_units = build_default_work_units(squad_plan)
    execution_path = derive_execution_path(squad_plan)

    normalized_heartbeat_log = [item for item in ensure_list(heartbeat_log) if isinstance(item, dict)]
    heartbeat_cfg = heartbeat_config if isinstance(heartbeat_config, dict) else {}
    heartbeat_max_idle = int(heartbeat_cfg.get("maxIdleSeconds", DEFAULT_HEARTBEAT_MAX_IDLE_SECONDS))
    subagent_idle_timeout = int(
        heartbeat_cfg.get("subagentIdleTimeoutSeconds", DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS)
    )

    common = evaluate_common_enforcement(
        mission=mission,
        task_profile=task_profile,
        squad_plan=squad_plan,
        group_packets=group_packets,
        work_units=work_units,
        freshness_policy=freshness_policy,
        expected_attestation=execution_attestation,
        returned_attestation=returned_attestation,
        execution_mode=DEFAULT_EXECUTION_MODE,
        run_id=run_id,
        heartbeat_log=normalized_heartbeat_log,
        heartbeat_max_idle_seconds=heartbeat_max_idle,
        progress_reports=ensure_list(progress_reports),
        progress_interval_seconds=int(progress_interval_seconds),
        progress_require_final_report=bool(progress_require_final_report),
        session_cleanup=session_cleanup,
        require_session_cleanup=bool(require_session_cleanup),
    )

    task_eval = evaluate_task_specific_checks(
        task_profile=task_profile,
        squad_plan=squad_plan,
        group_packets=group_packets,
        run_id=run_id,
    )

    all_checks = ensure_list(common.get("checks")) + ensure_list(task_eval.get("checks"))
    session_cleanup_check = next(
        (
            item
            for item in all_checks
            if isinstance(item, dict) and _clean_str(item.get("name")) == "SessionCleanup"
        ),
        {},
    )
    failed_count = sum(1 for item in all_checks if isinstance(item, dict) and not bool(item.get("passed")))
    if failed_count == 0:
        base_score = 19
    else:
        base_score = max(12, 19 - failed_count)

    dimension_scores = {key: base_score for key in RUBRIC_KEYS}
    total_score = sum(dimension_scores.values())
    score_passed = total_score >= 90 and all(v >= 16 for v in dimension_scores.values())

    gate_passed = bool(common.get("passed")) and bool(task_eval.get("passed"))
    quality_passed = gate_passed and score_passed

    blocking_reason = _clean_str(common.get("blockingReason"))
    if not quality_passed and not blocking_reason:
        blocking_reason = _clean_str(blocking_reason_hint) or "quality_gate_failed"
    if quality_passed:
        blocking_reason = ""

    evidence_index: List[Dict[str, Any]] = []
    residual_risks: List[str] = []
    next_actions: List[str] = []
    for packet in group_packets:
        if not isinstance(packet, dict):
            continue
        evidence_index.extend([item for item in ensure_list(packet.get("evidenceIndex")) if isinstance(item, dict)])
        residual_risks.extend([_clean_str(item) for item in ensure_list(packet.get("residualRisks")) if _clean_str(item)])
        next_actions.extend([_clean_str(item) for item in ensure_list(packet.get("nextActions")) if _clean_str(item)])

    acp_session = {
        _clean_str(packet.get("squad")): packet.get("acpSession")
        for packet in group_packets
        if isinstance(packet, dict) and packet.get("executionPath") == "acp"
    }

    skill_use_summary = []
    for packet in group_packets:
        if not isinstance(packet, dict):
            continue
        skill_use_summary.append(
            {
                "squad": packet.get("squad", ""),
                "assessment": packet.get("skillUseAssessment", {}),
                "skillsUsed": packet.get("skillsUsed", []),
            }
        )

    qc_records = [
        {
            "gate": "CommonGate",
            "passed": bool(common.get("passed")),
            "checks": ensure_list(common.get("checks")),
        },
        {
            "gate": "TaskSpecificGate",
            "passed": bool(task_eval.get("passed")),
            "checks": ensure_list(task_eval.get("checks")),
        },
    ]

    gate_summary = {
        "commonGatePassed": bool(common.get("passed")),
        "taskSpecificGatePassed": bool(task_eval.get("passed")),
        "heartbeatPassed": bool((common.get("heartbeatSummary") or {}).get("passed", False)),
        "progressCadencePassed": bool((common.get("progressSummary") or {}).get("cadencePassed", False)),
        "progressTruthfulnessPassed": bool((common.get("progressSummary") or {}).get("truthfulnessPassed", False)),
        "sessionCleanupPassed": bool(session_cleanup_check.get("passed", not require_session_cleanup)),
        "failedChecks": [
            f"{_clean_str(item.get('name'))}: {_clean_str(item.get('details'))}"
            for item in all_checks
            if isinstance(item, dict) and not bool(item.get("passed"))
        ],
    }

    final_verdict = {
        "totalScore": total_score,
        "dimensionScores": dimension_scores,
        "passed": quality_passed,
        "scorePassed": score_passed,
        "enforcementPassed": bool(common.get("passed")),
        "taskSpecificPassed": bool(task_eval.get("passed")),
        "blockingReason": blocking_reason,
        "rationale": "All gates passed" if quality_passed else "One or more gates failed",
    }

    return {
        "runId": run_id,
        "agentId": agent_id,
        "sessionId": "",
        "createdAt": started_at,
        "missionContract": mission,
        "missionBrief": mission_brief,
        "taskProfile": task_profile,
        "squadPlan": squad_plan,
        "stateTimeline": build_state_timeline(started_at),
        "groupPackets": group_packets,
        "workUnits": work_units,
        "qcRecords": qc_records,
        "finalVerdict": final_verdict,
        "taskSpecificScores": task_eval.get("taskSpecificScores", {}),
        "gateSummary": gate_summary,
        "skillUseSummary": skill_use_summary,
        "heartbeatConfig": {
            "maxIdleSeconds": heartbeat_max_idle,
            "subagentIdleTimeoutSeconds": max(1, subagent_idle_timeout),
        },
        "heartbeatLog": normalized_heartbeat_log,
        "heartbeatSummary": common.get("heartbeatSummary", {}),
        "progressReports": [item for item in ensure_list(progress_reports) if isinstance(item, dict)],
        "progressSummary": common.get("progressSummary", {}),
        "sessionCleanup": session_cleanup if isinstance(session_cleanup, dict) else {},
        "evidenceIndex": evidence_index,
        "freshnessAudit": common.get("freshnessAudit", {}),
        "freshnessPolicy": freshness_policy,
        "historyVersionFusion": common.get("historyVersionFusion", {}),
        "executionPath": execution_path,
        "executionMode": DEFAULT_EXECUTION_MODE,
        "executionAttestation": normalize_execution_attestation(execution_attestation),
        "returnedExecutionAttestation": normalize_execution_attestation(returned_attestation),
        "acpSession": acp_session,
        "acpTranscriptDigest": "",
        "enforcementChecks": all_checks,
        "attempts": attempts,
        "blockingReason": blocking_reason,
        "residualRisks": sorted(set(residual_risks)),
        "nextActions": sorted(set(next_actions)),
        "openclawRunId": "",
        "qualityGatePassed": quality_passed,
        "executionModeRequired": DEFAULT_EXECUTION_MODE,
    }


def choose_output_path(run_id: str, output_arg: str | None) -> pathlib.Path:
    if output_arg:
        p = pathlib.Path(output_arg)
        if output_arg.endswith(os.sep) or (p.exists() and p.is_dir()):
            p.mkdir(parents=True, exist_ok=True)
            return p / f"{run_id}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    base = pathlib.Path("runs")
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{run_id}.json"


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        mission = load_json_file(args.mission)
    except Exception as exc:  # noqa: BLE001
        print(f"[validate] failed: {exc}", file=sys.stderr)
        return EXIT_CONTRACT

    errors = validate_mission_contract(mission)
    if errors:
        print("[validate] contract invalid:", file=sys.stderr)
        for err in errors:
            print(f"- {err}", file=sys.stderr)
        return EXIT_CONTRACT

    print("MissionContract valid")
    return EXIT_OK


def _collect_openclaw_run_ids(group_packets: List[Dict[str, Any]]) -> str:
    run_ids: List[str] = []
    for packet in group_packets:
        if not isinstance(packet, dict):
            continue
        for phase in ensure_list(packet.get("phaseTimeline")):
            if not isinstance(phase, dict):
                continue
            rid = _clean_str(phase.get("runId"))
            if rid:
                run_ids.append(rid)
    return ",".join(run_ids)


def cmd_run(args: argparse.Namespace) -> int:
    ok, preflight_msg = preflight_openclaw(args.auto_fix_config)
    if not ok:
        print(f"[preflight] {preflight_msg}", file=sys.stderr)
        return EXIT_PREFLIGHT

    try:
        mission = load_json_file(args.mission)
    except Exception as exc:  # noqa: BLE001
        print(f"[run] mission load failed: {exc}", file=sys.stderr)
        return EXIT_CONTRACT

    errors = validate_mission_contract(mission)
    if errors:
        print("[run] contract invalid:", file=sys.stderr)
        for err in errors:
            print(f"- {err}", file=sys.stderr)
        return EXIT_CONTRACT

    run_id = str(uuid.uuid4())
    started_at = now_iso()
    heartbeat_log: List[Dict[str, Any]] = []
    subagent_idle_timeout = int(
        getattr(args, "subagent_idle_timeout", DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS)
    )
    heartbeat_config = {
        "maxIdleSeconds": int(getattr(args, "heartbeat_max_idle", DEFAULT_HEARTBEAT_MAX_IDLE_SECONDS)),
        "subagentIdleTimeoutSeconds": max(1, subagent_idle_timeout),
    }
    emit_heartbeat(heartbeat_log, actor="main", phase="Intake", status="completed", scope="main", details="mission loaded")
    emit_heartbeat(heartbeat_log, actor="main", phase="Clarify", status="completed", scope="main", details="contract validated")

    task_profile = classify_task_profile(mission)
    emit_heartbeat(heartbeat_log, actor="main", phase="BuildTaskProfile", status="completed", scope="main", details=f"primary={task_profile.get('primaryDomain', '')}")
    squad_plan = build_squad_plan(task_profile)
    emit_heartbeat(heartbeat_log, actor="main", phase="BuildSquadPlan", status="completed", scope="main", details=f"squads={len(ensure_list(squad_plan.get('squads')))}")
    freshness_policy = derive_freshness_policy(mission, task_profile)
    progress_reports: List[Dict[str, Any]] = []
    progress_tracker = ProgressTracker(squad_plan)
    for event in heartbeat_log:
        progress_tracker.observe_heartbeat(event)
    progress_reporter = ProgressReporter(
        tracker=progress_tracker,
        sink=progress_reports,
        interval_seconds=DEFAULT_PROGRESS_INTERVAL_SECONDS,
        heartbeat_log=heartbeat_log,
    )
    progress_reporter.start()

    execution_attestation = {
        "mode": DEFAULT_EXECUTION_MODE,
        "cliVersion": SUPERAGENT_VERSION,
        "runSignature": str(uuid.uuid4()),
    }

    attempt_records: List[Dict[str, Any]] = []
    failed_for_next_prompt: List[str] = []
    artifact: Dict[str, Any] | None = None
    last_blocking_reason = ""
    last_group_packets: List[Dict[str, Any]] = []
    session_cleanup_result: Dict[str, Any] = {}

    try:
        for attempt_no in range(1, args.max_attempts + 1):
            stage = attempt_stage(attempt_no)
            attempt_thinking = args.thinking if attempt_no == 1 else "xhigh"
            emit_heartbeat(
                heartbeat_log,
                actor="main",
                phase="RunSquads",
                status="attempt_started",
                scope="main",
                attempt_no=attempt_no,
                details=stage,
                progress_tracker=progress_tracker,
            )

            group_packets, runtime_failures, blocking_reason = run_squads(
                mission=mission,
                task_profile=task_profile,
                squad_plan=squad_plan,
                freshness_policy=freshness_policy,
                execution_attestation=execution_attestation,
                run_id=run_id,
                agent_id=args.agent,
                timeout=args.timeout,
                base_thinking=attempt_thinking,
                session_id=args.session_id,
                attempt_no=attempt_no,
                failed_checks=failed_for_next_prompt,
                heartbeat_log=heartbeat_log,
                progress_tracker=progress_tracker,
                subagent_idle_timeout=max(1, subagent_idle_timeout),
            )
            last_group_packets = list(group_packets)

            if blocking_reason:
                last_blocking_reason = blocking_reason

            emit_heartbeat(
                heartbeat_log,
                actor="main",
                phase="CollectGroupPackets",
                status="completed",
                scope="main",
                attempt_no=attempt_no,
                details=f"packets={len(group_packets)}",
                progress_tracker=progress_tracker,
            )
            emit_heartbeat(
                heartbeat_log,
                actor="main",
                phase="CrossSquadMerge",
                status="completed",
                scope="main",
                attempt_no=attempt_no,
                progress_tracker=progress_tracker,
            )
            emit_heartbeat(
                heartbeat_log,
                actor="main",
                phase="FinalGate",
                status="started",
                scope="main",
                attempt_no=attempt_no,
                progress_tracker=progress_tracker,
            )

            artifact = build_run_artifact(
                mission=mission,
                task_profile=task_profile,
                squad_plan=squad_plan,
                group_packets=group_packets,
                agent_id=args.agent,
                run_id=run_id,
                started_at=started_at,
                freshness_policy=freshness_policy,
                execution_attestation=execution_attestation,
                returned_attestation=execution_attestation,
                attempts=list(attempt_records),
                blocking_reason_hint=last_blocking_reason,
                heartbeat_log=heartbeat_log,
                heartbeat_config=heartbeat_config,
                progress_reports=progress_reports,
                progress_interval_seconds=DEFAULT_PROGRESS_INTERVAL_SECONDS,
                progress_require_final_report=False,
            )
            emit_heartbeat(
                heartbeat_log,
                actor="main",
                phase="FinalGate",
                status="completed",
                scope="main",
                attempt_no=attempt_no,
                details=f"passed={artifact.get('qualityGatePassed', False)}",
                progress_tracker=progress_tracker,
            )

            failed_checks = summarize_failed_checks(artifact)
            if runtime_failures:
                failed_checks.extend(runtime_failures)

            attempt_records.append(
                {
                    "attemptNo": attempt_no,
                    "stage": stage,
                    "thinking": attempt_thinking,
                    "executionPath": artifact.get("executionPath", ""),
                    "sessionId": "",
                    "openclawRunId": _collect_openclaw_run_ids(group_packets),
                    "failedChecks": failed_checks,
                    "squadStatuses": {
                        _clean_str(packet.get("squad")): _clean_str(packet.get("status"))
                        for packet in group_packets
                        if isinstance(packet, dict)
                    },
                }
            )
            artifact["attempts"] = list(attempt_records)

            if artifact.get("qualityGatePassed", False):
                break

            failed_for_next_prompt = failed_checks or ["QualityGateFailed"]

        if artifact is None:
            print("[run] no artifact generated", file=sys.stderr)
            return EXIT_RUNTIME

        emit_heartbeat(
            heartbeat_log,
            actor="main",
            phase="Report",
            status="completed",
            scope="main",
            details=f"qualityGatePassed={artifact.get('qualityGatePassed', False)}",
            progress_tracker=progress_tracker,
        )
    finally:
        progress_reporter.stop(final_report=True)
        session_cleanup_result = run_sessions_cleanup(agent_id=args.agent)

    artifact = build_run_artifact(
        mission=mission,
        task_profile=task_profile,
        squad_plan=squad_plan,
        group_packets=last_group_packets,
        agent_id=args.agent,
        run_id=run_id,
        started_at=started_at,
        freshness_policy=freshness_policy,
        execution_attestation=execution_attestation,
        returned_attestation=execution_attestation,
        attempts=list(attempt_records),
        blocking_reason_hint=last_blocking_reason,
        heartbeat_log=heartbeat_log,
        heartbeat_config=heartbeat_config,
        progress_reports=progress_reports,
        progress_interval_seconds=DEFAULT_PROGRESS_INTERVAL_SECONDS,
        progress_require_final_report=True,
        session_cleanup=session_cleanup_result,
        require_session_cleanup=True,
    )
    artifact["attempts"] = list(attempt_records)
    artifact["heartbeatLog"] = [item for item in heartbeat_log if isinstance(item, dict)]
    artifact["heartbeatConfig"] = {
        "maxIdleSeconds": int(heartbeat_config.get("maxIdleSeconds", DEFAULT_HEARTBEAT_MAX_IDLE_SECONDS)),
        "subagentIdleTimeoutSeconds": int(
            heartbeat_config.get("subagentIdleTimeoutSeconds", DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS)
        ),
    }
    artifact["progressReports"] = [item for item in progress_reports if isinstance(item, dict)]
    artifact["sessionCleanup"] = session_cleanup_result

    heartbeat_summary = artifact.get("heartbeatSummary") if isinstance(artifact.get("heartbeatSummary"), dict) else {}
    heartbeat_config = artifact.get("heartbeatConfig") if isinstance(artifact.get("heartbeatConfig"), dict) else {}
    heartbeat_summary["eventCount"] = len(artifact["heartbeatLog"])
    artifact["heartbeatSummary"] = heartbeat_summary

    artifact["blockingReason"] = resolve_final_blocking_reason(
        quality_gate_passed=bool(artifact.get("qualityGatePassed", False)),
        current_reason=_clean_str(artifact.get("blockingReason")),
        last_runtime_reason=_clean_str(last_blocking_reason),
    )

    output_path = choose_output_path(run_id, args.output)
    output_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"runId: {run_id}")
    print(f"artifact: {output_path}")
    print(f"executionPath: {artifact.get('executionPath', '')}")
    print(f"attempts: {len(artifact.get('attempts', []))}")
    print(f"qualityGatePassed: {artifact.get('qualityGatePassed', False)}")
    if artifact.get("blockingReason"):
        print(f"blockingReason: {artifact['blockingReason']}")

    if not artifact.get("qualityGatePassed", False):
        return EXIT_QUALITY
    return EXIT_OK


def build_report_text(artifact: Dict[str, Any]) -> str:
    verdict = artifact.get("finalVerdict") if isinstance(artifact.get("finalVerdict"), dict) else {}
    task_profile = artifact.get("taskProfile") if isinstance(artifact.get("taskProfile"), dict) else {}
    squad_plan = artifact.get("squadPlan") if isinstance(artifact.get("squadPlan"), dict) else {}
    checks = ensure_list(artifact.get("enforcementChecks"))
    attempts = ensure_list(artifact.get("attempts"))
    heartbeat_summary = artifact.get("heartbeatSummary") if isinstance(artifact.get("heartbeatSummary"), dict) else {}
    progress_summary = artifact.get("progressSummary") if isinstance(artifact.get("progressSummary"), dict) else {}
    progress_reports = ensure_list(artifact.get("progressReports"))
    session_cleanup = artifact.get("sessionCleanup") if isinstance(artifact.get("sessionCleanup"), dict) else {}

    lines = [
        f"# SuperAgent v{SUPERAGENT_VERSION} Run Report",
        "",
        f"- runId: {artifact.get('runId', '')}",
        f"- executionPath: {artifact.get('executionPath', '')}",
        f"- qualityGatePassed: {artifact.get('qualityGatePassed', False)}",
        f"- blockingReason: {artifact.get('blockingReason', '')}",
        f"- totalScore: {verdict.get('totalScore', 0)}",
        "",
        "## Task Profile",
        f"- primaryDomain: {task_profile.get('primaryDomain', '')}",
        f"- domains: {', '.join(str(x) for x in ensure_list(task_profile.get('domains')))}",
        f"- contentSubtype: {task_profile.get('contentSubtype', '')}",
        f"- requiresACP: {task_profile.get('requiresACP', False)}",
        "",
        "## Squad Plan",
    ]

    squads = [item for item in ensure_list(squad_plan.get("squads")) if isinstance(item, dict)]
    if squads:
        for squad in squads:
            lines.append(
                "- {name}: maker={maker}, reviewer={reviewer}, requiresACP={acp}, dependsOn={deps}".format(
                    name=squad.get("name", ""),
                    maker=squad.get("makerKey", ""),
                    reviewer=squad.get("reviewerKey", ""),
                    acp=squad.get("requiresACP", False),
                    deps=",".join(str(x) for x in ensure_list(squad.get("dependsOn"))) or "none",
                )
            )
    else:
        lines.append("- (none)")

    lines.extend(["", "## Enforcement Checks"])
    if checks:
        for item in checks:
            if not isinstance(item, dict):
                continue
            lines.append(f"- {item.get('name', '')}: {item.get('passed', False)} ({item.get('details', '')})")
    else:
        lines.append("- (none)")

    lines.extend(["", "## Attempts"])
    if attempts:
        for item in attempts:
            if not isinstance(item, dict):
                continue
            failed = "; ".join(item.get("failedChecks", [])) if isinstance(item.get("failedChecks"), list) else ""
            lines.append(
                f"- attempt#{item.get('attemptNo', '')} {item.get('stage', '')} path={item.get('executionPath', '')} failed={failed}"
            )
    else:
        lines.append("- (none)")

    lines.extend(
        [
            "",
            "## Heartbeat",
            f"- passed: {heartbeat_summary.get('passed', False)}",
            f"- eventCount: {heartbeat_summary.get('eventCount', 0)}",
            f"- maxObservedGapSeconds: {heartbeat_summary.get('maxObservedGapSeconds', 0)}",
            f"- maxIdleSeconds: {heartbeat_summary.get('maxIdleSeconds', DEFAULT_HEARTBEAT_MAX_IDLE_SECONDS)}",
            f"- subagentIdleTimeoutSeconds: {heartbeat_config.get('subagentIdleTimeoutSeconds', DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS)}",
        ]
    )
    alerts = ensure_list(heartbeat_summary.get("alerts"))
    if alerts:
        for item in alerts:
            lines.append(f"- alert: {item}")
    else:
        lines.append("- alert: (none)")

    lines.extend(
        [
            "",
            "## Progress Reports",
            f"- intervalSeconds: {progress_summary.get('intervalSeconds', DEFAULT_PROGRESS_INTERVAL_SECONDS)}",
            f"- reportCount: {progress_summary.get('reportCount', len(progress_reports))}",
            f"- maxGapSeconds: {progress_summary.get('maxGapSeconds', 0)}",
            f"- cadencePassed: {progress_summary.get('cadencePassed', False)}",
            f"- truthfulnessPassed: {progress_summary.get('truthfulnessPassed', False)}",
        ]
    )
    if progress_reports:
        tail = [item for item in progress_reports if isinstance(item, dict)][-5:]
        for item in tail:
            lines.append(f"- {item.get('at', '')} {item.get('sentence', '')}")
    else:
        lines.append("- (none)")

    lines.extend(
        [
            "",
            "## Session Cleanup",
            f"- ok: {session_cleanup.get('ok', False)}",
            f"- command: {session_cleanup.get('command', '')}",
        ]
    )
    if _clean_str(session_cleanup.get("stderr")):
        lines.append(f"- stderr: {_clean_str(session_cleanup.get('stderr'))}")

    return "\n".join(lines)


def cmd_report(args: argparse.Namespace) -> int:
    p = pathlib.Path(args.run)
    try:
        artifact = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"[report] failed to read artifact: {exc}", file=sys.stderr)
        return EXIT_RUNTIME

    if not isinstance(artifact, dict):
        print("[report] artifact must be JSON object", file=sys.stderr)
        return EXIT_RUNTIME

    print(build_report_text(artifact))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="superagent", description=f"SuperAgent v{SUPERAGENT_VERSION} CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_validate = sub.add_parser("validate", help="Validate MissionContract")
    p_validate.add_argument("--mission", required=True, help="Mission JSON file path")
    p_validate.set_defaults(func=cmd_validate)

    p_run = sub.add_parser("run", help="Run OpenClaw orchestration")
    p_run.add_argument("--mission", required=True, help="Mission JSON file path")
    p_run.add_argument("--agent", default="main", help="OpenClaw agent id")
    p_run.add_argument("--session-id", default="", help="Existing session id")
    p_run.add_argument("--timeout", type=int, default=300, help="OpenClaw timeout in seconds")
    p_run.add_argument(
        "--thinking",
        default="xhigh",
        choices=["high", "xhigh"],
        help="Base thinking level (retry attempts force xhigh)",
    )
    p_run.add_argument(
        "--max-attempts",
        type=int,
        default=DEFAULT_MAX_ATTEMPTS,
        choices=[1, 2, 3],
        help="Auto-remediation attempts (1-3)",
    )
    p_run.add_argument(
        "--heartbeat-max-idle",
        type=int,
        default=DEFAULT_HEARTBEAT_MAX_IDLE_SECONDS,
        help="Heartbeat max idle seconds before monitoring check fails (default 180)",
    )
    p_run.add_argument(
        "--subagent-idle-timeout",
        type=int,
        default=DEFAULT_SUBAGENT_IDLE_TIMEOUT_SECONDS,
        help="Subagent no-progress timeout seconds before role call is marked timeout (default 180)",
    )
    p_run.add_argument("--auto-fix-config", action="store_true", help="Run openclaw doctor --fix when preflight fails")
    p_run.add_argument("--output", default="", help="Artifact path (file or directory)")
    p_run.set_defaults(func=cmd_run)

    p_report = sub.add_parser("report", help="Render report from RunArtifact")
    p_report.add_argument("--run", required=True, help="RunArtifact JSON path")
    p_report.set_defaults(func=cmd_report)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
