# Short requests: direct vs writer (A) vs clarify + writer (A+B) — protocol

Fixed on 2026-11-30, **before any run**. The requests, answer sheets and domain terms are in
`Web/e2e/eval/short-requests/requests.json`, SHA-256 `af9b62d86c0769106088277aafb19c3c98e46bd657826442c0367a7e71120e31`;
`run.ts` refuses to start when the file's hash is not the one written here. Any later change to this protocol or to
that file is a deviation and is reported with the results.

**Change of 2026-12-02, before any run.** §2 names the writer prompt `writer-1.1` with its self-check instead of
`writer-1.0`: manual tries with the real models showed `writer-1.0` drafts that repeated one function under two
roles, split one job into vague verbs and stated rules needing a person without that person's action, and the
fine-tuned model drew duplicate use cases from them. §6 and §7 note the self-check where the writer's calls and times
are listed. The requests, answer sheets, answer rule, arms, metrics and decisions are unchanged; `requests.json` and
its SHA-256 are unchanged. The change is reported with the results.

## 1. Question

The fine-tuned model (`uml-qwen3-8b:v1.1`) was trained on requirements of 126–414 words (median about 270). Users
type requests of a few words. Does rewriting a short request into full requirements before generation — by the
base `qwen3:8b` writer, without (A) or with (A+B) clarifying questions answered first — give the fine-tuned model
an input it handles better than the short request itself?

## 2. Setup

- Platform from this repository (`npm run stack:up`), AI service defaults: two repair rounds, deterministic fixes on,
  one worker. Generation of both diagrams per job (use case, then class with the use case in context).
- Models on one Kaggle server, GPU T4 x2, one Cloudflare tunnel (`ml/serve/kaggle_serve_ollama.ipynb`):
  `uml-qwen3-8b:v1.1` behind LiteLLM `uml-default`, `qwen3:8b` behind `uml-writer`. Thinking off per request,
  temperature 0, no fallback model (no Gemini key: a fallback would show in the `fallbackCalls` column).
- Writer prompt `writer-1.1` with its self-check (`services/ai/app/writer/prompts.py`; the AI service defaults
  `AI_WRITER_PROMPT=writer-1.1`, `AI_WRITER_CHECK=true`; until 2026-12-02 this read `writer-1.0`, see the change note
  above): the draft prompt of `writer-1.0` plus three rules — each function once, under the role that does it, a
  shared one as one bullet naming both roles; concrete verbs, one bullet per job on one kind of data; a rule that
  needs a person to act has that person's action bullet — and one more writer call after the draft that checks it for
  these three faults and returns the corrected draft or the same text (step `draft_check`; an unusable answer keeps
  the first draft). Clarify is unchanged. Few-shot from the train split of `uml-v1.1.0` only
  (`source_a1d0a798920776d3304d`, `source_0ccb4db68ce0e7fa24e0`).
- One seed: decoding is greedy, but GPU arithmetic may still differ between runs; each request runs once per arm.

## 3. Requests

Twenty requests, 10 English and 10 Vietnamese, 4–20 words, written for this experiment:

| Id  | Lang | Words | Request                                                                 |
| --- | ---- | ----: | ----------------------------------------------------------------------- |
| r01 | en   |    11 | Build a system for a car wash where customers book washes.              |
| r02 | en   |     9 | I need diagrams for a hair salon booking app.                           |
| r03 | en   |    11 | Make a system for renting photo studio rooms by the hour.               |
| r04 | en   |     7 | Case management for a small law firm.                                   |
| r05 | en   |    10 | Software for a choir to organise members, rehearsals and performances.  |
| r06 | en   |     7 | A recipe sharing website for home cooks.                                |
| r07 | en   |    10 | System for a translation agency handling client orders and translators. |
| r08 | en   |    10 | Create diagrams for a tailor shop taking custom clothing orders.        |
| r09 | en   |     4 | Recording studio session booking.                                       |
| r10 | en   |     9 | An app to register runners for a city marathon.                         |
| r11 | vi   |     9 | tạo cho tôi sơ đồ tiệm sửa xe máy                                       |
| r12 | vi   |    11 | hệ thống đặt máy giặt cho tiệm giặt tự phục vụ                          |
| r13 | vi   |    11 | quản lý ký gửi và bán tranh cho một phòng tranh                         |
| r14 | vi   |    10 | làm sơ đồ cho dịch vụ tổ chức tiệc cưới                                 |
| r15 | vi   |     8 | cửa hàng cho thuê trang phục biểu diễn                                  |
| r16 | vi   |     9 | ứng dụng đặt thợ sửa điện nước tại nhà                                  |
| r17 | vi   |     9 | hệ thống tổ chức cuộc thi ảnh trực tuyến                                |
| r18 | vi   |    10 | xưởng gốm nhận làm gốm theo đơn đặt hàng riêng                          |
| r19 | vi   |     9 | quản lý cho thuê gian hàng ở hội chợ                                    |
| r20 | vi   |     9 | tạo sơ đồ cho dịch vụ trông trẻ theo giờ                                |

**Domains.** None of the 20 domains is a domain of the test split of `uml-v1.1.0` (banking, ecommerce, education,
gaming, healthcare, hr, iot, logistics, manufacturing, public_services, real_estate, travel — which also covers every
train domain) or of `ml/schema/samples` (bike rental station, cinema ticket booking, e-learning platform, gym
membership, hospital appointment, hotel reservation, library management, online food delivery, parking lot, ride
hailing, smart home IoT), nor of the user-study tasks (allotment garden, animal shelter, food bank). Checked by
`check-novelty.ts`: every domain term of every request has 0 hits in the 771 requirement texts and 25 domain labels
of `ml/data-pipeline` and `ml/schema/samples` — report `2026-11-30-short-requests-novelty.md`, result **PASS**.

Four terms of a first draft hit texts of other domains and were made specific before the check passed: `recipe`
(manufacturing: "assembly recipe"), `phòng thu` (word start of "đặt phòng thuộc", hotel), `motorbike` (a vehicle
type in parking lot and logistics texts), `ký gửi` / `consignment` (property listing, shipment consignment). They are
now `recipe shar`/`cooking recipe`, `phòng thu âm`, `motorbike repair`/`motorcycle repair`, `ký gửi tranh`/`art
consignment`. None of the hits was the request's own domain.

## 4. Arms

| Arm              | What is sent to the fine-tuned model                                                     |
| ---------------- | ---------------------------------------------------------------------------------------- |
| `direct`         | the short request as it is (what the panel does with "Sinh thẳng, không viết lại")       |
| `writer` (A)     | the draft of `POST /api/ai/requirements/draft` without answers, accepted unchanged       |
| `clarify-writer` | `POST …/clarify`; the questions answered by the rule below; the draft with those answers |
| (A+B)            | (or without, when there are no questions), accepted unchanged                            |

- **Answer rule (A+B), fixed now.** Each question, in order, gets the answer of the first category — `actors`,
  `rules`, `functions`, tried in that order — whose keywords it contains and that no earlier question took; otherwise
  its first suggestion; with no suggestion it is left blank (not sent). Keywords (lower-cased, NFC), from
  `lib.ts`: actors — who, whom, user(s), role(s), actor(s), people, staff, customer(s), member(s), participant(s),
  the word "ai", người dùng, vai trò, đối tượng, tác nhân, người nào, những ai; rules — rule(s), policy/policies,
  limit(s), constraint(s), condition(s), restriction(s), enforce(d), regulation(s), status(es), quy định, quy tắc,
  ràng buộc, điều kiện, giới hạn, chính sách, trạng thái; functions — task(s), function(s), feature(s), action(s),
  process(es), workflow(s), operation(s), activities, do, does, chức năng, tác vụ, công việc, tính năng, quy trình,
  thao tác, nghiệp vụ, làm gì, hoạt động. The answers per request are below (§5).
- **Writer failure.** When the writer gives no usable draft (an `error` event, a refused request), the short request
  is sent instead (`promptSource = short-fallback`), and the run counts in its arm as it is.
- **Infrastructure failure.** A run whose job fails with `model-error`, `model-timeout`, `collab-unavailable` or
  `interrupted`, or whose writer call fails with `model-error`, `model-timeout`, `internal`, a dropped stream, a
  network error or HTTP 5xx, is repeated once after 30 s in a new project (`infraRetries = 1`); the repeat counts,
  whatever its result.
- **Order and cache.** All 20 requests of `direct`, then of `writer`, then of `clarify-writer`; LiteLLM's response
  cache (Redis keys `litellm.cache:*` and the in-memory cache, by recreating the container) is purged before each
  arm. Any model call answered from the cache is reported (`cacheHits`) and makes the run exit with code 2.
- One account for the run (its daily token limit raised for the run), one new project per request and arm.

## 5. Answer sheets (A+B)

| Id  | actors                                                                                | functions                                                                                                                                                                | rules                                                                                                                                                            |
| --- | ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| r01 | Customers, the wash staff, and the shop manager who sets the wash packages and prices | Customers book a time slot and choose a package; staff check the car in and mark the wash finished; customers pay at the counter                                         | One car per time slot; a booking can be cancelled up to two hours before; packages are basic, full and premium                                                   |
| r02 | Clients, stylists, and a receptionist                                                 | Clients book an appointment with a stylist for a service; the receptionist confirms it and records the payment; stylists see their schedule                              | A stylist cannot have two appointments at the same time; each service has a duration and a price; after three no-shows a client can no longer book online        |
| r03 | Photographers who rent rooms, and the studio owner                                    | Photographers reserve a room for some hours and add equipment such as lights; the owner approves the reservation and records the deposit                                 | Rooms are rented by the hour; equipment can only be added to a confirmed reservation; a deposit of 30 percent is required                                        |
| r04 | Lawyers, paralegals, clients, and a managing partner                                  | Open a case for a client, assign lawyers, log hearings and deadlines, upload documents, and record billable hours                                                        | A case is open, in court, settled or closed; only the assigned lawyers can edit a case; billable hours need a description                                        |
| r05 | Singers, the conductor, and a secretary                                               | The secretary registers singers by voice part; the conductor schedules rehearsals and performances; singers confirm whether they attend                                  | Every singer has one voice part: soprano, alto, tenor or bass; a singer who misses three rehearsals in a row is not scheduled for the next performance           |
| r06 | Home cooks who post recipes, readers, and moderators                                  | Cooks publish recipes with ingredients and steps; readers rate and comment; moderators hide reported recipes                                                             | A rating is 1 to 5 stars, one per reader per recipe; a recipe needs at least one ingredient and one step; a recipe reported three times is hidden until reviewed |
| r07 | Clients, translators, and project managers                                            | Clients submit documents with a source language, a target language and a deadline; a project manager assigns a translator and a reviewer; the client receives an invoice | A translator only gets language pairs they are certified for; the reviewer must be a different person; the price is per word                                     |
| r08 | Customers, tailors, and the shop owner                                                | The shop records a customer's measurements, takes an order for a garment with fabric and style, schedules fittings, and records the payment                              | An order needs a 50 percent deposit; an order goes from measured to cut, fitting, finished and collected; each order has at least one fitting                    |
| r09 | Musicians or bands, sound engineers, and the studio manager                           | Musicians book a session in a studio room with an engineer; the engineer logs the hours and the tracks recorded; the manager invoices the session                        | Sessions are booked in blocks of two hours; an engineer works one session at a time; a cancellation less than 24 hours before is charged                         |
| r10 | Runners, race organisers, and staff at the start line                                 | Runners register for a distance and pay the fee; organisers assign bib numbers and start waves; finish times are recorded                                                | Distances are 5 km, 10 km, half and full marathon; registration for a distance closes when it is full; runners under 18 can only take the 5 km                   |
| r11 | Khách hàng, thợ sửa xe và chủ tiệm                                                    | Tiếp nhận xe và ghi tình trạng, thợ báo giá từng hạng mục sửa, khách đồng ý thì sửa, thanh toán khi nhận xe                                                              | Chỉ sửa khi khách đã đồng ý báo giá; phụ tùng thay thế bảo hành 3 tháng; phiếu sửa có trạng thái tiếp nhận, đang sửa, xong, đã giao                              |
| r12 | Khách hàng và nhân viên tiệm                                                          | Khách đặt máy giặt hoặc máy sấy theo khung giờ, nạp tiền vào tài khoản, nhân viên báo máy hỏng                                                                           | Mỗi lượt giặt 45 phút; đến trễ 10 phút thì mất lượt đặt; máy đang hỏng thì không đặt được                                                                        |
| r13 | Họa sĩ ký gửi tranh, khách mua và nhân viên phòng tranh                               | Họa sĩ ký gửi tranh kèm giá bán, phòng tranh trưng bày, khách mua tranh, phòng tranh trả tiền cho họa sĩ sau khi trừ hoa hồng                                            | Hoa hồng 30 phần trăm; tranh ký gửi tối đa 6 tháng rồi trả lại họa sĩ; mỗi bức tranh chỉ bán một lần                                                             |
| r14 | Cô dâu chú rể, nhân viên tư vấn và nhà cung cấp như nhà hàng, ban nhạc                | Tư vấn chọn gói tiệc, đặt ngày và nhà hàng, thêm dịch vụ hoa, nhạc, chụp ảnh, thanh toán theo đợt                                                                        | Đặt cọc 30 phần trăm khi ký hợp đồng; huỷ trước 30 ngày được hoàn một nửa tiền cọc; một nhà hàng chỉ nhận một tiệc mỗi buổi                                      |
| r15 | Khách thuê như đoàn văn nghệ, trường học và nhân viên cửa hàng                        | Khách chọn trang phục theo cỡ và số lượng, đặt ngày thuê và ngày trả, đặt cọc, cửa hàng kiểm tra khi nhận lại                                                            | Trả muộn tính phí theo ngày; trang phục hư hỏng phải bồi thường; một bộ không cho hai khách thuê trùng ngày                                                      |
| r16 | Khách hàng, thợ sửa và quản trị viên                                                  | Khách đặt lịch kèm mô tả sự cố, hệ thống giao cho thợ gần nhất, thợ báo giá và hoàn thành, khách đánh giá thợ                                                            | Thợ chỉ nhận việc thuộc chuyên môn điện hoặc nước; khách đánh giá từ 1 đến 5 sao sau khi xong; thợ có điểm trung bình dưới 3 sao bị tạm khoá                     |
| r17 | Thí sinh, giám khảo và ban tổ chức                                                    | Ban tổ chức tạo cuộc thi với chủ đề và hạn nộp, thí sinh nộp ảnh, giám khảo chấm điểm, ban tổ chức công bố giải                                                          | Mỗi thí sinh nộp tối đa 3 ảnh mỗi cuộc thi; điểm từ 1 đến 10; giám khảo không chấm ảnh của người thân                                                            |
| r18 | Khách đặt hàng, thợ gốm và quản lý xưởng                                              | Khách gửi yêu cầu mẫu, kích thước, số lượng; xưởng báo giá và hẹn ngày giao; thợ cập nhật tiến độ nặn, nung, tráng men                                                   | Đơn trên 50 sản phẩm phải đặt cọc 40 phần trăm; sản phẩm lỗi khi nung được làm lại miễn phí; đơn có trạng thái báo giá, đang làm, hoàn thành, đã giao            |
| r19 | Doanh nghiệp thuê gian hàng, ban tổ chức hội chợ và khách tham quan                   | Ban tổ chức tạo hội chợ và sơ đồ gian hàng, doanh nghiệp đăng ký thuê gian, thanh toán, khách đăng ký vé tham quan                                                       | Mỗi gian chỉ cho một doanh nghiệp thuê; thanh toán đủ trước 7 ngày nếu không gian được trả lại; gian góc giá cao hơn 20 phần trăm                                |
| r20 | Phụ huynh, người trông trẻ và quản trị viên                                           | Phụ huynh đặt người trông trẻ theo ngày giờ, ghi thông tin trẻ, người trông trẻ nhận ca, phụ huynh thanh toán và đánh giá                                                | Người trông trẻ phải được xác minh lý lịch; một ca tối thiểu 2 giờ; một người trông tối đa 3 trẻ một ca                                                          |

## 6. Metrics and decisions

Per run (one request in one arm), read from the platform — the job and its steps (`GET /api/ai/jobs/{id}`), the
`usage.recorded` events, the job's change set:

| Metric              | Definition                                                                                                                                                                                                |
| ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `succeeded`         | the job ended `succeeded`: both diagrams written                                                                                                                                                          |
| `schemaValidFirst`  | for both diagrams, the first model answer was one JSON object that passed the schema (lint errors allowed)                                                                                                |
| `lintCleanNoRepair` | for both diagrams, the first model answer was accepted as it was (after the deterministic fixes): no repair, no re-ask                                                                                    |
| `repairRounds`      | repair rounds of the two diagrams added                                                                                                                                                                   |
| `warnings`          | mild lint errors a succeeded job was written with                                                                                                                                                         |
| element counts      | actors, use cases, use case relations, classes (incl. interfaces, enums), class relations, constraints added by a succeeded job; `totalElements` = actors + use cases + classes + both kinds of relations |
| `promptWords`       | words of the text sent to the fine-tuned model                                                                                                                                                            |
| writer              | wall time of clarify + draft, the self-check included (script clock), number of writer calls (clarify, draft, `draft_check`), their model latency and tokens                                              |
| `jobTotalMs`        | job `finishedAt − createdAt`; `timeToDiagramMs` = writer wall time + `jobTotalMs` (no human reading time)                                                                                                 |

**Decisions, fixed now.** Primary metric `succeeded`; secondary `lintCleanNoRepair` and `schemaValidFirst`. For each
pair — `direct → writer` (does A help?) and `writer → clarify-writer` (do the questions add to A?) — the requests are
paired; a win is a request where the later arm is better, ties are dropped, and an exact two-sided sign test is run
on wins vs losses. The wording is:

- **"helps"** when p < 0.05 and wins > losses; **"hurts"** when p < 0.05 and losses > wins;
- **"no evidence of a difference"** otherwise — never "no difference" or "equivalent".

With 20 requests a verdict needs at least 6 discordant requests all in one direction (p = 0.031), 8 with at most one
the other way (p = 0.039), and so on. `direct → clarify-writer` is reported for reference only. Element counts,
repair rounds and times are reported per arm (medians) and paired (wins/ties/losses, median difference) as
description only: more elements is not better diagrams.

## 7. Outputs

`run.ts` writes, under `Web/docs/measurements/`: `<day>-short-requests-<label>-jobs.csv` (one row per run, every
metric above), `-writer.csv` (questions, answers, draft text, writer times, prompt version and the self-check's
outcome), `-calls.csv` (every model call: step,
attempt, outcome, model, cache hit, fallback, tokens, latency) and `-diagrams/` (the PlantUML of every generated
diagram, rendered by the dataset's own renderer). `summarize.ts` writes `-summary.csv` (every number of the tables,
one per row) and `-summary.md`. Every number reported in the README or the thesis is copied from the summary and
traces back to rows of the jobs CSV.

## 8. Optional: blinded rating by the owner

`blind.ts` puts every succeeded run's two diagrams under a random code, grouped by request and shuffled within it,
with the arm hidden (`-blind/sheet.csv`, `-blind/items/`; the key is a separate file). The owner rates each pair 1–5
for fit to the request (`fitUsecase`, `fitClass`; scale in the sheet's README), without opening the key.
`score-blind.ts` reports per arm and paired per request on the mean of the two ratings, with the wording of §6,
marked as one rater's qualitative signal. Ratings are never filled in by a script or by anyone but the rater.

## 9. Limits, stated in advance

- n = 20 requests, one run each per arm, one seed; only large, consistent effects can reach a verdict.
- The drafts are accepted unchanged and the answers come from a fixed sheet written by the author: no real user
  reviews, edits or answers — the product flow lets them, so arm A/A+B here is a lower bound of what review adds and
  also hides the cases where a user would reject a bad draft.
- The writer's few-shot and the fine-tuned model's training data share a format; a draft in that format is easier for
  the model by design — that is the point of the layer, not a leak (no request domain is in the dataset).
- Element counts and lint cleanliness say nothing about whether the diagram fits the request; only the optional
  blinded rating looks at fit, with one rater.
- Times are those of a Kaggle T4 through a tunnel, one worker, one run at a time.
