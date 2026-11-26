# 大盘日报、周一开盘计划和周报

按北京时间周一至周六 08:00 入队，12:00 前可补跑，周日休息。复用现有单进程后台及交易所交易日历。与美股买点及持仓复盘同时到点时依次执行，实际开始时间和到达时间可能顺延。周一早上用上个美股交易日的完整日线并纳入周末消息。周二至周五用最近完整日线，遇到休市明确标注沿用。周六用美股本周最后一个完整交易日，汇总实际交易日数、周区间、周收益以及已确认或失效的结构变化。每份报告同时标明北京时间报告日、美股数据日与下一交易日。

美股大盘简报使用独立任务。美股盘后行情阶段会准备同一交易日的 SPY 日线，即使关注池里没有 SPY。自动买点扫描照常执行并保留信号，发送阶段用 SPY 日线动能判断是否推送。

## 证据和执行条件

- **方向**：美股卡片首屏显示 SPY 日线动能和买点推送状态。SPY、QQQ 原有 EMA20/EMA50 方向、已完成周线方向和技术结构继续提供观察背景。两种计算使用各自原有价格口径，展示价位换算回对应交易日的报价尺度。
- **结构**：前高前低、两条均线、已确认高低点连出的趋势线以及历史结构区间，候选线以 0.15 ATR 为默认缓冲。展示最靠近现价的支撑和压力及近期关键变化。每天用前一交易日已知的水平判本日越线，随后只用已经完成的日线判断回踩、反抽、继续收盘确认或失效。两点趋势线只是结构候选。
- **量价**：相对过去 20 个常规完整交易日均量，默认大于等于 1.25 倍是放量、小于等于 0.80 倍是缩量。结合收盘在日内的位置、突破后偏离区间的 ATR 倍数，区分等待确认、等待回踩、观察试仓或加仓条件。成交量是 ETF 自身成交量；缩短交易日单独标记，不参与普通量比。
- **参与度**：RSP/SPY 五个交易日相对变化，高于 +0.30% 提示等权领先，低于 −0.30% 提示落后。日期须对齐，这是等权表现代理指标。 [RSP 官方资料](https://www.invesco.com/us/financial-products/etfs/product-detail?productId=RSP)
- **波动风险**：ATR14 描述价格波动。美股目标日的 VIX 收盘除以 √252，得到标普单交易日的粗略百分比波动参考，用于提示幅度。VIX 收盘日涨幅达 10% 或收盘达此前 20 日中位数的 1.2 倍时另标「波动偏高」，该标签需要完整基准窗口。 [Cboe VIX 定义及折算示例](https://www.cboe.com/insights/posts/what-the-vix-and-vix-1-d-indices-attempt-to-measure-and-how-they-differ)

`MARKET_BRIEF_SLOPE_SESSIONS`（5）、`MARKET_BRIEF_VOLUME_HIGH`（1.25）、`MARKET_BRIEF_VOLUME_LOW`（0.80）、`MARKET_BRIEF_LEVEL_BUFFER_ATR`（0.15）为可调初值。其他阈值是报告 v1 规则。缺核心 SPY 或 QQQ 时标资料待补；其他来源失败继续发布已知证据。

## SPY 日线动能与买点推送

沿用 `config/futu-macd-policy.json` 的富途 DIF/DEA、价格字段和 EMA 预热规则，默认 10/20/9。检查目标收盘及末段连续日线。DIF ≥ DEA 为「动能偏强」，正常推送。最近三根 MACD 柱都小于零且逐根上升，同时达到转强所需的上涨距离不超过 `MARKET_BRIEF_FLIP_MAX_ATR`（默认 0.5）倍 ATR14 时，为「动能修复」，买点标为观察信号。其余 DIF ＜ DEA 的情况为「动能偏弱」，暂停自动推送。目标日行情或计算数据缺失时显示「动能待确认」，也暂停推送。

转强参考价由当日快慢 EMA 和 DEA 反算，是下一根完整日线使 DIF ≥ DEA 的收盘价阈值。卡片用目标日收盘时的复权系数折回报价口径。计划任务结果保留 SPY 日期、行情快照、动能及放行证据。美股自动买点任务出现有效信号时按该门槛投递。持仓风险提醒、退出提醒、A 股和手动通知沿用原入口。

## CNN 情绪与 SPY 价格区间

- **CNN 情绪**：使用 CNN 发布的 0–100 分数、官方档位和更新时间。早于目标美股交易日的读数标为旧读数。来源失败或读数晚于指定简报时点时显示原因。 [CNN Fear & Greed 数据](https://production.dataviz.cnn.io/index/fearandgreed/graphdata)
- **SPY 次日开盘参考**：取最近至多 252 组相邻交易日的复权前收至次日开盘收益，至少 120 组。用第 16、84 百分位乘回当前报价尺度，展示历史样本的中间 68%。区间目标是下一正常交易时段的开盘价。
- **SPY 次日收盘期权估计**：沿用 `APCA_API_KEY_ID` 与 `APCA_API_SECRET_KEY`，请求下一个交易日到期的 Alpaca SPY 期权链。以收盘价上下 2% 内的最近有效同执行价 Call/Put 为样本。各报价须距目标常规收盘不超过 15 分钟、双边时间差不超过 5 分钟，且各自价差不超过报价中价的 25%。用两腿年化 IV 均值乘以 `√T`（报价到下一交易日常规收盘的 ACT/365 年数），得到以目标日 SPY 收盘为中心的一倍标准差区间。约 68% 是模型近似。默认 `MARKET_BRIEF_OPTION_FEED=indicative`，有 OPRA 权限时可设 `opra`。报价不足或回看旧日期时显示缺项原因，即时快照只提供最新报价。 [Alpaca 期权链](https://docs.alpaca.markets/us/reference/optionchain) · [Cboe 期权隐含波动估算](https://www.cboe.com/insights/posts/u-s-election-2024-what-the-options-data-says/)

## 新闻与 DeepSeek

首版自动读美联储货币政策、CPI 与美国就业报告的官方发布源，并标出下一交易日或下周的 CPI、就业报告和 FOMC 日程。正文使用标题与有限节选。BLS 的明确发布时间转北京时间，Fed 日历仅提供日期的会议只列美东日期。每条有来源链接；来源失败明确标注。 [Fed RSS](https://www.federalreserve.gov/feeds/feeds.htm) · [FOMC 日历](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) · [BLS RSS](https://www.bls.gov/feed/) · [BLS 日程](https://www.bls.gov/schedule/news_release/cpi.htm)

每份报告单独请求一次 DeepSeek（配置 `DEEPSEEK_API_KEY`，沿用 `DEEPSEEK_MODEL`），只发送压缩后的证据和已核实来源，结构化输出不超过 1100 token。程序校验 JSON、来源编号和模型新增的数字或链接；价格和风险条件来自程序本身。报告保存模型名称、消耗与分析状态。缺密钥、请求失败、结果不合格时仍能看程序报告。任务中断后只恢复未执行步骤，结果未知的模型请求和飞书投递不自动重复。 [DeepSeek JSON 输出](https://api-docs.deepseek.com/guides/json_mode/)

## 查看和部署

美股飞书卡片按「标普 500 · SPY」「纳斯达克 100 · QQQ」「结构观察」顺序展示。标普区块包括动能、自动买点状态、行情和分行显示的 VIX、CNN 情绪、次日开盘与期权区间。QQQ 在分隔线后单独展示，观察计划、最近日程和简短解读放在最后。副标题显示收盘与下一交易日。终端文本预览展开断行并省去 Markdown 加粗标记。 [飞书卡片富文本规范](https://open.feishu.cn/document/feishu-cards/card-json-v2-components/content-components/rich-text)

```bash
bash update.sh
.venv/bin/python -m stock_research.schedule_cli market-brief
.venv/bin/python -m stock_research.schedule_cli market-brief --report weekly
.venv/bin/python -m stock_research.schedule_cli market-brief --date 2026-11-07 --json
# 读取最近归档并预览新版卡片，可再加 --json 查看卡片结构
.venv/bin/python -m stock_research.schedule_cli market-brief --card
# 用当前代码即时生成美股大盘飞书卡片
.venv/bin/python -m stock_research.schedule_cli market-push
# 按北京时间简报日期生成飞书卡片 JSON
.venv/bin/python -m stock_research.schedule_cli market-push --date 2026-11-25 --json
# 查找此前归档的卡片与投递记录
.venv/bin/python -m stock_research.schedule_cli market-push --archived --session 2026-11-25 --json
# 用服务配置做只读鉴权检查，不生成模型内容或发飞书
.venv/bin/python -m stock_research.schedule_cli deepseek-check
# 即时预览，可联网补基准行情、读取官方来源并调用模型；不发送或写正式简报档案
.venv/bin/python -m stock_research.schedule_cli market-brief --preview
```

`market-push` 使用当前代码即时生成美股大盘卡片，可用 `--json` 输出飞书卡片结构。`--date` 指定北京时间报告日，按当前配置的简报时刻选择截至那时已经收盘的交易日，并从当前可用资料重新计算。`--report` 可指定 daily、monday、weekly。预览复用行情缓存，缺行情时尝试刷新，也可能调用已配置的 DeepSeek。预览在终端输出，独立于任务队列与飞书投递。修改 `market_brief.py` 中的 `_card()` 后重跑命令即可预览，后续定时任务调用同一个生成函数。

`market-push --archived` 只读已有归档，支持按 `--date`（北京时间报告日）、`--session`（美股收盘日）或 `--report` 筛选。JSON 中的 `delivery.card` 保留当时生成的卡片，接收结果以 `delivery_status` 为准。无记录或缺卡片时显示诊断并返回退出码 1。

HTTP 401 表示该 API 地址拒绝鉴权。核对服务器项目 `.env` 的 `DEEPSEEK_API_KEY` 和 `DEEPSEEK_BASE_URL`，也可用检查命令查看是否被进程环境变量覆盖。官方地址使用 `https://api.deepseek.com`。检查命令对官方地址读取余额可用状态，对自定义网关读取模型列表，只显示状态和主机。简报的 HTTP 错误写入后台日志及本地档案，飞书卡继续显示程序研判。 [DeepSeek 错误码](https://api-docs.deepseek.com/quick_start/error_codes/) · [余额接口](https://api-docs.deepseek.com/api/get-user-balance/)

报告开关与时间位于 `config/post-close-schedule.json`（`market_brief_enabled`、`market_brief_time`、`market_brief_until`）。仓库配置默认发送美股大盘飞书，使用自定义 `POST_CLOSE_SCHEDULE_FILE` 的服务器在实际配置中设置 `market_brief_feishu_enabled: true`。周一开盘计划使用最近一次美股收盘，按北京时间独立于美股策略扫描。当天已归档且没有投递尝试的报告，可以在 12:00 前开启开关后沿用原报告发送。服务器密钥保存在 `.env`。

## 用户验收

- MB01 周一沿用上个收盘、正常周六纳入周五、短周只汇总实际交易日、周日休息。
- MB02 两个基准按同一目标日判断，缺核心行情降级，RSP/VIX 缺项不生成虚假读数。
- MB03 收盘突破、次日回踩、失效分别展示；周报包含历史状态变化和可复核价位。
- MB04 已发布新闻和未来事件带来源与时间；数据源不可用时有提示。
- MB05 模型只用已有证据，超时或格式异常仍显示程序结论；保存报告只读查询。
- MB06 同一天重启沿用原报告。打开开关可在当日窗口恢复仅归档的简报，已有投递尝试的报告不自动重发。任务日志区分已接收、失败、仅归档及窗口结束。
- MB07 用已归档报告预览新版卡片。核对彩色标题、日期、基准分块、关键位和风险提示。DeepSeek 401 的鉴权失败提示见日志及本地报告。
- MB08 用 `market-push` 在无任务记录时生成卡片。修改 `_card()` 后重跑，核对终端与 JSON 反映最新模板，并核对预览未入队或发飞书。
- MB09 用 `market-push --archived` 分别按 `--date` 与 `--session` 核对原卡片、投递状态和缺失时的提示。更新模板后仍能读取旧卡片。
- MB10 对照完整 SPY 日线核对动能偏弱、动能修复及动能偏强三档。偏弱及缺资料时保留买点记录并记录暂停原因，修复档在个股卡片首段注明仅供观察。SPY 不在关注池也能准备参考日线。
- MB11 核对目标日 VIX 及日波动参考、CNN 分数和时间。周末、节假日、半日市核对 SPY 两个区间的目标日、样本或期权到期日。缺期权权限、报价失效或回看旧日时，卡片其余部分仍可生成。
- MB12 在飞书移动端确认波动、情绪及区间在 SPY 区块内，各字段独立一行。QQQ 和结构观察按分隔线区分。终端文本不显示断行标签或加粗符号，JSON 保留富文本样式。
- MB13 美股大盘偏弱或动能待确认时，买点提示显示红色「禁止买入」。核对偏弱趋势、波动偏高和恐惧档位的标红效果。该提示沿用现有买点推送门槛。
