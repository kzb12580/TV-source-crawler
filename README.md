# TV-Source-Crawler 🎬

[![更新视频源](https://github.com/kzb12580/TV-source-crawler/actions/workflows/update-sources.yml/badge.svg)](https://github.com/kzb12580/TV-source-crawler/actions/workflows/update-sources.yml)
[![最新统计](https://img.shields.io/badge/统计-STATS.md-blue)](https://github.com/kzb12580/TV-source-crawler/blob/main/STATS.md)

自动爬取、去重、测活并维护适用于 **VPSMoonTV / MoonTV / LunaTV** 的视频源列表。

## ✨ 核心特性

- 🕷️ **多源聚合**: 以 `manual_sources.json` 为种子，自动合并多个活跃维护的 GitHub 开源配置（支持 `main`/`master` 分支自动回退）
- 🧹 **智能去重与解包**: 自动解包常见第三方 CORS 中转代理（`?url=https://...`），按真实接口地址去重并优先保留 HTTPS
- 🧪 **准确测活**: 默认开启 `REQUIRE_JSON_SEARCH=true`——必须返回有效 JSON 且真实 `wd=` 搜索可用（自动淘汰仅支持 XML 的接口及“暂不支持搜索 / 禁止搜索 / err not serarch”站点），同时处理 BOM、HTML 伪装页与停放域名并记录响应延迟
- 🎞️ **快速 m3u8 校验**: 直接复用步骤4搜索响应验证 `.m3u8` 播放地址（扫描全部播放器线路、兼容大小写），未命中时再少量回退
- 🛡️ **限流保护**: GitHub `search/code` 触发 `429`/`403` 限流时自动熔断，不空刷请求
- ⏰ **定时维护**: 每周一北京时间上午 10:00（UTC `02:00`）自动更新，也可在 Actions 手动触发

## 📦 订阅文件说明

> [!IMPORTANT]
> `sources.json` 为**全量合并文件（含成人源）**；如果用于 `VPSMoonTV` / `MoonTV` 日常追剧且不想混入成人源，请订阅 **`sources.m3u8.normal.compact.json`** 或 **`sources.normal.json`**。

| 文件 | 内容 | 推荐场景 |
|------|------|----------|
| `sources.m3u8.normal.compact.json` | 实测可用 + 通过 m3u8 校验的**纯净普通源**（精简版） | **VPSMoonTV / MoonTV 首选订阅** |
| `sources.m3u8.normal.json` | 同上（带延迟/状态元数据） | 查看测活详情 |
| `sources.normal.json` / `.compact.json` | 全部实测可用普通源（含非 m3u8 / XML 源） | 追求源覆盖面 |
| `sources.m3u8.json` / `.compact.json` | 全部通过 m3u8 校验源（普通 + 成人） | 需要混合源 |
| `sources.adult.json` / `sources.m3u8.adult.json` | 成人源独立列表 | 单独备份或订阅 |
| `sources.json` / `.compact.json` | 全量合并列表（普通 + 成人） | 全量归档 |
| `*.base58.txt` | 对应的 Base58 预编码文本 | 兼容 Base58 订阅客户端 |

### 直链示例

```text
# 推荐 VPSMoonTV / MoonTV（纯净普通源 + m3u8 校验）
https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.m3u8.normal.compact.json

# 全部普通源
https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.normal.json

# 全量（含成人）
https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.json
```

最新数量与耗时见 [STATS.md](./STATS.md)。

## 🛠️ 本地运行

```bash
pip install -r requirements.txt

# 默认 balanced（保留疑似源）；Actions 使用 conservative（仅保留实测可用）
STRICTNESS=conservative python crawler.py
```

### Cloudflare Worker（`worker-base58.js`）

用于兼容要求 Base58 编码的客户端，直接读取预生成文件避免 Worker CPU 超限（Error 1102）：
- `/?file=base58`、`/?file=normal`、`/?file=adult`、`/?file=m3u8`、`/?file=m3u8.normal`、`/?file=m3u8.adult`
- 追加 `&raw=1` 返回对应 `.compact.json`
- 也兼容 `/?url=https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources*.json`

## 📜 License

MIT
