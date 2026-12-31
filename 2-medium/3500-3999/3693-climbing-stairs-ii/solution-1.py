from typing import List
from math import inf

class Solution:
    def climbStairs(self, n: int, costs: List[int]) -> int:
        a, b, c = inf, inf, 0 # cheapest cost of standing 3, 2, 1 steps back
        for cost in costs:
            a, b, c = b, c, cost + min(a + 9, b + 4, c + 1)
        return c