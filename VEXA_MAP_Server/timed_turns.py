"""FIX134: explicit, resolved via-node weekly rules for an isolated routing experiment.
Not an OSM importer or public API. Time model: ceil each edge to integer milliseconds.
"""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import ceil, isfinite
from zoneinfo import ZoneInfo

MAX_ELAPSED_MS = 14 * 24 * 60 * 60 * 1000


@dataclass(frozen=True)
class Rule:
    kind: str
    previous: int
    via: int
    target: int
    zone: str
    intervals: tuple


class TimedTurns:
    def __init__(self, departure, rules):
        if not isinstance(departure, datetime) or departure.tzinfo is None or departure.utcoffset() is None:
            raise ValueError('explicit departure UTC offset required')
        self._departure = departure.astimezone(timezone.utc)
        self._departure + timedelta(milliseconds=MAX_ELAPSED_MS)  # validate horizon
        self._by_pair = {}
        self._vias = set()
        total = 0
        for i, rule in enumerate(rules, 1):
            if i > 1024 or not isinstance(rule, Rule) or rule.kind not in ('no', 'only'):
                raise ValueError('invalid timed rule or rule budget')
            if any(type(n) is not int or not 0 < n < 2**63 for n in (rule.previous,rule.via,rule.target)) or rule.previous == rule.via or rule.via == rule.target:
                raise ValueError('invalid timed turn nodes')
            if not isinstance(rule.zone,str) or not rule.zone or len(rule.zone)>128:
                raise ValueError('explicit road zone required')
            zone = ZoneInfo(rule.zone)
            if not isinstance(rule.intervals,(tuple,list)) or not 1<=len(rule.intervals)<=5040:
                raise ValueError('invalid weekly intervals')
            ranges=[]; last=-1
            for a,b in rule.intervals:
                if type(a) is not int or type(b) is not int or not 0<=a<b<=10080 or a<=last:
                    raise ValueError('invalid weekly intervals')
                ranges.append((a,b));last=b
            total+=len(ranges)
            if total>8192:raise ValueError('timed interval budget')
            self._vias.add(rule.via)
            self._by_pair.setdefault((rule.previous,rule.via),[]).append((rule.kind,rule.target,zone,tuple(ranges)))
        if not self._vias:raise ValueError('empty timed rules')

    def unsafe_start(self,node):
        return node in self._vias

    def allows(self, previous, via, target, elapsed_ms):
        if not 0<=elapsed_ms<=MAX_ELAPSED_MS:raise ValueError('timed route horizon')
        for kind,to,zone,ranges in self._by_pair.get((previous,via),()):
            if not ((kind=='no' and target==to) or (kind=='only' and target!=to)):
                continue
            local=(self._departure+timedelta(milliseconds=elapsed_ms)).astimezone(zone)
            minute=local.weekday()*1440+local.hour*60+local.minute
            i=bisect_right(ranges,(minute,10081))-1
            if i>=0 and minute<ranges[i][1]:
                return False
        return True


def arrival_ms(elapsed_ms, seconds):
    if not isfinite(seconds) or seconds<=0:raise ValueError('invalid edge duration')
    if seconds>MAX_ELAPSED_MS/1000:return None
    result=elapsed_ms+ceil(seconds*1000)
    return result if result<=MAX_ELAPSED_MS else None
