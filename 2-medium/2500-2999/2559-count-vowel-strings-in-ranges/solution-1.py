from typing import List

class Solution:
    def vowelStrings(self, words: List[str], queries: List[List[int]]) -> List[int]:
        prefix = []
        sum = 0
        vowels = set("aeiou")
        for word in words:
            if word[0] in vowels and word[-1] in vowels:
                sum += 1
            prefix.append(sum)
        ans = []
        for start, end in queries:
            ans.append(prefix[end] - (prefix[start - 1] if start > 0 else 0))
        return ans