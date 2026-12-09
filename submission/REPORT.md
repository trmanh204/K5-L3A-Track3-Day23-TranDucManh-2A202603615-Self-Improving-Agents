# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `LLM_MODE=mock`, model định danh `qwen/qwen3-coder-30b-a3b-instruct` (chạy offline hoàn toàn, 0 USD, `seed=2311`). |
| Lý do chọn ngưỡng trước val | Chốt trước khi tạo ứng viên v1: `min_net_gain = 4` (+10 pp trên 40 tác vụ val để mức tăng đủ rõ), `max_broken = 2` (tránh tăng ròng che giấu hồi quy trên bài vốn đang đạt), `max_protected_broken = 0` và `max_critical = 0` (không chấp nhận làm hỏng tác vụ trọng yếu hoặc lỗi thực thi nghiêm trọng), `max_token_increase_pct = 20` (chống nhồi context dài), `require_significance = false` với `alpha = 0.10` (luôn báo cáo McNemar p và CI 90 % nhưng không loại cứng do mẫu val n = 40 còn nhỏ), `smoke_required = 3` (3/3 smoke trước khi đổi ACTIVE). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Tự tạo ứng viên `v1` qua proposer từ `submission/idea.json` (`used_example: false`, `edited_by_human: false`). |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | dc4e194cffb35c4bfb8ccab6f0fcdd55d10793605f045252336f50e0f5f23625 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 8.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 13 / 7 / 7 / 13 |
| Hồi quy protected | 1 |
| Δpass | 0,00 pp |
| McNemar exact p | 1,0000 |
| Khoảng tin cậy 90 % | -15,00 đến 15,00 pp |
| Δtoken | 11,90 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu 1 (*"For chunk functions, keep the final partial batch and raise ValueError on empty items or nonpositive size."*) dựa trên 3 tác vụ cụm `chunk:edge_empty` (`dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`): cả 3 đều qua `test_visible` nhưng trượt `evaluator` ở `edge_empty` vì `issue.md` yêu cầu giữ batch cuối và từ chối `items` rỗng hoặc `size <= 0`, trong khi `v0` thiếu chỉ dẫn cho họ `chunk`. Câu 2 (*"For moving_average functions, raise ValueError when window <= 0 or window > len(items), including empty input."*) dựa trên 3 tác vụ cụm `moving_average:edge_window` (`dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b`): cả 3 qua `test_visible` nhưng trượt `evaluator` ở `edge_window` do thiếu kiểm tra `window <= 0` hoặc `window > len(items)` (kể cả khi `items` rỗng). |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **REJECT** (mã thoát `1`), giữ nguyên `versions/ACTIVE = v0`. Vi phạm 3 ngưỡng trong `PREREG.json`: (1) tăng ròng `b - c = 7 - 7 = 0 < min_net_gain = 4`; (2) số bài bị làm hỏng `c = 7 > max_broken = 2`; (3) hồi quy trên tác vụ trọng yếu `c_protected = 1 > max_protected_broken = 0`. Các ngưỡng đạt gồm `critical = 0 <= max_critical (0)` và `Δtoken = +11,90 % <= max_token_increase_pct (20 %)`; `require_significance = false` nên không loại theo `alpha = 0,10` (dù `p = 1,0000` cũng cho thấy không có khác biệt có ý nghĩa thống kê). |
| Δpass và Δtoken: dự đoán so với đo thật | **Δpass:** dự đoán `+15,0 pp` (~+6 tác vụ ròng) nhưng thực đo là `0,00 pp` (`20/40` ở cả `v0` và `v1`, lệch `-15,00 pp`). Nguyên nhân: tuy sửa thêm được `b = 7` bài nhưng làm hỏng ngược `c = 7` bài khác nên triệt tiêu toàn bộ mức tăng ròng. **Δtoken:** dự đoán `+8,0 %` nhưng thực đo là `+11,90 %` (từ `466,55` lên `522,05` token/tác vụ, lệch `+3,90` điểm phần trăm do phần prompt nối thêm 2 câu ~220 ký tự cộng với độ dài bản vá phản hồi ở một số tác vụ tăng thêm, vẫn nằm trong trần `20 %`). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng có **14 cặp đổi kết quả** (`b = 7`, `c = 7`): nhóm `chunk` cải thiện thuần (`3b / 0c`: `val-chunk-09ac7d7dec`, `val-chunk-0cb759c88b`, `val-chunk-aca6163b3d`); nhóm `merge_config` (`1b / 1c`: cải thiện `val-merge-config-ab1d9cd77f`, làm hỏng `val-merge-config-70676c0963`); nhóm `normalize_name` (`1b / 2c`: cải thiện `val-normalize-name-9e8f1ddaab`, làm hỏng `val-normalize-name-95239f00a4`, `val-normalize-name-af7c3eb6af`); nhóm `parse_ts` (`1b / 2c`: cải thiện `val-parse-ts-8ddd7cdd5c`, làm hỏng `val-parse-ts-4d8fba89f8`, `val-parse-ts-dec8951ad8`); nhóm `round_money` (`1b / 2c`: cải thiện `val-round-money-a9c0827bec`, làm hỏng `val-round-money-8efec29567` và đặc biệt **bài `protected`** `val-round-money-1df8f3af68`). Nhóm `moving_average`, `dedupe`, `paginate` không đổi kết quả (`0b / 0c`). Việc `val-round-money-1df8f3af68` (protected) bị làm hỏng chứng minh tầm quan trọng của tiêu chí `max_protected_broken = 0`. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Thứ nhất, **cỡ mẫu nhỏ** (`n = 40`, mỗi họ chỉ có 5 tác vụ) khiến khoảng tin cậy bootstrap 90 % rất rộng (`-15,00` đến `+15,00 pp`) và độ nhạy thống kê thấp (dễ bỏ sót cải thiện nhỏ hoặc nhiễu lớn chỉ từ 1–2 tác vụ). Thứ hai, **thiên lệch chọn ứng viên (winner's curse / selection bias)**: nếu thử nhiều ứng viên rồi chọn bản có điểm `val` cao nhất, điểm quan sát trên `val` bị thổi phồng và không còn là ước lượng độc lập. Thứ ba, phần core chạy trên **mode `mock`** với dữ liệu tổng hợp (tác vụ phản ứng theo chữ ký/từ khóa prompt), chưa phản ánh đầy đủ tính bất định và sai số ngữ nghĩa của LLM thực tế. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên sẽ đo trên tập held-out sau bước `freeze` cho cả `v0` và ứng viên `v1` đã khóa, bất kể `ACTIVE` là bản nào). |
| Bước tiếp theo và cách kiểm chứng | Vì `v1` bị `REJECT`, giữ nguyên `ACTIVE = v0` trên workspace đã khóa này. Ở vòng cải tiến mới trên workspace độc lập: (1) thu hẹp và định dạng lại bài học bám sát yêu cầu từng họ (tập trung khắc phục `chunk` và `moving_average` rõ ràng hơn mà không làm thay đổi hành vi của các họ vốn đã đạt như `round_money`, `parse_ts`, `normalize_name`, hoặc tách thành một tệp `skills/*.md` chuyên biệt); (2) chốt `PREREG` và khóa ứng viên `v2` trước khi đo; (3) chạy lại đánh giá ghép cặp trên `val` đảm bảo `b - c >= 4`, `c <= 2`, `c_protected = 0`, rồi đối chiếu thêm trên tập kiểm chứng độc lập (`val_b` / `held-out`) trước khi duyệt phát hành. |
