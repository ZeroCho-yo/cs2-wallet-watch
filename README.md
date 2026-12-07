# CS2 挂刀行情

[打开手机行情页](https://zerocho-yo.github.io/cs2-wallet-watch/)

GitHub Actions 每两小时（UTC 偶数小时第 17 分）检查一次 BUFF 和 Steam 的公开报价。网页显示北京时间、最近可用指数和实际可比日数。缺报价时保留历史。定时运行可能排队。

当前指数比较 BUFF 买入价与 Steam 最低挂售价除以 1.15 的估算到账。严格记录要求同一个上海日期、相隔最多八小时、Steam 日成交至少 1,000 件。每天至少匹配两种共同武器箱，按中位数比较。日级参考只补没有严格比较的日期。星数表示今天比多少可比日便宜，每满 20% 一星。武器箱表中的折数按云端采集时的盘口和美元钱包的分币手续费估算。

## 公开价格数据

- `history/buff_case_asks.csv` 保存严格比较的逐箱历史。iflow 行的两个价格都是人民币，其余行都是美元。
- `history/buff_daily_reference.csv` 保存 BUFF 日价与 Steam 最低挂价的美元配对，保留 Steam 来源修订号。
- `history/archive/` 保存迁移时已有的武器箱公开价格、成交量、市场指数和春季来源说明。春季每小时现金报价摘自 cs2.sh 的 [Kaggle 数据集](https://www.kaggle.com/datasets/idomanteu/cs2-historical-item-prices-buff-csfloat-youpin)，依 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 选取武器箱并按日配对。具体变换及其他来源见 [原始说明](history/archive/2026-spring-sources.json)。
- 日常来源包括 [CSGO Trader](https://prices.csgotrader.app/latest/buff163.json)、[Steam 市场](https://steamcommunity.com/market/)、[CSFloat](https://csfloat.com/)、[CSGAIN](https://csgain.com/skins/recoil-case) 和 [Steam 价格存档](https://github.com/blackjakk/skin-market-lab)。

采集脚本仅依赖 Python 标准库。运行 `python -B collect.py` 更新历史及 `site/market.json`。Pages 只发布 `site/`。
