"""可重复演示的景区元数据。

只收录容易核对的杭州景点，用于给规划器提供建议停留时长和参考开放时间。
坐标是景点代表点，不是景区边界；开放时间只作为行程安排的参考。
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ScenicSpot:
    name: str
    area: str
    latitude: float
    longitude: float
    suggested_stay_minutes: int
    opening_hours: str
    aliases: tuple[str, ...] = ()
    note: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


SCENIC_SPOTS: tuple[ScenicSpot, ...] = (
    ScenicSpot(
        name="断桥残雪",
        area="西湖景区",
        latitude=30.26153,
        longitude=120.14737,
        suggested_stay_minutes=30,
        opening_hours="全天开放",
        aliases=("断桥",),
    ),
    ScenicSpot(
        name="白堤",
        area="西湖景区",
        latitude=30.2570,
        longitude=120.1462,
        suggested_stay_minutes=30,
        opening_hours="全天开放",
    ),
    ScenicSpot(
        name="平湖秋月",
        area="西湖景区",
        latitude=30.2562,
        longitude=120.1438,
        suggested_stay_minutes=30,
        opening_hours="全天开放",
    ),
    ScenicSpot(
        name="苏堤春晓",
        area="西湖景区",
        latitude=30.24384,
        longitude=120.13421,
        suggested_stay_minutes=90,
        opening_hours="全天开放",
        aliases=("苏堤",),
    ),
    ScenicSpot(
        name="花港观鱼",
        area="西湖景区",
        latitude=30.23439,
        longitude=120.13739,
        suggested_stay_minutes=60,
        opening_hours="08:00-17:00",
        aliases=("花港",),
    ),
    ScenicSpot(
        name="雷峰塔",
        area="西湖景区",
        latitude=30.23389,
        longitude=120.14501,
        suggested_stay_minutes=60,
        opening_hours="08:00-20:00",
        aliases=("雷峰夕照", "雷峰"),
        note="登塔需购票",
    ),
    ScenicSpot(
        name="柳浪闻莺",
        area="西湖景区",
        latitude=30.2385,
        longitude=120.1558,
        suggested_stay_minutes=45,
        opening_hours="全天开放",
    ),
    ScenicSpot(
        name="三潭印月",
        area="西湖景区",
        latitude=30.2403,
        longitude=120.1436,
        suggested_stay_minutes=90,
        opening_hours="08:00-17:00",
        note="需乘游船前往",
    ),
    ScenicSpot(
        name="曲院风荷",
        area="西湖景区",
        latitude=30.2498,
        longitude=120.1295,
        suggested_stay_minutes=45,
        opening_hours="全天开放",
    ),
    ScenicSpot(
        name="岳王庙",
        area="西湖景区",
        latitude=30.2531,
        longitude=120.1352,
        suggested_stay_minutes=60,
        opening_hours="08:00-17:30",
        aliases=("岳庙",),
        note="需购票",
    ),
    ScenicSpot(
        name="灵隐寺",
        area="灵隐景区",
        latitude=30.2424,
        longitude=120.0976,
        suggested_stay_minutes=120,
        opening_hours="07:00-18:00",
        aliases=("灵隐",),
        note="飞来峰景区需购票",
    ),
    ScenicSpot(
        name="飞来峰",
        area="灵隐景区",
        latitude=30.2408,
        longitude=120.0988,
        suggested_stay_minutes=90,
        opening_hours="07:00-18:00",
        note="需购票",
    ),
    ScenicSpot(
        name="浙江省博物馆",
        area="西湖景区",
        latitude=30.2532,
        longitude=120.1422,
        suggested_stay_minutes=120,
        opening_hours="09:00-17:00",
        aliases=("浙江博物馆", "浙博"),
        note="周一闭馆，需预约",
    ),
    ScenicSpot(
        name="西溪湿地",
        area="西溪湿地",
        latitude=30.2680,
        longitude=120.0700,
        suggested_stay_minutes=180,
        opening_hours="08:00-17:30",
        aliases=("西溪", "西溪国家湿地公园"),
        note="部分区域需购票",
    ),
    ScenicSpot(
        name="宋城",
        area="之江",
        latitude=30.1730,
        longitude=120.1010,
        suggested_stay_minutes=180,
        opening_hours="09:00-21:00",
        note="演出场次以景区公告为准",
    ),
    ScenicSpot(
        name="六和塔",
        area="之江",
        latitude=30.1990,
        longitude=120.1290,
        suggested_stay_minutes=60,
        opening_hours="08:00-17:30",
        note="登塔需购票",
    ),
    ScenicSpot(
        name="河坊街",
        area="吴山",
        latitude=30.2420,
        longitude=120.1690,
        suggested_stay_minutes=90,
        opening_hours="全天开放",
        aliases=("清河坊",),
    ),
    ScenicSpot(
        name="城隍阁",
        area="吴山",
        latitude=30.2400,
        longitude=120.1640,
        suggested_stay_minutes=60,
        opening_hours="08:00-20:00",
        note="需购票",
    ),
    ScenicSpot(
        name="拱宸桥",
        area="运河",
        latitude=30.3190,
        longitude=120.1420,
        suggested_stay_minutes=45,
        opening_hours="全天开放",
        aliases=("京杭大运河", "运河"),
    ),
    ScenicSpot(
        name="湘湖",
        area="湘湖",
        latitude=30.1500,
        longitude=120.2300,
        suggested_stay_minutes=120,
        opening_hours="全天开放",
    ),
)


def _normalize(value: str) -> str:
    text = value.split(",")[0].strip().casefold()
    text = re.sub(r"[\s（）()·\-—_]", "", text)
    for suffix in ("国家湿地公园", "湿地公园", "风景区", "景区"):
        if text.endswith(suffix) and len(text) > len(suffix):
            text = text[: -len(suffix)]
    return text


def _spot_keys(spot: ScenicSpot) -> set[str]:
    values = {spot.name, *spot.aliases}
    return {_normalize(value) for value in values if value.strip()}


_KEYS_BY_SPOT: dict[str, set[str]] = {
    spot.name: _spot_keys(spot) for spot in SCENIC_SPOTS
}


def lookup_scenic_spot(value: str) -> ScenicSpot | None:
    """按名称或别名精确查找；用于地点搜索和 POI 元数据补全。"""
    key = _normalize(value)
    if not key:
        return None
    for spot in SCENIC_SPOTS:
        if key in _KEYS_BY_SPOT[spot.name]:
            return spot
    return None


def search_scenic_spots(query: str, limit: int = 3) -> list[ScenicSpot]:
    """返回与查询最接近的景区，精确匹配优先，其次是前缀和包含匹配。"""
    key = _normalize(query)
    if len(key) < 2:
        return []
    scored: list[tuple[int, int, ScenicSpot]] = []
    for spot in SCENIC_SPOTS:
        best = None
        for candidate in _KEYS_BY_SPOT[spot.name]:
            if not candidate:
                continue
            if candidate == key:
                score = 0
            elif candidate.startswith(key) or key.startswith(candidate):
                score = 1
            elif key in candidate or candidate in key:
                score = 2
            else:
                continue
            if best is None or score < best[0]:
                best = (score, len(candidate))
        if best is not None:
            scored.append((best[0], best[1], spot))
    scored.sort(key=lambda item: (item[0], item[1], item[2].name))
    result: list[ScenicSpot] = []
    for _, _, spot in scored:
        if spot in result:
            continue
        result.append(spot)
        if len(result) >= limit:
            break
    return result


def scenic_spot_catalog() -> list[dict[str, object]]:
    return [spot.to_dict() for spot in SCENIC_SPOTS]
