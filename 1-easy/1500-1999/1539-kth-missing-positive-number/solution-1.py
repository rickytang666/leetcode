from typing import List

class Solution:
    def findKthPositive(self, arr: List[int], k: int) -> int:
        l, h = 0, len(arr)
        while l < h:
            m = l + (h - l) // 2
            if arr[m] - m - 1 < k:
                l = m + 1
            else:
                h = m
        return l + k