# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên 4.262 envelope tích hợp, `results/quality.json` ghi: Q01 accuracy 32/4.054 lỗi → `HOLD`, Q02 consistency 8/2.000 → `HOLD`, Q03 completeness 9/4.252 → `QUARANTINE`, Q04 validity 27/4.252 → `QUARANTINE`, Q05 uniqueness 162/4.090 → `WARN`, Q06 timeliness 60/4.252 (đạt 98,6 % ≥ ngưỡng 95 %) → `PASS`, nên `intake_action` của lô thô là `HOLD`. Theo `results/integration.json`, harness cách ly 107 lần nhận (Bronze 10, Silver conflict 24, Q01 20, Q02 17, Q03 9, Q04 27), bỏ 150 replay, còn 1.992 hàng Silver và chỉ khi đó Gold mới `PUBLISH` 1.630 hàng, 42 nhóm, 358.429.000 VND. Q05 và Q06 dùng `WARN`: trùng khóa là hệ quả bình thường của nhận ít nhất một lần và đã được `deduplicate` xử lý, nên đổi Q05 sang `HOLD` sẽ chặn gần như mọi lô dù dữ liệu sau khử trùng vẫn đúng. Gold đối soát theo nhóm (ngày × vùng × tiền tệ) vì tổng lô có thể che sai lệch: chuyển 1 VND từ nhóm này sang nhóm khác giữ nguyên tổng nhưng làm sai lát cắt mà dashboard đọc. Ở ca hold (`results/gate.json`), O-1042 có 240.000 VND ở Silver nhưng 480.000 VND ở ứng viên, nhóm NORTH lệch 460.000 so với 700.000 VND, nên `reason = GROUP_MISMATCH` và con trỏ giữ `gold-prev`.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Đơn O-00141 với `source_seq` 2 (ingest `orders:0:816`, `raw_ref` = `order_events.jsonl#L817`) có `amount_vnd` 261.500, kiểu số nguyên, không âm và `status = paid`, nên qua Q04. Ledger thanh toán ghi `O-00141,2,261000`, nên Q01 nối theo khóa `(order_id, source_seq)` thấy lệch 500 VND và cách ly với mã `ACCURACY_MISMATCH`. Validity chỉ kiểm giá trị có đúng hình dạng và miền hay không; 261.500 là một số tiền hoàn toàn hợp lệ, chỉ là sai so với thực tế. Muốn biết đúng hay sai cần một nguồn đối chứng độc lập với producer: trong hệ thật là sổ cái thanh toán hoặc sao kê của cổng thanh toán cho số tiền, và snapshot trạng thái từ hệ nguồn tại cùng cutoff cho Q02. Khi thiếu dòng đối chứng, Q01 cũng tính là lỗi (`q01-unmatched`) vì không có bằng chứng thì không được coi là đúng.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

`results/ci/results.xml` có 3 testcase, 2 failure. `minor_rename` bị `BREAKING_REQUIRES_MAJOR` vì đổi tên tạo hai thay đổi BREAKING (`REMOVE status`, `ADD order_status` bắt buộc) mà version chỉ lên 1.5.0. `major_unapproved` lên 2.0.0 nhưng registry phê duyệt rỗng nên `MISSING_CONSUMER_APPROVAL`, và fixture `SKIPPED` vì đã chặn trước. `major_approved` có đủ phê duyệt gắn đúng `to_version` và SHA-256 của tệp candidate, migration khớp alias, fixture đạt nên `MIGRATION_VERIFIED / PASS`. Đề xuất: phát hành 1.5.0 thêm `order_status` optional (tương thích, minor) và giữ song song hai cột 30 ngày cho consumer chuyển đổi, sau đó 2.0.0 bỏ `status` với phê duyệt của cả ba consumer bắt buộc `revenue_dashboard`, `cancel_training_set`, `orders_agent`. Dòng RACI cho thay đổi này theo `contracts/ownership.yaml`: `orders_owner` A, `orders_steward` R, `platform_custodian` R, `privacy_officer` C, ba consumer C.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Run `normalize_orders` trong `results/lineage/deck/events.jsonl` có `runId` `7924f02e-8cad-5692-bb04-7b3993fccb16`, cùng giá trị với `_ol_run_id` trên các hàng Silver, và input mang facet `version` = `delta:14` từ manifest Day 19. Đường cột là `source.orders/status → bronze.order_events/after.status → silver.orders/status → serving.orders_agent/order_status`. Ca deck chỉ quan sát 2/3 cạnh, thiếu cạnh `source.orders/status → bronze.order_events/after.status` vì lô deck chỉ có ba job `normalize_orders`, `publish_gold`, `serve_orders_agent` và không có sự kiện nào của job ingest; do đó từ cột nguồn view chỉ là `POSSIBLE_IMPACT`, còn từ Bronze là `CONFIRMED_IMPACT`. Như vậy chưa thể kết luận view chắc chắn bị ảnh hưởng khi `status` ở nguồn đổi, nhưng cũng không được kết luận là không ảnh hưởng. Cần cặp sự kiện START/COMPLETE của job ingest có `columnLineage` cho cạnh nguồn → Bronze, như ca full: `results/lineage/full/impact.json` đạt 3/3 và chuyển thành `CONFIRMED_IMPACT`.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

`req-01` (agent_north đọc `orders_agent`, vùng NORTH) được `ALLOW_REGION` với vùng lấy từ registry, chạy 1 truy vấn và trả 1 hàng O-1042 có `masked_email = n***@orders.invalid` và ghi chú đã thay số điện thoại bằng `[PHONE]`; `req-03` (cùng agent nhưng xin vùng SOUTH) bị `REGION_DENIED`, `sql_calls` = 0 và `row_count` = 0 trong `results/audit.jsonl`. Trên bộ công khai detector không sai ca nào (`results/pii.json`: 78 TP, 0 FP, 0 FN, `errors` rỗng), nhưng nó vốn không thể nhận ra họ tên; nhãn `restricted` của `full_name` trong `contracts/customers.odcs.yaml` cùng projection cố định của view vẫn giữ cột này ngoài phản hồi dù detector bỏ sót. Theo Nghị định 356/2025/NĐ-CP Điều 3 khoản 1, 7, họ tên, số điện thoại và số định danh là dữ liệu cá nhân cơ bản, còn email và `customer_id` liên kết được với người cụ thể theo khoản 11. View đáp ứng một phần: chỉ công bố 6 cột, che email, thay span PII trong ghi chú và lọc theo vùng, nhưng email đã che cùng mã đơn vẫn có thể hỗ trợ liên kết nên đây chưa phải khử nhận dạng theo Luật 91/2025/QH15 Điều 2 khoản 11. Đề xuất giữ quarantine 30 ngày cho đối soát và phát lại rồi xóa an toàn, sớm hơn khi đã xong mục đích, theo nguyên tắc lưu trong thời gian phù hợp ở Luật 91/2025/QH15 Điều 3 khoản 4 và Điều 14.
