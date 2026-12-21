"""The person's training history, as the coach reads it.

A history row is a fact about a delivered program (which goal, which strategy,
when, how much volume, whether it was withheld). It is never re-interpreted into
a claim about adherence or progress: the product does not track sessions, so it
must not pretend it does.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Optional

__all__ = ["HistoryRecord", "TrainingHistory"]


@dataclass(frozen=True)
class HistoryRecord:
    program_id: str
    goal: str
    strategy: str = ""
    created_at: str = ""
    weekly_sets: float = 0.0
    status: str = "ready"
    decision_id: str = ""
    dossier_id: str = ""
    cycle_id: str = ""

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "HistoryRecord":
        program = row.get("program") or {}
        total = row.get("weekly_sets")
        if total is None:
            total = program.get("total_weekly_sets") or 0
        return cls(
            program_id=str(row.get("program_id") or ""),
            goal=str(row.get("goal") or program.get("goal") or ""),
            strategy=str(row.get("strategy") or ""),
            created_at=str(row.get("created_at") or ""),
            weekly_sets=float(total or 0),
            status=str(row.get("status") or "ready"),
            decision_id=str(row.get("decision_id") or ""),
            dossier_id=str(row.get("dossier_id") or ""),
            cycle_id=str(row.get("cycle_id") or ""),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "program_id": self.program_id,
            "goal": self.goal,
            "strategy": self.strategy,
            "created_at": self.created_at,
            "weekly_sets": self.weekly_sets,
            "status": self.status,
            "decision_id": self.decision_id,
            "dossier_id": self.dossier_id,
            "cycle_id": self.cycle_id,
        }


@dataclass(frozen=True)
class TrainingHistory:
    """Newest first. Empty for a person who has never received a program."""

    records: tuple[HistoryRecord, ...] = ()

    @classmethod
    def from_rows(cls, rows: Iterable[dict[str, Any]]) -> "TrainingHistory":
        """One record per delivery. A cycle's later weeks are not separate history."""
        records = []
        for row in rows:
            week = row.get("week_index")
            if week not in (None, "", 0, 1, "1"):
                continue
            records.append(HistoryRecord.from_row(row))
        return cls(tuple(records))

    @property
    def last(self) -> Optional[HistoryRecord]:
        return self.records[0] if self.records else None

    @property
    def goals_trained(self) -> tuple[str, ...]:
        seen: list[str] = []
        for record in self.records:
            if record.goal and record.goal not in seen:
                seen.append(record.goal)
        return tuple(seen)

    def previous_excluding(self, program_id: str) -> Optional["HistoryRecord"]:
        """The newest record that is not the program being planned right now."""
        for record in self.records:
            if record.program_id and record.program_id != program_id:
                return record
        return None

    def last_for_goal(self, goal: str) -> Optional[HistoryRecord]:
        for record in self.records:
            if record.goal == goal:
                return record
        return None

    def as_dict(self) -> dict[str, Any]:
        return {
            "count": len(self.records),
            "goals_trained": list(self.goals_trained),
            "records": [record.as_dict() for record in self.records],
        }
