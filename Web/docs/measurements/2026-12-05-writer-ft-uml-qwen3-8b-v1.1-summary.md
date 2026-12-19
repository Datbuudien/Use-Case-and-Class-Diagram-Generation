# So sánh writer: thẳng / writer-1.1 / writer-ft — uml-qwen3-8b-v1.1, 2026-12-05

Nguồn: `2026-12-05-writer-ft-uml-qwen3-8b-v1.1-jobs.csv` (132 lượt) và `2026-12-05-writer-ft-uml-qwen3-8b-v1.1-scores.csv` (điểm so với IR gold của tập test `uml-v1.1.0`, `metrics.score_ir`). Protocol: `2026-12-03-writer-ft-protocol.md`. Số cặp use case gần trùng của 119 lượt thành công đã được tính lại từ IR lưu riêng, khớp CSV.

## Theo nhánh

| Chỉ số                                        | Thẳng | Writer-1.1 (prompt) | Writer-ft |
| --------------------------------------------- | ----: | ------------------: | --------: |
| Số lượt                                       |    44 |                  44 |        44 |
| Bản đề viết được (writer)                     |     – |                  44 |        44 |
| Dùng lại câu ngắn vì writer lỗi               |     – |                   0 |         0 |
| Số chữ đưa vào model sinh, trung vị           |    10 |                 215 |       219 |
| Job thành công                                |    37 |                  42 |        40 |
| JSON đúng schema ngay lần đầu (cả 2 sơ đồ)    |    34 |                  40 |        41 |
| Sạch lint không cần sửa (cả 2 sơ đồ)          |    29 |                  37 |        40 |
| Vòng sửa (repair), tổng                       |    10 |                   6 |         3 |
| **F1 use case (chính)**, trung bình           | 0.118 |               0.109 |     0.187 |
| F1 use case, trung vị                         | 0.043 |               0.106 |     0.148 |
| F1 use case, micro (tổng tp/dự đoán/gold)     | 0.119 |               0.124 |     0.195 |
| F1 actor, trung bình                          | 0.299 |               0.281 |     0.287 |
| F1 quan hệ use case (có loại), trung bình     | 0.055 |               0.035 |     0.084 |
| F1 class, trung bình                          | 0.213 |               0.237 |     0.228 |
| F1 thuộc tính, trung bình                     | 0.120 |               0.123 |     0.150 |
| F1 quan hệ class (có loại), trung bình        | 0.078 |               0.087 |     0.106 |
| Use case mỗi sơ đồ, trung vị (job thành công) |     7 |                   7 |         6 |
| Cặp use case gần trùng, tổng                  |     6 |                  11 |         5 |
| Lượt có ≥ 1 cặp gần trùng                     |     6 |                   9 |         5 |
| Thời gian writer, giây, trung vị              |     – |                17.8 |       4.8 |
| Lượt gọi writer mỗi bản đề, trung vị          |     – |                   2 |         1 |
| Token writer vào, trung vị                    |     – |                1601 |       129 |
| Token writer ra, trung vị                     |     – |                 557 |       269 |
| Thời gian job, giây, trung vị                 |  57.8 |                62.0 |      47.9 |
| Tới khi có sơ đồ, giây, trung vị              |  57.8 |                80.3 |      52.9 |
| Lượt gọi trả từ cache                         |     0 |                   0 |         0 |
| Lượt gọi dùng fallback                        |     0 |                   0 |         0 |

## F1 use case theo ngôn ngữ và nhóm nguồn (trung bình, chỉ mô tả)

| Nhóm                   |   n | Thẳng | Writer-1.1 (prompt) | Writer-ft |
| ---------------------- | --: | ----: | ------------------: | --------: |
| language=en            |  31 | 0.141 |               0.133 |     0.217 |
| language=vi            |  13 | 0.065 |               0.053 |     0.116 |
| slice=test-seed-golden |   8 | 0.218 |               0.177 |     0.150 |
| slice=seen-domain      |  16 | 0.120 |               0.127 |     0.248 |
| slice=unseen-domain    |  20 | 0.076 |               0.068 |     0.153 |

## So sánh cặp theo từng đầu vào

| Cặp                             | Chỉ số                              | Thắng | Hoà | Thua | p (dấu, 2 phía) | Kết luận                    |
| ------------------------------- | ----------------------------------- | ----: | --: | ---: | --------------: | --------------------------- |
| Writer-1.1 (prompt) → Writer-ft | **useCasesF1** (Δ trung vị 0.005)   |    22 |  12 |   10 |           0.050 | no evidence of a difference |
| Writer-1.1 (prompt) → Writer-ft | classesF1 (Δ trung vị 0.000)        |    17 |  12 |   15 |           0.860 | no evidence of a difference |
| Writer-1.1 (prompt) → Writer-ft | succeeded (Δ trung vị 0)            |     2 |  38 |    4 |           0.688 | no evidence of a difference |
| Writer-1.1 (prompt) → Writer-ft | actorsF1 (Δ trung vị 0.000)         |    15 |  18 |   11 |           0.557 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | ucRelationsF1 (Δ trung vị 0.000)    |    10 |  30 |    4 |           0.180 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | attributesF1 (Δ trung vị 0.012)     |    24 |   9 |   11 |           0.041 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | classRelationsF1 (Δ trung vị 0.000) |    11 |  23 |   10 |           1.000 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | lintCleanNoRepair (Δ trung vị 0)    |     7 |  33 |    4 |           0.549 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | repairRounds (Δ trung vị 0)         |     5 |  37 |    2 |           0.453 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | nearDuplicatePairs (Δ trung vị 0)   |     7 |  30 |    1 |           0.070 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | writerWallMs (Δ trung vị -13018)    |    44 |   0 |    0 |           0.000 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | writerTokensOut (Δ trung vị -291)   |    43 |   0 |    1 |           0.000 | chỉ mô tả                   |
| Writer-1.1 (prompt) → Writer-ft | timeToDiagramMs (Δ trung vị -25888) |    39 |   0 |    5 |           0.000 | chỉ mô tả                   |
| Thẳng → Writer-ft               | **useCasesF1** (Δ trung vị 0.000)   |    20 |  11 |   13 |           0.296 | no evidence of a difference |
| Thẳng → Writer-ft               | classesF1 (Δ trung vị 0.000)        |    19 |   6 |   19 |           1.000 | no evidence of a difference |
| Thẳng → Writer-ft               | succeeded (Δ trung vị 0)            |     6 |  35 |    3 |           0.508 | no evidence of a difference |
| Thẳng → Writer-ft               | actorsF1 (Δ trung vị 0.000)         |    12 |  14 |   18 |           0.362 | chỉ mô tả                   |
| Thẳng → Writer-ft               | ucRelationsF1 (Δ trung vị 0.000)    |    10 |  25 |    9 |           1.000 | chỉ mô tả                   |
| Thẳng → Writer-ft               | attributesF1 (Δ trung vị 0.000)     |    19 |   7 |   18 |           1.000 | chỉ mô tả                   |
| Thẳng → Writer-ft               | classRelationsF1 (Δ trung vị 0.000) |    14 |  19 |   11 |           0.690 | chỉ mô tả                   |
| Thẳng → Writer-ft               | lintCleanNoRepair (Δ trung vị 0)    |    14 |  27 |    3 |           0.013 | chỉ mô tả                   |
| Thẳng → Writer-ft               | repairRounds (Δ trung vị 0)         |     8 |  35 |    1 |           0.039 | chỉ mô tả                   |
| Thẳng → Writer-ft               | nearDuplicatePairs (Δ trung vị 0)   |     4 |  28 |    2 |           0.688 | chỉ mô tả                   |
| Thẳng → Writer-ft               | timeToDiagramMs (Δ trung vị -12432) |    30 |   0 |   14 |           0.023 | chỉ mô tả                   |

Thắng = nhánh sau tốt hơn nhánh trước trên cùng đầu vào (với thời gian, token, vòng sửa, cặp gần trùng: thấp hơn là tốt hơn). Kết luận theo protocol §6: "<nhánh> better" khi p < 0,05 (kiểm định dấu chính xác hai phía, bỏ cặp hoà), còn lại "no evidence of a difference". Chỉ số chính là F1 use case; F1 class và job thành công là phụ. Điểm tuyệt đối thấp vì câu ngắn mang ít thông tin hơn văn bản gold (protocol §8): chỉ đọc so sánh.
