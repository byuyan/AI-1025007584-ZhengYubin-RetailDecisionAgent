"""多轮对话记忆模块（短期工作记忆 + 长期会话偏好摘要）。

- 短期记忆：保留最近 N 轮结构化 QuerySpec 与关键结果摘要，支持指代与条件继承；
- 长期记忆：记录用户在会话中反复关注的区域/指标偏好（带出现频次与确认状态），
  仅用于“提示建议”而不擅自修改查询条件，防止记忆污染导致口径漂移。
"""
from __future__ import annotations

from collections import Counter, deque


class ConversationMemory:
    def __init__(self, max_turns: int = 12):
        self.max_turns = max_turns
        self.turns: deque = deque(maxlen=max_turns)
        self.preference_counts: Counter = Counter()

    def get_last_spec_dict(self) -> dict | None:
        if not self.turns:
            return None
        return self.turns[-1]

    def record(self, user_text: str, spec_dict: dict | None, summary: str) -> None:
        self.turns.append({"user": user_text, "spec": spec_dict, "summary": summary})
        if spec_dict:
            if spec_dict.get("region"):
                self.preference_counts[f"区域:{spec_dict['region']}"] += 1
            if spec_dict.get("category"):
                self.preference_counts[f"品类:{spec_dict['category']}"] += 1
            if spec_dict.get("metric"):
                self.preference_counts[f"指标:{spec_dict['metric']}"] += 1

    def long_term_summary(self) -> str:
        if not self.preference_counts:
            return "暂无长期偏好积累（系统仅在会话内统计关注焦点，不会未经确认自动套用偏好修改数据）。"
        top = self.preference_counts.most_common(3)
        return "本会话近期关注焦点（出现频次）：" + "、".join(f"{k}（{v}次）" for k, v in top)

    def clear(self) -> None:
        self.turns.clear()
        self.preference_counts.clear()
