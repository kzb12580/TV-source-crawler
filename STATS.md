# 视频源统计

- 更新时间: 2026-12-24T19:26:02+00:00
- 耗时: 301.2s
- 测活模式: conservative (REQUIRE_JSON_SEARCH=True)
- 候选源数: 533
- 实测可用: 114
- 疑似可用/慢源: 0
- 输出源数: 114（合并在一个文件 `sources.json`，含成人源）
- 普通输出源: 75（`sources.normal.json`）
- 成人输出源: 39（`sources.adult.json`）
- m3u8整合源: 112（普通 73 + 成人 39）
- 纯净 m3u8 普通源: 73（`sources.m3u8.normal.json`）
- 明确失效/垃圾: 419
- 输出率: 21.4%

## 上游源库状态

- 固定上游库: 24/24 正常
- 本轮动态发现活跃库: 6 个

| 来源 | 类型 | 状态 | 解析条数 | 去重后新增 |
|------|------|------|----------|------------|
| `manual_sources.json` | seed | ✅ ok | 89 | +89 |
| `hafrey1/LunaTV-config/LunaTV-config.json` | curated | ✅ ok | 69 | +22 |
| `qianqikun/LunaTV-config/LunaTV-config.json` | curated | ✅ ok | 78 | +5 |
| `tel9980/LunaTV-config/LunaTV-config.json` | curated | ✅ ok | 85 | +12 |
| `kingiu/LunaTV-config/LunaTV-config.json` | curated | ✅ ok | 78 | +3 |
| `AndreFamiglietti/LunaTV-config/LunaTV-config.json` | curated | ✅ ok | 78 | +0 |
| `ysl970/LunaTV-config/LunaTV-config.json` | curated | ✅ ok | 77 | +0 |
| `snowyang228/lunatv-config/config.json` | curated | ✅ ok | 70 | +0 |
| `smallmain/moontv-aggr-config/full-plus18.json` | curated | ✅ ok | 88 | +4 |
| `fokeyou/moontv-aggregate-actions/config.json` | curated | ✅ ok | 81 | +0 |
| `shijianus/moontv-source/config.json` | curated | ✅ ok | 65 | +3 |
| `shijianus/moontv-source/config-adults.json` | curated | ✅ ok | 41 | +8 |
| `ciweihaha/moontv-asia/config.json` | curated | ✅ ok | 35 | +11 |
| `lyqnihao/m3u8/MoonTV/config.json` | curated | ✅ ok | 145 | +30 |
| `PAICNI/Videos_PLUS/MoonTV视频源Plus版.json` | curated | ✅ ok | 94 | +0 |
| `yutian81/data-source/OrionTV/config.json` | curated | ✅ ok | 77 | +4 |
| `gxnas/TvBox/moontv.json` | curated | ✅ ok | 66 | +6 |
| `1837620622/ck_tv/config.json` | curated | ✅ ok | 50 | +8 |
| `vodtv/api/LunaTV-config.json` | curated | ✅ ok | 77 | +0 |
| `kouzhaobo/TVyuan/sources.json` | curated | ✅ ok | 40 | +0 |
| `YYDS678/uzVideo/video_sources_default.json` | curated | ✅ ok | 75 | +33 |
| `YYDS678/uzVideo/video_sources_sese.json` | curated | ✅ ok | 15 | +0 |
| `iphoneten/CNTV/config_av.json` | curated | ✅ ok | 55 | +0 |
| `kimballic/IPTV2/小黃AV.txt` | curated | ✅ ok | 42 | +1 |
| `sooyaaabo/VOD-CMS-Widgets/XPTV/CMS/AV.json` | curated | ✅ ok | 16 | +3 |
| `xandy0209/tv-config/LunaTV-config.json` | discovered | ✅ ok | 69 | +0 |
| `520pt/qist-lunatv-config/LunaTV-config.json` | discovered | ✅ ok | 11 | +3 |
| `liufengtao393/LunaTV-config/LunaTV-config.json` | discovered | ✅ ok | 69 | +0 |
| `lixu33011/LunaTV-config/LunaTV-config.json` | discovered | ✅ ok | 72 | +0 |
| `xzh767/moon-tv/config.json` | discovered | ✅ ok | 24 | +0 |
| `looomix/TVbox-Configs/sources.json` | discovered | ✅ ok | 0 | +0 |
