"""油墨研磨台领域规则目录（文档化 + 校验入口）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Any


@dataclass(frozen=True)
class RuleDef:
    code: str
    title: str
    description: str
    stub_module: str


RULE_CATALOG: tuple[RuleDef, ...] = (
    RuleDef("R01", "细度未达标禁放研磨出料", "离开研磨列前须 Hegman 达标", "fineness_block_release"),
    RuleDef("R02", "色样未比对禁写配方锁定", "ΔE 通过前不得锁配方", "swatch_before_lock"),
    RuleDef("R03", "分散釜未对中禁记投料湿重", "对中完成前禁止湿重登记", "kettle_align_feed"),
    RuleDef("R04", "批结档后禁手改色相点", "归档批次色相只读", "batch_archive_hue_lock"),
    RuleDef("R05", "粘度计未通禁用目测顶替", "离线时禁止 eye 顶替", "viscometer_ban_eye"),
    RuleDef("R06", "溶剂阀反馈断禁开研磨计时", "阀反馈正常才允许计时", "solvent_valve_grind_timer"),
    RuleDef("R07", "同釜号双路抢投料登记", "占用的通道不得重复登记", "dual_feed_race"),
    RuleDef("R08", "试磨批次被调度标成可售色号", "试磨禁止零售标记", "trial_batch_retail_tag"),
    RuleDef("R09", "出料缺细度加粘度双戳", "出料须双戳落账", "release_dual_stamp"),
    RuleDef("R10", "错调色须整批冲销或影子隔离择一", "冲销/影子二选一", "wrong_tint_reversal"),
    RuleDef("R11", "锁定未生效前色相栏禁手改", "锁生效前色相只读", "prelock_hue_edit"),
    RuleDef("R12", "色浆桶号绑错基墨致错源", "桶基墨须与配方源一致", "slurry_barrel_source"),
    RuleDef("R13", "双路抢研磨釜占用", "单釜单批次占用", "dual_grind_kettle_claim"),
    RuleDef("R14", "投料湿重与溶剂减重须同笔对齐", "同笔登记湿重与溶剂", "feed_solvent_same_pen"),
    RuleDef("R15", "清洗未完成禁开下一色相", "清洗完成才可换色相", "wash_before_next_hue"),
)


def catalog_as_dicts() -> list[dict[str, str]]:
    return [
        {
            "code": r.code,
            "title": r.title,
            "description": r.description,
            "stub_module": r.stub_module,
        }
        for r in RULE_CATALOG
    ]


def find_rule(code: str) -> RuleDef | None:
    for r in RULE_CATALOG:
        if r.code == code:
            return r
    return None


def apply_named_check(name: str, checker: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """统一包装空桩抛出，便于 API 层捕获。"""
    return checker(*args, **kwargs)