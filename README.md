# 青禾社区议事直播

值班员用本场议题单和登记席位开放房间。甲开麦后取得本场独立发言任次。主持可切入该任次，随后交还话筒。控台失答时，主持按原请求查单。居民结束后，值班员在静音且所有动作结清时闭场，记录员再按闭场号领取原件。场记可追溯每个可听段、居民原任次和主持插话出处。

## 运行

使用 Python 3.11 标准库。运行平台提供的完整回归入口和正常演示。

```sh
python3 -B check_project.py
python3 -B demo.py
```

手动启动本机服务时，明确指定两个 SQLite 文件。首次启动建表，重复启动保留操作人登记的数据和既有实播、回执及闭场件。演示使用临时目录，登记由演示程序请求提交。

```sh
python3 -B -m session.http --control-db control.sqlite3 --air-db air.sqlite3 --port 8080
```

## JSON HTTP

服务监听 `127.0.0.1`。以下入口均使用 POST 和 UTF-8 JSON 对象。标识符是非空字符串，保持大小写和内容。房间号最长 64 字符，请求号和席号最长 96 字符。返回的任次、插话和闭场标识可直接用于后续调用。

| 路径 | 请求字段 | 成功结果 |
| --- | --- | --- |
| `/open_room` | `room`, `request_id`, `agenda`, `seats` | `status=open` 及登记资料 |
| `/start_turn` | `room`, `request_id`, `seat_id` | `status=started`, `turn_id`, `air_id` |
| `/end_turn` | `room`, `request_id`, `turn_id` | `status=ended`, `turn_id`, `air_id` |
| `/interrupt` | `room`, `request_id`, `turn_id` | `status=interrupted`, `interruption_id`, `turn_id`, `air_id` |
| `/yield` | `room`, `request_id`, `interruption_id` | `status=restored` 或 `not_restored`，附原任次、插话号和 `air_id` |
| `/retopic` | `room`, `request_id`, `turn_id`, `topic` | `status=applied`、四个请求字段和正整数 `boundary`；待核为 `status=pending` |
| `/status` | `room`, `request_id` | 主持原单结果，或 `status=pending` |
| `/seal_room` | `room`, `request_id` | `status=sealed`, `record_id`, `agenda`, `room`, `segments` |
| `/read_record` | `room`, `record_id` | 已保存的原闭场件 |
| `/room` | `room` | 当前房间状态及登记资料 |
| `/turns` | `room` | 该房间的正式发言任次和状态 |
| `/air` | `room` | 诊断用的当前声源和已提交实播流水 |

`agenda` 为最长 200 字符的非空议题名称。`seats` 包含 1 至 64 个 `{"seat_id":"a","name":"甲"}` 形式的对象，席号不可重复。开场号全局独立。其余请求号按房间划分，发言开麦和结束共用一类，主持插话和返麦共用一类，闭场独立，改题号在本房间内独立使用。原单同参复领，异参返回 `request_conflict`。已受理的未结单可以同号同参续办。同一插话只接纳一个返麦号。第二次主持插话须在居民再次实际发言时才能成立。

`/retopic` 只能对本房间已开麦且未正式结束的原任次发起：未知房间或任次返回 404，改参或对已结束任次的新改题返回 409，证据未齐时返回 202，可同号同参续办或在重开、闭场后复领。改题分界 `boundary` 与实播 `air_id` 共用同一房间坐标，按实际生效先后递增且无须连续。任次在播时改题立即分段而声音连续；静音或主持在播时的改题不产生新段，只影响该任次后续实讲，主持段始终保留切入时的议题。房间有过实办改题后，`/air` 增加当前声源对应的 `topic` 和 `topic_origin`（静音均为 `null`），`actions` 仍只记录真实换声；未改题房间沿用原响应形状。闭场件在每个可听段上增加同名字段，各段保留原开声执 `origin` 与有效议题出处，静音不成段，改题未核清时闭场按待结处理。详见 `RETOPIC.md`。

成功返回 200。待核返回 202，响应包含 `room` 和 `request_id`。未经确认的响应不带实播号。错误响应包含 `error`，输入无效返回 400，未知房间、任次、插话、主持单或闭场件返回 404。未登记、音路占用、请求冲突、关房或未结清返回 409。闭场未结清后，可用原闭场请求号再办。没有声源变化的结束或未返麦结果中，`air_id` 为 `null`。

例如，按以下顺序从 `/open_room` 到 `/read_record` 提交。中间的 `turn_id`、`interruption_id` 和 `record_id` 分别取自实际响应。

```text
open_room   {"room":"r","request_id":"o","agenda":"步道照明","seats":[{"seat_id":"a","name":"甲"}]}
start_turn  {"room":"r","request_id":"s","seat_id":"a"}
interrupt   {"room":"r","request_id":"h","turn_id":"turn:1:r:s"}
yield       {"room":"r","request_id":"y","interruption_id":"interrupt:1:r:h"}
status      {"room":"r","request_id":"y"}
end_turn    {"room":"r","request_id":"e","turn_id":"turn:1:r:s"}
seal_room   {"room":"r","request_id":"c"}
read_record {"room":"r","record_id":"seal:1:r:c"}
```

## 场记口径

`air_id` 是从 1 开始的房间内实播动作序号。每个动作包含前后声源和原请求出处。直接交还样例中，开麦、插话、返麦、结束依次为 1 至 4。场记输出甲 `[1,2)`、主持 `[2,3)`、原甲 `[3,4)`。每段的 `origin` 含启段 `air_id`、原 `request_id`、居民任次与席号，以及适用的插话号。静音不生成段，序号只表示先后。空场封存为空清单，音路未闭合或证据不齐时返回 `unsettled`。已保存的场记按原房间和原号读取。

`session` 管登记和房间开闭，`turn` 管任次和发言操作，`chair` 管主持原单，`output` 管独占声源与实播原据，`record` 归集并保存闭场件。`tests` 通过环回 HTTP 覆盖并发开麦、扣留返麦、实播失答、重开、闭场和出处核对。
