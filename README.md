# TV-Source-Crawler 🎬

[![更新视频源](https://github.com/kzb12580/TV-source-crawler/actions/workflows/update-sources.yml/badge.svg)](https://github.com/kzb12580/TV-source-crawler/actions/workflows/update-sources.yml)
[![最新统计](https://img.shields.io/badge/统计-STATS.md-blue)](https://github.com/kzb12580/TV-source-crawler/blob/main/STATS.md)

自动聚合、发现上游、去重、JSON+搜索测活并维护适用于 **VPSMoonTV / MoonTV / LunaTV** 的视频源订阅列表。

## ✨ 核心特性

- 🕷️ **多生态上游聚合**: 以 `manual_sources.json` 为本地种子，聚合 **24 个已验证的开源源配置**（涵盖 LunaTV-config、MoonTV 聚合、OrionTV、TVBox、uzVideo、XPTV 等生态），支持 `main`/`master` 分支自动回退。
- 🧭 **自动发现新上游源库**: 每轮自动调用 GitHub `search/repositories`（在 Actions 的 `GITHUB_TOKEN` 下可稳定运行）检索最近 180 天内更新的同类仓库并拉取配置文件，防止个别上游停更或删库导致断供。
- 🧹 **智能去重与解包**: 自动解包常见第三方 CORS 中转代理（`?url=https://...`），折叠双斜杠，按规范键合并 `www.` 与 `/at/json|/at/xml|/at/xmlsea` 变体（优先 HTTPS 与默认 JSON 接口），并拦截 `localhost` 与私有内网地址。
- 🧪 **严格 JSON + 真实搜索测活**: 默认开启 `REQUIRE_JSON_SEARCH=true`——必须返回有效 JSON 且真实 `ac=videolist&wd=...` 搜索可用（自动淘汰仅 XML 接口、HTML 伪装/停放页、以及“暂不支持搜索 / 禁止搜索 / err not serarch”站点），同时记录延迟并按「可用 → m3u8 通过 → HTTPS → 延迟」排序。
- 🎞️ **零冗余 m3u8 校验**: 直接复用步骤 4 的搜索响应扫描全部播放器线路验证 `.m3u8` 播放地址（兼容大小写），未命中时再少量回退。
- 📊 **上游健康监控**: 每次运行在 [STATS.md](./STATS.md) 生成「上游源库状态」表，一眼看出哪个上游正常、哪个 404 失效以及各自贡献的新增源数。
- 🛡️ **限流保护**: `search/code` 与 `search/repositories` 触发 `429`/`403` 限流时自动熔断，不空刷请求。

---

## 🔄 自动更新与失效容错机制

### 1. 订阅链接永久固定吗？
**是的。** 每周一北京时间 **10:00**（UTC `02:00`），GitHub Actions 会运行 `crawler.py` 并把最新测试结果**原地覆盖提交到 `main` 分支的同名文件**，下面所有链接地址永远不变。你也可以随时在 Actions 页面手动点 **Run workflow** 立即触发更新。

### 2. 上游或单个视频源后续失效了怎么办？
本项目采用 **3 层容错**：
1. **视频源级淘汰与补充（每周自动）**：失效、超时、禁用搜索、返回 HTML/XML 的视频源会被自动移出 `sources*.json` 并记入 `failed_sources.json`，同时从其他活跃上游补进新源。
2. **上游仓库级容错（自动发现 + 健康报告）**：哪怕固定列表中个别仓库像以前的 `Source-Collector` 一样 404 或停更，其余 20+ 个独立生态源库与 `search/repositories` 动态发现机制仍会持续补货；打开 [STATS.md](./STATS.md) 即可看到哪些上游库需要人工替换。
3. **播放器端容错（VPSMoonTV）**：配合 VPSMoonTV 的定时拉取与源健康自动熔断（连续失败自动冷却 5→15→30 分钟，不误删源），日常观看会自动跳过故障源。
   - *说明*：VPSMoonTV 合并订阅时不会自动删除已从新订阅消失的旧键，而是将其标记为 `from: custom` 留存；如需彻底清理失效旧源，可在后台源管理里手动清理。
   - *提醒*：在 VPSMoonTV 后台修改「配置订阅」后，点「拉取」仅填入文本框，需再点一次底部「保存」才会写入 Redis 生效。

---

## 📦 订阅文件与固定链接

> [!IMPORTANT]
> `sources.json` 为**全量合并文件（含成人源）**；如果不想混入成人源，请订阅 **`sources.m3u8.normal.compact.json`** 或 **`sources.normal.json`**。

| 订阅类型 | 固定直链（GitHub Raw） | 说明 |
|------|------|------|
| **全量（含成人）** | `https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.json` | 全部实测可 JSON 搜索的源（含元数据） |
| 全量精简 | `https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.compact.json` | 仅保留 `name/api/detail/is_adult` |
| 全量 m3u8 | `https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.m3u8.json` | 全部通过 m3u8 校验的源（普通 + 成人） |
| **纯净普通源（m3u8）** | `https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.m3u8.normal.compact.json` | 不含成人源、已过 JSON+搜索+m3u8 校验 |
| 全部普通源 | `https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.normal.json` | 全部实测可用普通源 |
| 成人源（独立） | `https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.adult.json` | 仅成人源（另提供 `sources.m3u8.adult.compact.json`） |
| Base58 文本 | `*.base58.txt`（同名后缀） | 兼容需要 Base58 编码的客户端 |

最新数量、耗时与各上游源库状态见 [STATS.md](./STATS.md)。

---

## 🔗 当前维护的固定上游源库（24 项）

| 生态分类 | 仓库与配置文件 |
|----------|----------------|
| LunaTV 每日测活 | `hafrey1/LunaTV-config` (`LunaTV-config.json`)、`qianqikun/LunaTV-config` (`LunaTV-config.json`)、`tel9980/LunaTV-config` (`LunaTV-config.json`)、`kingiu/LunaTV-config` (`LunaTV-config.json`)、`AndreFamiglietti/LunaTV-config` (`LunaTV-config.json`)、`ysl970/LunaTV-config` (`LunaTV-config.json`)、`snowyang228/lunatv-config` (`config.json`) |
| MoonTV 聚合生态 | `smallmain/moontv-aggr-config` (`full-plus18.json`)、`fokeyou/moontv-aggregate-actions` (`config.json`)、`shijianus/moontv-source` (`config.json`、`config-adults.json`)、`ciweihaha/moontv-asia` (`config.json`)、`lyqnihao/m3u8` (`MoonTV/config.json`)、`PAICNI/Videos_PLUS` (`MoonTV视频源Plus版.json`) |
| OrionTV / TVBox / 综合专项 | `yutian81/data-source` (`OrionTV/config.json`)、`gxnas/TvBox` (`moontv.json`)、`1837620622/ck_tv` (`config.json`)、`vodtv/api` (`LunaTV-config.json`)、`kouzhaobo/TVyuan` (`sources.json`)、`YYDS678/uzVideo` (`video_sources_default.json`、`video_sources_sese.json`)、`iphoneten/CNTV` (`config_av.json`)、`kimballic/IPTV2` (`小黃AV.txt`)、`sooyaaabo/VOD-CMS-Widgets` (`XPTV/CMS/AV.json`) |

此外，每轮还会自动通过 `GITHUB_REPO_DISCOVERY_QUERIES` 动态发现最近 180 天活跃更新的新仓库。

---

## 🛠️ 本地运行与环境变量

```bash
pip install -r requirements.txt

# 与 GitHub Actions 一致的严格测活模式
STRICTNESS=conservative REQUIRE_JSON_SEARCH=true python crawler.py
```

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `STRICTNESS` | `balanced`（Actions 为 `conservative`） | `conservative` 仅保留实测可用；`balanced` 额外保留疑似慢源；`loose` 尽量保留 |
| `REQUIRE_JSON_SEARCH` | `true` | 为 `true` 时要求有效 JSON 且 `wd=` 搜索可用；设 `false` 可兼容老 XML 接口 |
| `GITHUB_ENABLE_REPO_DISCOVERY` | `true` | 是否启用 `search/repositories` 自动发现新上游库 |
| `GITHUB_ENABLE_CODE_SEARCH` | `true` | 是否尝试 `search/code`（Actions 默认 `GITHUB_TOKEN` 遇 `429` 会自动熔断） |
| `GITHUB_MAX_DISCOVERED_REPOS` | `15` | 每轮动态发现仓库数上限 |
| `GITHUB_REPO_ACTIVE_DAYS` | `180` | 动态发现只拉取最近 N 天有推送的仓库 |
| `GITHUB_TOKEN` / `GH_TOKEN` | 自动回退 `gh auth token` | 提高 GitHub API 配额 |

> 小提示：如果想让每周一 GitHub Actions 也完整跑通 `search/code`（目前 Actions 默认 `GITHUB_TOKEN` 会触发 `429` 熔断），可以在仓库 Settings → Secrets 中添加一个只读公开仓库的 PAT，并把 workflow 里的 `GITHUB_TOKEN` 改为优先读取该 Secret。不配也完全够用，因为 24 个固定上游库 + `search/repositories` 动态发现已能稳定产出充足活源。

### Cloudflare Worker（`worker-base58.js`）

直接读取预生成文件，避免 Worker CPU 超限（Error 1102）：
- `/?file=base58`、`/?file=normal`、`/?file=adult`、`/?file=m3u8`、`/?file=m3u8.normal`、`/?file=m3u8.adult`
- 追加 `&raw=1` 返回对应 `.compact.json`
- 也兼容 `/?url=https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources*.json`

## 📜 License

MIT
