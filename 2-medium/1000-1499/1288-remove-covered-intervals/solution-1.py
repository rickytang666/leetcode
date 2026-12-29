from typing import List

class Solution:
    def removeCoveredIntervals(self, intervals: List[List[int]]) -> int:
        intervals.sort(key=lambda x: (x[0], -x[1]))
        ans = 0
        prev = -1
        for l, r in intervals:
            if r > prev:
                ans += 1
                prev = r
        return ans