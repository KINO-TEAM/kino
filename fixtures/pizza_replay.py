"""Offline synthetic ledger. No worker, database or network."""

import json
import sys
from bisect import bisect_left, insort
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

NOW = datetime.fromisoformat("2026-12-21T18:30:00+09:00")
PLACED = "orders.order.placed"
R, PASTA, PAIR, HALF = (str(UUID(int=i)) for i in range(1, 5))
RECIPE = ((R, 1), (PASTA, 0), (PAIR, 2), (HALF, 1), ("variable", None))


@dataclass(frozen=True)
class Signal:
    id: str
    aggregate_id: UUID
    type: str
    aggregate_version: int
    data: object
    at: datetime
    store: str = "demo"
    committed: bool = True
    recipe: tuple = ()
    committed_at: datetime | None = None

    def content(self):
        """Delivery ID and timing select observations, not business revisions."""
        return (
            self.store,
            self.aggregate_id,
            self.type,
            self.aggregate_version,
            self.data,
            self.recipe,
        )

    def outbox(self):
        if self.type != PLACED:
            raise ValueError("test signal")
        return dict(
            type=self.type,
            schema_version=1,
            aggregate_id=self.aggregate_id,
            aggregate_version=self.aggregate_version,
            payload=self.data,
        )


def _load_hours():
    # Keep this standalone replay importable without an installed Core package.
    profiles = json.loads(Path(__file__).with_name("mvp").joinpath("store-hours.json").read_text())
    result = {}
    for name in ("mock", "shift"):
        spec = profiles[name]
        cutoff = time.fromisoformat(spec["cutoff"])
        if (
            spec["timeZone"] != "Asia/Seoul"
            or cutoff.isoformat(timespec="minutes") != spec["cutoff"]
        ):
            raise ValueError("합성 매장 마감 설정 오류")
        result[name] = cutoff
    return result


_HOURS = _load_hours()


def placed(label, no, minutes, lines, *, profile="mock"):
    key = UUID(int=100 + no)
    at = NOW - timedelta(minutes=minutes)
    if profile not in _HOURS:
        raise ValueError("합성 매장 설정 오류")
    local = at.astimezone(ZoneInfo("Asia/Seoul"))
    day = local.date() - timedelta(days=1) if local.time() < _HOURS[profile] else local.date()
    payload = dict(
        order_no=no,
        status="accepted",
        channel="pos",
        ordered_at=at.isoformat(),
        business_date=day.isoformat(),
        total=dict(amount=30000, currency="KRW"),
        order_id=str(key),
        fulfillment_type="takeout",
        items=[
            dict(menu_item_id=menu, name=name, quantity=count, option_names=list(names))
            for menu, name, count, names in lines
        ],
    )
    return Signal(label, key, PLACED, 1, payload, at, recipe=RECIPE)


def ticket(order, version, confirmed):
    return Signal(
        f"{order.id}-ticket-{version}",
        order.aggregate_id,
        "ticket",
        version,
        confirmed,
        NOW - timedelta(minutes=1),
        order.store,
    )


def stages():
    a = placed("A", 1, 12, [(R, "R", 2, ("치즈", "치즈", "올리브")), (PASTA, "스파게티", 1, ())])
    b = placed("B", 2, 4, [(PAIR, "두판세트", 1, ()), (HALF, "반반", 1, ())])
    people = Signal("people2", a.aggregate_id, "people", 1, 2, a.at)
    edit = Signal("partial", a.aggregate_id, "edit", 2, (1, 1), NOW - timedelta(minutes=2))
    done = ticket(b, 1, 1)
    lost = replace(done, id="lost", type="notice", data="미확인")
    rows = [a, b, people]
    result = [rows]
    for extra in (
        [a, replace(people, id="people3", aggregate_version=2, data=3)],
        [edit, replace(a, id="retry")],
        [done, done, lost],
        [replace(edit, id="cancel", type="cancel", aggregate_version=3, data=(), at=NOW)],
    ):
        rows = rows + extra
        result.append(rows)
    return result


def sequence(rows, stream):
    if not rows:
        return []
    if len(rows) == 1 and type(rows[0].aggregate_version) is int and rows[0].aggregate_version == 1:
        return rows
    versions = {}
    for row in rows:
        v = row.aggregate_version
        if type(v) is not int or v < 1:
            raise ValueError(f"{stream} 버전 형식 오류")
        if v in versions and row.content() != versions[v].content():
            raise ValueError(f"{stream} v{v} 내용 충돌")
        versions[v] = row
    ordered = sorted(versions)
    for expected, v in enumerate(ordered, 1):
        if v != expected:
            raise ValueError(f"{stream} v{expected} 누락")
    return [versions[v] for v in ordered]


class _EarlyOrder(ValueError):
    """The accepted time in the order has not arrived yet."""


def inspect_demo_order(key, rows, at):
    """합성 잔여량 감소·종료·재확인만 해석하며 운영 변경을 승인하지 않는다."""
    if any(row.type not in (PLACED, "edit", "cancel", "ticket", "notice") for row in rows):
        raise ValueError("알 수 없는 신호")
    orders = sequence([r for r in rows if r.type in (PLACED, "edit", "cancel")], "주문")
    tickets = sequence([r for r in rows if r.type == "ticket"], "티켓")
    notices = sequence([r for r in rows if r.type == "notice"], "통지")
    if not orders or orders[0].type != PLACED:
        raise ValueError("접수 누락")
    payload = orders[0].data
    accepted = datetime.fromisoformat(payload["ordered_at"])
    if payload["order_id"] != key:
        raise ValueError("접수 근거 불일치")
    if accepted > at:
        raise _EarlyOrder(accepted)
    if type(payload["order_no"]) is not int:
        raise ValueError("접수 번호 오류")
    items = payload["items"]
    counts = tuple(i["quantity"] for i in items)
    if not counts or any(type(n) is not int or n <= 0 for n in counts):
        raise ValueError("접수 수량 오류")
    for change in orders[1:]:
        if not counts:
            raise ValueError("합성 종료 신호 이후 변경은 해석 불가")
        if change.type == "cancel":
            counts = ()
        elif (
            change.type == "edit"
            and isinstance(change.data, tuple)
            and len(change.data) == len(items)
        ):
            if any(
                type(n) is not int or not 0 <= n <= before
                for n, before in zip(change.data, counts, strict=True)
            ):
                raise ValueError("합성 잔여 수량 오류")
            counts = change.data
        else:
            raise ValueError("수정 줄 불일치")
    if any(type(t.data) is not int or not 1 <= t.data <= len(orders) for t in tickets):
        raise ValueError("티켓 참조 주문 누락")
    ref = tickets[-1].data if tickets else None
    cancelled = orders[-1].type == "cancel"
    if cancelled:
        kitchen = "취소"
    elif not any(counts):
        kitchen = "잔량 없음"
    elif ref is None:
        kitchen = "미완료"
    else:
        kitchen = "완료" if ref == len(orders) else "재확인"
    evidence = {
        "주문": key,
        "번호": payload["order_no"],
        "버전": len(orders),
        "취소": cancelled,
        "티켓버전": len(tickets),
        "확인주문버전": ref,
        "주방": kitchen,
        "통지": notices[-1].data if notices else "기록 없음",
    }
    known = 0
    unknown = []
    recipe = dict(orders[0].recipe)
    if kitchen in ("미완료", "재확인"):
        for line, (item, count) in enumerate(zip(items, counts, strict=True), 1):
            menu = item["menu_item_id"]
            if not count:
                continue
            if recipe.get(menu) is None:
                reason = "옵션별 판수 구분 불가" if menu in recipe else "매핑 누락"
                unknown.append((key, line, menu, count, reason))
            else:
                known += recipe[menu] * count
    return evidence, known, unknown, accepted


class ReplayLedger:
    """Store-local, forward-only projection of already delivered synthetic signals."""

    def __init__(self, store):
        self.store = store
        self.at = None
        self.groups = {}
        self.ids = {}
        self.errors = set()
        self.order_errors = {}
        self.evidence = {}
        self.early = {}
        self.pending = {}
        self.numbers = []
        self.accepted = []
        self.count = 0

    def observe(self, ledger, at):
        if at.utcoffset() is None:
            raise ValueError("기준시각에 시간대가 필요합니다")
        if self.at is not None and at < self.at:
            raise ValueError("기준시각 역순")
        self.at = at
        # An early delivery can become valid when its ordered_at is reached.
        changed = {key for key, accepted in self.early.items() if accepted <= at}
        for row in ledger:
            if row.store != self.store or not row.committed or row.type == "people":
                continue
            key = str(row.aggregate_id)
            if not isinstance(row.at, datetime) or row.at.utcoffset() is None:
                self.errors.add(f"{key} at 시간대 또는 형식 오류")
                continue
            if row.at > at:
                continue
            if row.committed_at is not None:
                if (
                    not isinstance(row.committed_at, datetime)
                    or row.committed_at.utcoffset() is None
                ):
                    self.errors.add(f"{key} committed_at 시간대 또는 형식 오류")
                    continue
                if row.committed_at > at:
                    continue
            if not isinstance(row.id, str) or not row.id.strip():
                self.errors.add(f"{key} id 형식 오류")
                continue
            content = row.content()
            if self.ids.setdefault(row.id, content) != content:
                self.errors.add(f"{row.id} 이벤트 ID 충돌")
            self.groups.setdefault(key, []).append(row)
            changed.add(key)
        # For a full initial load, sort once instead of inserting at arbitrary positions.
        bulk = not self.pending
        for key in changed:
            self._refresh(key, bulk)
        if bulk:
            self.numbers.sort()
            self.accepted.sort()

    def _refresh(self, key, bulk):
        self.early.pop(key, None)
        if key in self.pending:
            number, count, accepted = self.pending.pop(key)
            self.numbers.pop(bisect_left(self.numbers, number))
            self.accepted.pop(bisect_left(self.accepted, accepted))
            self.count -= count
        self.evidence.pop(key, None)
        self.order_errors.pop(key, None)
        try:
            proof, count, missing, accepted = inspect_demo_order(
                key, sorted(self.groups[key], key=lambda r: r.id), self.at
            )
        except (KeyError, TypeError) as exc:
            reason = f"필드 누락 {exc}" if isinstance(exc, KeyError) else f"형식 오류 ({exc})"
            self.order_errors[key] = [f"{key} 입력 {reason}"]
        except _EarlyOrder as exc:
            self.early[key] = exc.args[0]
            self.order_errors[key] = [f"{key} 접수 근거 불일치"]
        except ValueError as exc:
            self.order_errors[key] = [f"{key} {exc}"]
        else:
            self.evidence[key] = (proof, missing)
            if missing:
                self.order_errors[key] = [f"{key} 줄 {m[1]} {m[-1]}" for m in missing]
            if count:
                self.pending[key] = (proof["번호"], count, accepted)
                if bulk:
                    self.numbers.append(proof["번호"])
                    self.accepted.append(accepted)
                else:
                    insort(self.numbers, proof["번호"])
                    insort(self.accepted, accepted)
                self.count += count

    def summary(self):
        age = int((self.at - self.accepted[0]).total_seconds() // 60) if self.accepted else None
        return (len(self.numbers), self.count, age), tuple(self.numbers)

    def confirmed(self):
        return bool(self.groups) and not self.errors and not self.order_errors

    def report(self):
        totals, numbers = self.summary()
        errors = self.errors.copy()
        if not self.groups:
            errors.add("원장 없음")
        for reasons in self.order_errors.values():
            errors.update(reasons)
        rows = [self.evidence[key] for key in sorted(self.evidence)]
        return {
            "기준": self.at.isoformat(),
            "매장": self.store,
            "범위": "입력 원장 전체 중 기준까지 커밋된 전 영업일",
            "확정": totals if self.confirmed() else None,
            "확인주문수": totals[0],
            "확인판수": totals[1],
            "최장접수경과분": totals[2],
            "대기번호": numbers,
            "미분류": [line for _, missing in rows for line in missing],
            "누락또는불일치": bool(errors),
            "이유": sorted(errors),
            "근거": [proof for proof, _ in rows],
        }


def replay(ledger, store="demo", at=NOW):
    projection = ReplayLedger(store)
    projection.observe(ledger, at)
    return projection.report()


if __name__ == "__main__":
    usage = "시간대가 있는 ISO 8601 기준시각을 입력하세요. 예: 2026-12-21T18:27:00+09:00"
    try:
        when = datetime.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else NOW
    except ValueError:
        sys.exit(usage)
    if when.utcoffset() is None or len(sys.argv) > 2:
        sys.exit(usage)
    for step, ledger in enumerate(stages(), 1):
        print(step, json.dumps(replay(ledger, at=when), ensure_ascii=False))
