# 油墨研磨配色台 · 裁切口与空桩对照

| 裁切口 | 空桩模块 `backend/cut_stubs/` |
| --- | --- |
| 细度未达标禁放研磨出料 | `fineness_block_release.py` |
| 色样未比对禁写配方锁定 | `swatch_before_lock.py` |
| 分散釜未对中禁记投料湿重 | `kettle_align_feed.py` |
| 批结档后禁手改色相点 | `batch_archive_hue_lock.py` |
| 粘度计未通禁用目测顶替 | `viscometer_ban_eye.py` |
| 溶剂阀反馈断禁开研磨计时 | `solvent_valve_grind_timer.py` |
| 同釜号双路抢投料登记 | `dual_feed_race.py` |
| 试磨批次被调度标成可售色号 | `trial_batch_retail_tag.py` |
| 出料缺细度加粘度双戳 | `release_dual_stamp.py` |
| 错调色须整批冲销或影子隔离择一 | `wrong_tint_reversal.py` |
| 锁定未生效前色相栏禁手改 | `prelock_hue_edit.py` |
| 色浆桶号绑错基墨致错源 | `slurry_barrel_source.py` |
| 双路抢研磨釜占用 | `dual_grind_kettle_claim.py` |
| 投料湿重与溶剂减重须同笔对齐 | `feed_solvent_same_pen.py` |
| 清洗未完成禁开下一色相 | `wash_before_next_hue.py` |

主 API 前缀：`/api/board`、`/api/lots`、`/api/lots/{id}/advance`、`/api/kettles/{no}/feed`、`/api/lab/swatch`。