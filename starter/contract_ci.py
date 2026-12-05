from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    # Cột chung: dùng logical_type, enum, required, description, classification.
    for field in sorted(old.keys() & new.keys()):
        before, after = old[field], new[field]

        old_type, new_type = logical_type(before), logical_type(after)
        if old_type != new_type:
            # Only int -> bigint widens without losing values; every other change can
            # break a reader (bigint -> int narrows, string -> integer reparses).
            widened = (old_type, new_type) == ("int", "bigint")
            changes.append(Change(field, "TYPE", "COMPATIBLE" if widened else "BREAKING",
                                  old_type, new_type))

        old_req, new_req = bool(before.get("required")), bool(after.get("required"))
        if old_req != new_req:
            # optional -> required breaks writers that send NULL; the reverse does not.
            changes.append(Change(field, "REQUIRED", "BREAKING" if new_req else "COMPATIBLE",
                                  old_req, new_req))

        old_enum, new_enum = enum(before), enum(after)
        old_set = None if old_enum is None else set(old_enum)
        new_set = None if new_enum is None else set(new_enum)
        if old_set != new_set:
            # Widening the domain (or removing the restriction) is compatible;
            # removing a value or adding a restriction narrows it.
            widened = new_set is None or (old_set is not None and old_set <= new_set)
            changes.append(Change(field, "ENUM", "COMPATIBLE" if widened else "BREAKING",
                                  old_enum, new_enum))

        if before.get("classification") != after.get("classification"):
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE",
                                  before.get("classification"), after.get("classification")))

        if before.get("description") != after.get("description"):
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE",
                                  before.get("description"), after.get("description")))

    # Khóa chính: so contract_primary_key(base) với contract_primary_key(proposed).
    old_key, new_key = contract_primary_key(base), contract_primary_key(proposed)
    if old_key != new_key:
        changes.append(Change("primary_key", "PRIMARY_KEY", "BREAKING", old_key, new_key))
    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if any(change.classification == "BREAKING" for change in changes):
        return "major"
    # A description edit alone is a patch; any other compatible change is a minor.
    if any(change.kind != "DESCRIPTION" for change in changes):
        return "minor"
    return "patch"


_BUMP_RANK = {None: 0, "patch": 1, "minor": 2, "major": 3}


def _actual_bump(base_version, proposed_version):
    """The semver level the candidate actually moved up by, or None if it did not move up."""
    if proposed_version[0] > base_version[0]:
        return "major"
    if proposed_version[0] == base_version[0]:
        if proposed_version[1] > base_version[1]:
            return "minor"
        if proposed_version[1] == base_version[1] and proposed_version[2] > base_version[2]:
            return "patch"
    return None


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)
    needed = required_bump(changes)
    actual = _actual_bump(version(base), version(proposed))

    # 1. Version: a breaking change without a major bump, then any bump below what is needed.
    if needed == "major" and actual != "major":
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", changes=changes)
    if _BUMP_RANK[actual] < _BUMP_RANK[needed]:
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", changes=changes)

    if actual != "major":
        # Compatible release: no approvals or migration; the fixture must fit the new schema.
        fixture = fixture_valid(proposed, rows)
        return CiResult("PASS" if fixture else "BLOCK",
                        "COMPATIBLE_CHANGE" if fixture else "FIXTURE_FAILED",
                        "PASS" if fixture else "FAIL", changes)

    # 2. Approvals: only those bound to this exact candidate file (version and SHA-256) count.
    candidate_version = proposed.document["version"]
    approved = {a.consumer_id for a in trusted_approvals
                if a.to_version == candidate_version and a.candidate_sha256 == proposed.sha256}
    if not ownership.required_consumers <= approved:
        return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", changes=changes)

    # 3. Migration must match the versions and the drop/add aliases.
    if not migration_matches(base, proposed, migration):
        return CiResult("BLOCK", "MIGRATION_MISMATCH", changes=changes)

    # 4. Fixture rows must fit the new schema through the migration; empty rows prove nothing.
    if not fixture_valid(proposed, rows, migration):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)
    return CiResult("PASS", "MIGRATION_VERIFIED", "PASS", changes)
