
# Hệ thống thiết kế UML có hỗ trợ AI

### Use Case Diagram và Class Diagram

Chỉnh sửa trên web · Cộng tác thời gian thực · Mô hình được tinh chỉnh


---

## 01. Bài toán và phạm vi

```mermaid
flowchart LR
    R[Mô tả yêu cầu] --> U[Use Case Diagram]
    R --> C[Class Diagram]
    U --> W[Editor trên web]
    C --> W
    W --> E[Chỉnh sửa và cộng tác]
```

- Hỗ trợ tiếng Việt và tiếng Anh
- AI đề xuất sơ đồ, người dùng kiểm tra và hoàn thiện
- Phạm vi: Use Case và Class Diagram

---

## 02. Kiến trúc hệ thống

**Kiến trúc mục tiêu theo kế hoạch**

```mermaid
flowchart TB
    UI[Trình duyệt / Editor] --> GW[API Gateway]
    UI <-->|WebSocket| CO[Collaboration / Yjs]
    GW --> AU[Auth]
    GW --> PR[Project]
    GW --> AI[AI Orchestration]
    GW --> ST[Stats]
    AI --> AG[AI Gateway]
    AG --> MO[Ollama / Qwen3 fine-tune]
    AI -->|IR đã kiểm tra| CO
    CO --> DB[(Snapshots / PostgreSQL)]
    AI --> MQ[RabbitMQ / Usage events]
    MQ --> ST
```

AI xử lý nội dung sơ đồ; Collaboration áp dụng kết quả và đồng bộ.

---

## 03. Biểu diễn trung gian dùng chung

```mermaid
flowchart LR
    M[Mô hình AI] --> IR[IR JSON / Schema v1.2]
    E[Editor] <--> IR
    IR --> V[Schema + Lint]
    IR --> P[Render / Export]
    IR --> D[Dữ liệu và đánh giá]
```

- Actor, use case, class, quan hệ và ràng buộc
- Tọa độ và kích thước nằm ngoài IR
- Thư viện dùng chung: `uml_schema`

---

## 04. Ba nhiệm vụ của mô hình

| Nhiệm vụ | Đầu vào | Đầu ra |
|---|---|---|
| Generation | Yêu cầu | Sơ đồ mới |
| Edit | Yêu cầu + sơ đồ + lệnh sửa | Sơ đồ sau chỉnh sửa |
| Repair | Yêu cầu + sơ đồ lỗi + lỗi nếu có | Sơ đồ đã sửa |

**Mỗi lượt trả một sơ đồ hoàn chỉnh bằng JSON.**

Edit: thêm, cập nhật, xóa hoặc kết hợp thao tác; giữ nguyên phần không liên quan.

---

## 05. Luồng AI khi sử dụng sản phẩm

**Luồng mục tiêu**

```mermaid
flowchart LR
    A[Yêu cầu người dùng] --> B[Prompt dùng chung]
    B --> C[Qwen3 qua Ollama]
    C --> D[IR JSON]
    D --> E[Schema + Lint]
    E -->|Hợp lệ| F[Apply vào Yjs]
    E -->|Có lỗi| G[Repair có giới hạn]
    G --> E
    F --> H[Layout + Đồng bộ]
```

Hệ thống tính thay đổi trước/sau để hiển thị thông báo.

---

## 06. Pipeline xây dựng dữ liệu

**Pipeline offline đã triển khai và chạy thật**

```mermaid
flowchart LR
    A[Seed / Lĩnh vực, kích thước, ngôn ngữ] --> B[Worker / Antigravity + Gemini]
    B --> C[Gate / JSON, schema, lint, render]
    C --> D[Review độc lập / Codex và Claude]
    D --> E[Phân xử bằng code]
    E -->|Lỗi xác nhận| F[Sửa tối đa 2 vòng]
    F --> C
    E -->|Chấp nhận| G[Loại trùng / Chia tập]
    G --> H[Generation + Edit + Repair]
```

Source = yêu cầu + Use Case + Class. Record = một cặp đầu vào/đầu ra.

---

## 07. Kiểm soát chất lượng dữ liệu

```mermaid
flowchart TB
    P[Packet dữ liệu] --> J1[Codex / Đánh giá độc lập]
    P --> J2[Claude / Đánh giá độc lập]
    J1 --> K[Code tổng hợp bằng chứng]
    J2 --> K
    K --> A[Chấp nhận]
    K --> F[Sửa lỗi có hai bên xác nhận]
    K --> Q[Cách ly hoặc loại]
```

- Đủ yêu cầu, không tự bịa, không mâu thuẫn nghiệp vụ
- Checkpoint và nguồn gốc cho từng lần xử lý
- AI review vẫn có thể bỏ sót lỗi

---

## 08. Tiến độ hiện tại

| Đã có | Bước tiếp theo |
|---|---|
| Schema v1.2, lint, prompt dùng chung | Hoàn tất dữ liệu và loại trùng |
| 11 mẫu chuẩn đóng băng | Chia tập, tạo edit/repair |
| Pipeline đã chạy thật | Phát hành dataset |
| Các nguồn được duyệt từng phần | Fine-tune và đánh giá |

**`w45_mass`: 320 nguồn kế hoạch, 172 nguồn được chấp nhận**

Snapshot: 00:21 ngày 03/10/2026, giờ Việt Nam. Chưa phải số record dataset cuối cùng.

---

## 09. Kế hoạch huấn luyện và triển khai

```mermaid
flowchart LR
    D[Dataset đóng băng] --> B[Baseline Qwen3-8B]
    D --> T[QLoRA / Unsloth / Kaggle]
    T --> A[Adapter / Mô hình tinh chỉnh]
    B --> E[Đánh giá cùng test]
    A --> E
    E --> O[Đóng gói GGUF / Ollama]
    O --> W[Tích hợp web]
```

Mục tiêu **1.500 record gốc train + validation**:

Generation **825** · Edit **450** · Repair **225**

---

## 10. Đánh giá hiệu quả fine-tuning

```mermaid
flowchart LR
    T[Tập test cố định] --> B[Qwen3-8B gốc]
    T --> F[Qwen3-8B có ví dụ]
    T --> FT[Qwen3-8B fine-tune]
    B --> M[Cùng bộ chỉ số]
    F --> M
    FT --> M
```

- JSON hợp lệ và lint pass
- F1 phần tử, độ đúng quan hệ
- Edit đúng yêu cầu, bảo toàn phần không đổi
- Repair và thời gian xử lý

---

## 11. Đóng góp và nội dung xin góp ý

**Đóng góp dự kiến**

- IR thống nhất giữa AI và editor
- Dữ liệu có kiểm tra và truy vết
- Mô hình chuyên biệt cho generation, edit, repair
- Thực nghiệm so sánh và tích hợp vào web

**Xin ý kiến thầy**

Phạm vi chức năng · Mức kiểm tra dữ liệu/test · Thí nghiệm ưu tiên
