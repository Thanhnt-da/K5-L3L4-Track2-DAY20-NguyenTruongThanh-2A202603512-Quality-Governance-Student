import re

from lib.types import (AccessRequest, Classification, Decision, GatewayConnection,
                       PiiSpan, PiiType, Principal)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = ("SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
          "FROM serving.orders_agent WHERE region = ? ORDER BY order_id")

# PHONE: 0 or +84, then exactly 9 digits starting 3/5/7/8/9, at most one space, dot or dash
# before each digit. NATIONAL_ID: 12 digits whose first 3 are a province code.
_PHONE = r"(?:0|\+84)[ .-]?[35789](?:[ .-]?[0-9]){8}"
_NATIONAL_ID = r"(?:" + "|".join(sorted(PROVINCE_CODES)) + r")[0-9]{9}"

# Free-text spans must stand alone (docs/POLICY.md). \w covers letters (Vietnamese
# included), digits and underscore. A trailing "." is sentence punctuation only when
# no letter or digit follows it, so "a@b.vn.com" is never cut short at "a@b.vn".
_SPANS = re.compile(
    rf"(?<![\w.@])(?P<EMAIL>{_EMAIL})(?![\w@-]|\.\w)"
    rf"|(?<![\w.-])(?P<NATIONAL_ID>{_NATIONAL_ID})(?!\w|[ .-][0-9])"
    rf"|(?<![\w.+-])(?P<PHONE>{_PHONE})(?!\w|[ .-][0-9])"
)

_REGIONS = ("NORTH", "CENTRAL", "SOUTH")



def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    Giá trị trống và mã đơn lẫn trong chuỗi được loại. Xét mã tỉnh cho CCCD.
    Số di động có 9 chữ số sau +84 có thể khớp PHONE, còn hotline 1900 6868 thì không.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value:
        return None
    for kind, pattern in (("EMAIL", _EMAIL), ("PHONE", _PHONE), ("NATIONAL_ID", _NATIONAL_ID)):
        if re.fullmatch(pattern, value):
            return kind
    return None


def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    Văn bản rỗng cho danh sách rỗng. Bỏ match nằm giữa mã nghiệp vụ và tránh span chồng lấp.
    Chuỗi `Mã 240000` có 0 span. Chuỗi chứa một email độc lập có 1 span.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not text:
        return []
    # One combined pattern with finditer: matches come in order and never overlap.
    return [PiiSpan(match.start(), match.end(), match.lastgroup)
            for match in _SPANS.finditer(text)]


def classify_columns(samples: dict[str, list[str | None]],
                     threshold: float = 0.8) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    Bỏ mẫu trống. Cột là restricted khi tỉ lệ giá trị detect_pii nhận ra đạt ngưỡng,
    ngược lại là internal. Khi không có mẫu sử dụng được, mặc định restricted.
    4/5 giá trị khớp ở ngưỡng 0,8 cho nhãn restricted.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    labels = {}
    for column, values in samples.items():
        usable = [v for v in values if isinstance(v, str) and v.strip()]
        if not usable:
            labels[column] = "restricted"  # nothing to judge by: fail closed
            continue
        hits = sum(detect_pii(v) is not None for v in usable)
        # Cross-multiply with a tiny tolerance so 4/5 at 0.8 is not lost to float rounding.
        labels[column] = "restricted" if hits >= threshold * len(usable) - 1e-9 else "internal"
    return labels


def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    Thiếu principal, sai danh tính hoặc thiếu vùng bị từ chối. Xét đúng thứ tự lý do.
    Ma trận 8 request fixture có 2 allow và 6 deny, trong đó agent NORTH yêu cầu SOUTH bị từ chối.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    # Default deny; reasons are checked in the order fixed by docs/POLICY.md.
    if principal is None or principal.principal_id != request.principal_id:
        return Decision(False, "UNKNOWN_PRINCIPAL")
    if principal.role != "agent":
        return Decision(False, "ROLE_DENIED")
    if request.action != "read":
        return Decision(False, "ACTION_DENIED")
    if request.resource != "orders_agent":
        return Decision(False, "RESOURCE_DENIED")
    # The region comes from the trusted registry; the request may only repeat it.
    if principal.region not in _REGIONS or request.region != principal.region:
        return Decision(False, "REGION_DENIED")
    return Decision(True, "ALLOW_REGION", principal.region)


def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    Deny hoặc không có vùng trả danh sách rỗng và không thực thi SQL.
    Khi cho phép: con.execute(_QUERY, [vùng]) trả cursor; cursor.description cho tên cột
    và cursor.fetchall() cho các hàng.
    Trong fixture, một allow NORTH trả 1 hàng 240.000 VND, một deny thực hiện 0 truy vấn.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    # Deny means no SQL at all, not an empty query.
    if not decision.allow or decision.region not in _REGIONS:
        return []
    cursor = con.execute(_QUERY, [decision.region])
    columns = [field[0] for field in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]
