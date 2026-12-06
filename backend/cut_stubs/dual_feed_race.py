"""同釜号双路抢投料登记（inkgrind-07 / R07）。

两层互斥口径，不得混用：

* 通道级（既有）：A/B 物理通道各自有 ``channel_x_open`` 开关，
  已被占用的通道不得重复登记 —— ``assert_single_channel_feed``。
* 釜号级（f07 新增）：同一釜号同一投料回合只允许一行正式投料。
  ``kettle_feed_claims`` 以 ``kettle_no`` 为主键充当釜级认领锁：
  胜者在同一数据库事务内写入 ``feed_registrations`` 正式行并认领；
  败者在锁内重读见到 ``active`` 认领即判定争用失败，
  其登记只能进 ``feed_shadow_placeholders`` 影子占位簿，
  永远不得并入 ``feed_registrations`` 正式投影。

甲写法（事务仲裁，败者提交失败、正式行零改）是写路径的主口径；
乙写法（影子占位 + 胜者原子升正）只用于败者留痕与看板/队列隔离。
"""

from __future__ import annotations

from typing import Any


class DualFeedRaceError(RuntimeError):
    pass


class DualFeedContestError(DualFeedRaceError):
    """同釜号双路抢登记：釜级认领已被胜者持有，败者不得落正式投料。"""


def assert_single_channel_feed(kettle: dict[str, Any], channel: str) -> None:
    key = "channel_a_open" if channel.upper() == "A" else "channel_b_open"
    if not kettle.get(key):
        raise DualFeedRaceError(f"釜 {kettle.get('kettle_no')} 的 {channel} 路已被占用，禁止重复登记")


def assert_kettle_feed_claim_open(claim: dict[str, Any] | None) -> None:
    """釜号级互斥闸门：存在 active 认领时，第二路即为争用败者。"""
    if claim is not None and claim.get("status") == "active":
        raise DualFeedContestError(
            f"釜 {claim.get('kettle_no')} 同号双路抢登记已有胜者正式落账"
            f"（winner_feed_id={claim.get('winner_feed_id')}，"
            f"contest={claim.get('contest_token')}），败者不得再写正式投料行"
        )


def release_channel(kettle: dict[str, Any], channel: str) -> dict[str, Any]:
    updated = dict(kettle)
    if channel.upper() == "A":
        updated["channel_a_open"] = 1
    else:
        updated["channel_b_open"] = 1
    return updated
