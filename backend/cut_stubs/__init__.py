"""题面空桩：研磨配色台裁切口。"""

from .batch_archive_hue_lock import assert_hue_editable_when_open
from .dual_feed_race import (
    DualFeedContestError,
    DualFeedRaceError,
    assert_kettle_feed_claim_open,
    assert_single_channel_feed,
)
from .dual_grind_kettle_claim import assert_kettle_not_double_claimed
from .feed_solvent_same_pen import assert_wet_and_solvent_same_pen
from .fineness_block_release import assert_fineness_before_release
from .prelock_hue_edit import assert_hue_locked_when_formula_pending
from .release_dual_stamp import assert_dual_stamp_on_release
from .slurry_barrel_source import assert_barrel_base_ink_matches
from .solvent_valve_grind_timer import assert_valve_before_grind_timer
from .swatch_before_lock import assert_swatch_before_formula_lock
from .trial_batch_retail_tag import assert_trial_not_marked_retail
from .viscometer_ban_eye import assert_no_eye_substitute_when_offline
from .wash_before_next_hue import assert_wash_before_hue_switch
from .wrong_tint_reversal import assert_correction_mode_chosen
from .kettle_align_feed import assert_kettle_aligned_for_feed

CUT_CATALOG: list[dict[str, str]] = [
    {"module": "fineness_block_release", "cut": "细度未达标禁放研磨出料"},
    {"module": "swatch_before_lock", "cut": "色样未比对禁写配方锁定"},
    {"module": "kettle_align_feed", "cut": "分散釜未对中禁记投料湿重"},
    {"module": "batch_archive_hue_lock", "cut": "批结档后禁手改色相点"},
    {"module": "viscometer_ban_eye", "cut": "粘度计未通禁用目测顶替"},
    {"module": "solvent_valve_grind_timer", "cut": "溶剂阀反馈断禁开研磨计时"},
    {"module": "dual_feed_race", "cut": "同釜号双路抢投料登记"},
    {"module": "trial_batch_retail_tag", "cut": "试磨批次被调度标成可售色号"},
    {"module": "release_dual_stamp", "cut": "出料缺细度加粘度双戳"},
    {"module": "wrong_tint_reversal", "cut": "错调色须整批冲销或影子隔离择一"},
    {"module": "prelock_hue_edit", "cut": "锁定未生效前色相栏禁手改"},
    {"module": "slurry_barrel_source", "cut": "色浆桶号绑错基墨致错源"},
    {"module": "dual_grind_kettle_claim", "cut": "双路抢研磨釜占用"},
    {"module": "feed_solvent_same_pen", "cut": "投料湿重与溶剂减重须同笔对齐"},
    {"module": "wash_before_next_hue", "cut": "清洗未完成禁开下一色相"},
]


def catalog() -> list[dict[str, object]]:
    return [
        {
            "index": i,
            "module": row["module"],
            "cut": row["cut"],
            "path": f"backend/cut_stubs/{row['module']}.py",
            "implemented": False,
        }
        for i, row in enumerate(CUT_CATALOG, start=1)
    ]


__all__ = [
    "CUT_CATALOG",
    "catalog",
    "assert_fineness_before_release",
    "assert_swatch_before_formula_lock",
    "assert_kettle_aligned_for_feed",
    "assert_hue_editable_when_open",
    "assert_no_eye_substitute_when_offline",
    "assert_valve_before_grind_timer",
    "assert_single_channel_feed",
    "assert_kettle_feed_claim_open",
    "DualFeedContestError",
    "DualFeedRaceError",
    "assert_trial_not_marked_retail",
    "assert_dual_stamp_on_release",
    "assert_correction_mode_chosen",
    "assert_hue_locked_when_formula_pending",
    "assert_barrel_base_ink_matches",
    "assert_kettle_not_double_claimed",
    "assert_wet_and_solvent_same_pen",
    "assert_wash_before_hue_switch",
]