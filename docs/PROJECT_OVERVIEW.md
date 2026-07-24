# Project Overview — AI Agent System cho Verification Planning & Automation

> **NanoChip · AI Team · Digital Verification**
> Bản overview cập nhật — phản ánh định hướng mới: hệ thống tập trung vào **lập kế hoạch & điều phối (planning/orchestration)** cho verification process, còn phần **code implementation giao cho Claude Code**.

---

## 1. Tổng quan

Dự án xây dựng một hệ thống **multi-agent AI** đóng vai trò **"verification planner"** cho đội ngũ kỹ sư Verification tại NanoChip.

Thay vì cố gắng tự sinh trực tiếp testbench/assertion, hệ thống tập trung vào phần **tư duy & chiến lược (thinking layer)** của quy trình verification: đọc hiểu spec, đề xuất verification scenario / testcase, phân tích code coverage, gợi ý hướng debug từ log — rồi **đóng gói toàn bộ thành một verification plan** có cấu trúc, sẵn sàng để thực thi.

Phần **thực thi code** (viết UVM component, sequence, SVA, script...) được giao cho **Claude Code** dựa trên plan mà hệ thống agent sinh ra. Sự phân vai này là điểm cốt lõi:

- **Agent system** = bộ não lập kế hoạch (phân tích, đề xuất, tổng hợp, đóng gói plan).
- **Claude Code** = tay thực thi (biến plan thành code chạy được).

Mục tiêu không phải thay thế kỹ sư Verification, mà **cắt giảm thinking time và verify time** — để họ tập trung vào phần đòi hỏi tư duy sâu (corner case analysis, root-cause debug, kiến trúc verification plan tổng thể).

---

## 2. Bối cảnh & Vấn đề (Problem Statement)

Trong quy trình Digital Verification hiện tại, phần lớn thời gian của kỹ sư **không nằm ở việc gõ code**, mà nằm ở khâu suy nghĩ và lập kế hoạch:

- **Đọc và hiểu spec**: spec chuẩn (AXI, AHB, PCIe, DDR...) hoặc spec nội bộ dài hàng trăm trang, nhiều signal table, timing diagram, corner case rải rác — tốn thời gian trích xuất đúng thông tin cần dùng. *(Với kỹ sư senior thì đây là việc quen thuộc, nhưng lại là bài toán khó với AI.)*
- **Nghĩ ra verification strategy**: từ spec, phải quyết định cần verify những gì, testcase nào, coverage model ra sao, ưu tiên corner case nào.
- **Phân tích coverage**: tìm hole, quyết định cần thêm test gì để đóng.
- **Debug từ log/waveform**: khoanh vùng nguyên nhân fail trong hàng nghìn signal, hàng triệu cycle.
- **Regression**: quản lý, tối ưu, phân tích kết quả hàng nghìn test.

Đây đều là tác vụ tốn **"thinking time"** cao nhưng có pattern rõ ràng và lặp lại giữa các project — đặc biệt khi nhiều project dùng chung protocol nền. Đây chính là chỗ AI Agent tạo giá trị lớn nhất: **tái sử dụng tư duy đã bỏ ra ở project trước.**

---

## 3. Mục tiêu dự án (Goals)

**Mục tiêu tổng thể**: Xây dựng hệ thống AI Agent nhận spec đầu vào và trả ra một **verification plan có cấu trúc, đóng gói, thực thi được** — đồng thời lưu lại tri thức của mỗi project thành công để tái sử dụng cho project sau.

**Các mục tiêu cụ thể**:

- **Phân tích spec** — trích xuất signal/timing/protocol rule, tóm tắt phần liên quan.
- **Đề xuất verification scenario / testcase** — sinh danh sách test scenario cần cover từ spec, có mô tả intent.
- **Phân tích code coverage** — đọc coverage report, chỉ ra hole, đề xuất test bổ sung để đóng.
- **Đề xuất hướng debug** — từ log/waveform, khoanh vùng nguyên nhân fail khả dĩ.
- **Tổng hợp mọi ideas khả thi** — gom tất cả đề xuất (testcase, assertion điểm, coverage target, risk) thành một tập ideas có thể thực thi.
- **Đóng gói verification plan** — output cuối là một plan có cấu trúc cho dự án (scope, testcase list, coverage goal, assertion target, risk, thứ tự ưu tiên).
- **Lưu & tái sử dụng** — project hoàn thành thành công được lưu vào **project knowledge base** để các project sau (nhất là derive từ cùng protocol) kế thừa thay vì làm lại từ đầu.
- **Bàn giao cho Claude Code** — plan được cấu trúc đủ rõ để Claude Code thực thi phần coding.

> **Lưu ý**: Đây là các mục tiêu ban đầu. Team sẽ clarify bài toán dần và **update scope** qua các buổi thảo luận.

---

## 4. Kiến trúc giải pháp (Solution Architecture)

### 4.1 Nguyên tắc phân vai: Planning Layer vs Execution Layer

Điểm khác biệt cốt lõi của kiến trúc mới là tách bạch hai lớp:

| Lớp | Ai đảm nhiệm | Trách nhiệm |
| --- | --- | --- |
| **Planning / Thinking Layer** | Multi-agent system (LangGraph) | Phân tích spec, đề xuất testcase/coverage/debug ideas, tổng hợp và đóng gói verification plan |
| **Execution Layer** | **Claude Code** | Nhận plan → viết UVM code, SVA, script, testbench skeleton chạy được |
| **Knowledge Layer** | Project Knowledge Base (DB) | Lưu plan + tri thức project thành công, cho phép tái sử dụng |

Lợi ích: agent system không phải "gánh" cả việc tạo code chính xác từng dòng (nơi hallucination nguy hiểm nhất); thay vào đó nó tạo ra **plan có cấu trúc, dễ review**, còn Claude Code — vốn mạnh về coding và có khả năng chạy/iterate — lo phần biến plan thành code. Hiệu quả tổng thể cao hơn và ranh giới trách nhiệm rõ ràng hơn.

### 4.2 Multi-Agent System (LangChain + LangGraph)

Hệ thống planning được thiết kế **multi-agent**, điều phối bằng **LangGraph** (thay vì một agent monolithic) vì:

- Mỗi tác vụ (đọc spec, đề xuất testcase, phân tích coverage, đề xuất debug...) có domain riêng, cần prompt/tool/context khác nhau → tách thành agent chuyên biệt dễ maintain và đánh giá độc lập.
- LangGraph mô hình hóa luồng dưới dạng **state graph** có conditional edges, hỗ trợ **human-in-the-loop checkpoint** — kỹ sư review/approve plan trước khi bàn giao cho Claude Code. Rất quan trọng vì plan ảnh hưởng trực tiếp tới chất lượng verification.
- Dễ retry/resume một node cụ thể khi fail thay vì chạy lại toàn bộ pipeline.

**Các agent dự kiến**:

| Agent | Vai trò |
| --- | --- |
| Spec Analyzer / RAG Agent | Ingest spec, trả lời câu hỏi, trích xuất signal/timing/protocol rule |
| Testcase Proposer Agent | Đề xuất danh sách verification scenario / testcase cần cover từ spec |
| Coverage Analyst Agent | Phân tích coverage report, chỉ ra hole, đề xuất test bổ sung |
| Assertion Planner Agent | Xác định các điểm cần assertion (SVA target) từ protocol/timing rule — *mô tả intent, không tự sinh code* |
| Log / Debug Advisor Agent | Đọc log/waveform, đề xuất hướng khoanh vùng nguyên nhân fail |
| Plan Packager Agent | Tổng hợp toàn bộ đề xuất thành verification plan có cấu trúc |
| Orchestrator (Supervisor) | Điều phối, quyết định agent chạy tiếp theo, quản lý checkpoint & knowledge base |

### 4.3 RAG Pipeline cho việc đọc spec

Vì spec chuẩn (AXI, PCIe, DDR...) thường rất dài và chứa nhiều bảng/tín hiệu, RAG pipeline cần tối ưu riêng, không dùng chunking mặc định:

- **Structure-aware chunking**: tách theo section/sub-section, giữ nguyên signal table và timing diagram thành chunk riêng (không cắt giữa bảng).
- **Table & register-map extraction**: xử lý riêng các bảng thành structured data (JSON/dataframe) thay vì text thô → retrieval chính xác hơn khi hỏi về signal cụ thể.
- **Hierarchical retrieval**: retrieve cấp section trước (đúng ngữ cảnh chương/phần), rồi mới retrieve chunk chi tiết → giảm nhiễu với spec dài.
- **Hybrid search**: kết hợp keyword search (tên signal, mã lỗi) với semantic search (câu hỏi tự nhiên) vì thuật ngữ kỹ thuật cần match chính xác.

### 4.4 Project Knowledge Base — lưu & tái sử dụng project thành công

Đây là phần giá trị tích lũy dài hạn: **mỗi project verification hoàn thành thành công trở thành tài sản tái sử dụng, không làm lại từ đầu.**

**Ý tưởng**: Khi một project được verify xong và đạt sign-off, hệ thống lưu lại vào **project knowledge base** (versioned):

- Verification plan cuối cùng (đã được kỹ sư approve).
- Structured knowledge của protocol: signal list, transaction rule, timing rule, corner case đã biết.
- Testcase list & coverage model đã dùng.
- Bài học debug (các fail pattern đã gặp và cách khoanh vùng).

**Khi có project mới derive từ protocol đã biết** (custom AXI variant, protocol nội bộ derive từ AXI...), pipeline sẽ:

1. **Load baseline knowledge** của protocol nền đã có — không re-ingest lại spec gốc.
2. **Diff spec mới với baseline** — xác định phần mở rộng/thay đổi (signal mới, rule sửa, timing khác).
3. **Chỉ xử lý phần delta** (parse, embed, distill).
4. **Merge thành version mới kế thừa baseline** (ví dụ: `AXI-Base` → `AXI-NanoChip-v1`), thay vì tạo knowledge base độc lập.

**Lợi ích**:

- Giảm mạnh compute + thời gian cho các project sau dùng chung protocol nền.
- Nhất quán: mọi project dựa trên AXI tham chiếu cùng một baseline hiểu biết.
- Truy vết ngược: biết rõ phần nào là "chuẩn AXI", phần nào là "customize riêng NanoChip".

**Về mặt kỹ thuật**, knowledge base cần kết hợp:

- **Vector store** (embedding-based) cho retrieval ngữ nghĩa.
- **Structured knowledge store** (JSON/graph DB) cho signal list, rule, version metadata — để diff giữa các version một cách chính xác, không chỉ dựa vào similarity search.

---

## 5. Luồng hoạt động end-to-end (Workflow)

```
Input: Spec mới (PDF/Word)
   │
   ▼
Orchestrator: protocol này đã có trong knowledge base chưa?
   │
   ├── Chưa có ── Spec Analyzer Agent: full ingest (chunk, embed, distill)
   │
   └── Đã có ─── Diff spec mới với baseline → chỉ ingest phần delta
   │
   ▼
Planning Layer (multi-agent):
   Testcase Proposer → Coverage Analyst → Assertion Planner → Log/Debug Advisor
   → tổng hợp mọi ideas khả thi
   │
   ▼
Plan Packager Agent: đóng gói thành Verification Plan có cấu trúc
   │
   ▼
Human-in-the-loop checkpoint (kỹ sư review / approve plan)
   │
   ▼
Bàn giao cho Claude Code → thực thi coding (testbench, SVA, script)
   │
   ▼
Chạy trong regression pipeline hiện có
   │
   ▼
Project thành công (sign-off) → lưu plan + knowledge vào Project Knowledge Base
   → tái sử dụng cho project sau (baseline / delta)
```

---

## 6. Output — Verification Plan Package

Output chính của hệ thống là một **verification plan đóng gói**, ví dụ gồm:

- **Scope & assumption**: phần nào của DUT sẽ được verify, giả định gì.
- **Testcase list**: danh sách scenario cần cover, mỗi cái có intent & priority.
- **Coverage goals**: functional/code coverage target, các hole cần chú ý.
- **Assertion targets**: các protocol/timing rule cần assertion (mô tả, chưa phải code).
- **Debug hints**: fail pattern đã biết & hướng khoanh vùng.
- **Risk & priority**: thứ tự ưu tiên theo rủi ro.
- **Handoff spec cho Claude Code**: định dạng đủ rõ để Claude Code sinh code.

Plan này vừa là deliverable cho kỹ sư, vừa là input cho Claude Code, vừa là artifact được lưu vào knowledge base.

---

## 7. Success Metrics / KPIs

- % giảm thời gian từ nhận spec → có verification plan đầu tiên.
- % giảm thời gian re-process khi làm project derive từ protocol đã biết (so với làm từ đầu).
- Tỷ lệ testcase/assertion target được kỹ sư approve mà không cần sửa nhiều.
- Thời gian trung bình để đóng một coverage hole (trước/sau khi có Coverage Analyst).
- Tỷ lệ code do Claude Code sinh từ plan chạy được / cần chỉnh tay.
- Mức độ adoption của team Verification (số kỹ sư dùng thường xuyên).

---

## 8. Rủi ro & Thách thức (Risks & Challenges)

- **Độ chính xác của RAG** trên nội dung nhiều bảng/tín hiệu — cần structure-aware chunking, không dùng chunking mặc định.
- **Chất lượng plan**: plan sai (thiếu testcase quan trọng, coverage goal lệch) sẽ kéo theo cả phần Claude Code thực thi sai → bắt buộc human-in-the-loop review plan trước khi bàn giao.
- **Ranh giới Planning ↔ Execution**: cần định nghĩa rõ format handoff giữa agent và Claude Code để tránh mơ hồ khi thực thi.
- **Bảo mật/IP**: spec nội bộ & spec derive từ chuẩn thương mại là tài sản nhạy cảm — cân nhắc deployment on-premise/private thay vì API public tùy chính sách công ty.
- **Chi phí xử lý**: spec dài hàng trăm trang — tối ưu để không tốn quá nhiều token/compute mỗi lần ingest.
- **Semantic diff giữa các version spec** khó hơn text diff — cần thiết kế kỹ phần so sánh baseline vs spec mới.
- **Knowledge base drift**: khi nhiều version tích lũy, cần cơ chế versioning & governance để tri thức không mâu thuẫn nhau.

---

*Tài liệu này là bản overview cập nhật theo định hướng mới (planning-first, execution giao cho Claude Code). Sẽ tiếp tục update khi kiến trúc và scope được chốt chi tiết hơn qua các buổi thảo luận với team.*
