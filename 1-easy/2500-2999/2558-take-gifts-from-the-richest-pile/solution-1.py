from typing import List
from heapq import heapify, heapreplace
from math import isqrt

class Solution:
    def pickGifts(self, gifts: List[int], k: int) -> int:
        heap = [-g for g in gifts]
        heapify(heap)
        for _ in range(k):
            heapreplace(heap, -isqrt(-heap[0]))
        return -sum(heap)