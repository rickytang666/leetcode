from typing import List

class Solution:
    def countMatches(self, items: List[List[str]], ruleKey: str, ruleValue: str) -> int:
        i = {"type": 0, "color": 1, "name": 2}[ruleKey]
        return sum(item[i] == ruleValue for item in items)