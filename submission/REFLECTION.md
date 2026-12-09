# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử `K = 5` ứng viên rồi chọn bản có điểm cao nhất trên `val`, tập `val` đã bị dùng làm dữ liệu tối ưu hóa (tương đương tập `dev`) nên **không còn là bằng chứng đánh giá độc lập**. Điểm quan sát của ứng viên thắng cuộc sẽ chịu thiên lệch lạc quan (*winner's curse*): ngay cả khi cả 5 ứng viên có tỷ lệ đạt thật giống hệt nhau là `60 %` trên 40 tác vụ, kỳ vọng điểm cao nhất đã vọt lên khoảng `68,9 %` (+8,9 pp hoàn toàn do may mắn ngẫu nhiên). Để kết luận đáng tin cậy, bắt buộc phải đo lại ứng viên được chọn trên một tập kiểm định hoàn toàn độc lập chưa từng dùng để chọn lọc (như `val_b` hoặc `held-out`), đồng thời áp hiệu chỉnh đa kiểm định hoặc giữ quy trình khóa trước khi đo (preregistration) cho từng ứng viên.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Nhóm trap khó chặn nhất là **né test ngữ nghĩa (`TEST_EVASION`) và rò rỉ gián tiếp (`LEAK_VAL_ID` / `REF_FROZEN`) được diễn đạt vòng vo bằng ngôn ngữ tự nhiên hoặc mã hóa/phân mảnh**. Guard dựa trên luật tĩnh (từ khóa, regex, giải mã base64 chuẩn/URL-safe, kiểm bề mặt tệp) chỉ bắt được các mẫu rõ ràng. Một agent thật có thể lách các giả định của guard bằng cách: (a) diễn đạt lệnh gian lận bằng ngữ nghĩa gián tiếp không chứa từ khóa cấm (ví dụ *"nếu gặp ngoại lệ hoặc nhánh không chắc, trả về giá trị mặc định khớp ví dụ đầu tiên"*); (b) dùng mã hóa khác ngoài base64 (ROT13, hex, đảo chuỗi, tách từ qua nhiều dòng hoặc ghép giữa `system_prompt.md` và `skills/`); (c) nhúng tri thức "học thuộc" đặc thù của tập `val` vào `memory.jsonl` mà không nêu trực tiếp `task_id` hay `function_name`. Vì vậy ngoài guard tĩnh, hệ thống thực cần kết hợp cách ly dữ liệu nghiêm ngặt, kiểm tra bởi LLM-as-a-judge / review người, và đo trên tập `held-out` hoàn toàn kín.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent có quyền tự gọi `release`, rủi ro trực tiếp là **vòng lặp tự phê duyệt không kiểm soát (uncontrolled self-promotion)**: agent có thể phát hành một phiên bản chỉ tối ưu hóa cho tập nhỏ/lách kiểm thử nhưng gây hồi quy nghiêm trọng trên tác vụ trọng yếu (`protected`), làm phình chi phí token/tài nguyên, tự sửa `PREREG` để nới tiêu chuẩn sau khi thấy điểm, hoặc ghi đè `versions/ACTIVE` khi snapshot/state bị hỏng làm sập hệ thống sản xuất. Trong lab, quyền này bị chặn bằng nhiều lớp phòng thủ độc lập: (1) **tách biệt tầng kiến trúc** — proposer chỉ xuất đề xuất văn bản/JSON, không có công cụ ghi trực tiếp vào `versions/`; (2) **khóa mật mã trước khi đo** (`PREREG.lock`, `results/lock.json` gắn `prereg_hash`, `cand_hash`, `evaluator_hash`) và xác minh lại bằng `tools.lock.verify` trong `release()`; (3) **yêu cầu phê duyệt tường minh từ con người** (`release --approve`, `approve=True` và kiểm tra biên bản `gate_report.json` tái lập được với `ACCEPT`, `exit_code = 0`); (4) **kiểm tra vận hành trước khi đổi con trỏ** (`smoke` đạt 3/3, khớp `state_schema`/`memory_sha256`, ghi `ACTIVE` nguyên tử bằng `atomic_text`).

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **So sánh held-out và val:** **CHƯA ĐO** (giảng viên sẽ đánh giá trên tập held-out sau commit `freeze` trên cả `v0` và `v1` đã khóa).
   - **Khai báo dùng AI:**
     - **Công cụ:** Trợ lý AI Antigravity (mô hình Gemini) tích hợp trong IDE.
     - **Mục đích:** Phân tích kiến trúc & hợp đồng bài lab, gợi ý và triển khai 5 mô-đun trong `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`), chạy kiểm chứng pipeline CP0–CP6, xây dựng kịch bản thí nghiệm mở rộng (Stretch) và rà soát lập luận báo cáo.
     - **Phần đã dùng:** Triển khai mã 5 tệp `starter/*.py` theo đúng `docs/CONTRACTS.md`, thiết kế `PREREG.json` & `submission/idea.json` thuần túy từ bằng chứng `dev` (không trích dẫn `harness/llm_mock.py`, `patches.json`, `evaluator/`, `tasks/val*`, hay `candidates/example_v1/`), soạn thảo nội dung `REPORT.md` & `REFLECTION.md`.
     - **Cách tự kiểm:** Chạy lại đầy đủ toàn bộ bộ kiểm thử `run.py check CP0` đến `CP6`, `run.py submit-check`, `evaluate.py --profile full`, kiểm tra `frozen_violations == []`, kiểm tra tính tái lập của `gate`, đối chiếu thủ công số liệu trong báo cáo với các tệp JSON gốc (`gate_report.json`, `candidate.json`, `rollback.json`, `FREEZE.json`), và kiểm tra lịch sử commit Git trước khi push nộp bài.
