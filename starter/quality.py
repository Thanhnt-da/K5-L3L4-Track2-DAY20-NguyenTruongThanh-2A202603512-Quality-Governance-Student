from lib.types import BatchAction, RuleResult, RuleSpec


def summarize_rule(rule: RuleSpec, eligible_count: int, bad_ids: list[str]) -> RuleResult:
    """Nhận đặc tả rule, số đơn vị đủ điều kiện và danh sách ID lỗi có thể lặp.
    Trả RuleResult có ID chuẩn hóa, tỷ lệ đạt, outcome, severity và action.
    Mẫu số 0 cho NO_DATA và tỷ lệ None. Báo lỗi nếu số ID lỗi phân biệt vượt mẫu số.
    Q01 có 2/3 đơn vị lỗi, tỷ lệ đạt là 1/3. Q06 có 1/20 đơn vị lỗi vẫn đạt 0,95.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    bad = sorted(set(bad_ids))
    if len(bad) > eligible_count:
        raise ValueError(
            f"{rule.rule_id}: {len(bad)} ID lỗi vượt mẫu số {eligible_count}")

    # Empty denominator: nothing was measured, so it is NO_DATA, never PASS.
    if eligible_count == 0:
        action = "WARN" if rule.severity == "WARN" else "HOLD"
        return RuleResult(rule.rule_id, 0, bad, None, "NO_DATA", rule.severity, action)

    good = eligible_count - len(bad)
    # Cross-multiply instead of comparing floats, so 19/20 vs 95 % is exact.
    passed = good * 100 >= rule.threshold * eligible_count
    return RuleResult(
        rule_id=rule.rule_id,
        eligible_count=eligible_count,
        bad_ids=bad,
        pass_rate=good / eligible_count,
        outcome="PASS" if passed else "FAIL",
        severity=rule.severity,
        action="PASS" if passed else rule.action,
    )


def decide_action(results: list[RuleResult]) -> BatchAction:
    """Nhận danh sách RuleResult của cùng lô.
    Trả BatchAction nghiêm trọng nhất theo thứ tự của rule.
    Danh sách rỗng trả PASS.
    Một kết quả WARN và một kết quả QUARANTINE cho action QUARANTINE.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    return max((r.action for r in results), key=_SEVERITY.index, default="PASS")


# Least to most severe: the batch takes the worst action any rule asked for.
_SEVERITY: list[BatchAction] = ["PASS", "WARN", "QUARANTINE", "HOLD"]
