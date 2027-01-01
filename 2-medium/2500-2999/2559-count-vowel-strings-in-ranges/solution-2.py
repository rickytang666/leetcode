from typing import List

class Solution:
    def vowelStrings(self, words: List[str], queries: List[List[int]]) -> List[int]:
        prefix = [0]
        vowels = set("aeiou")
        for word in words:
            is_vowel = word[0] in vowels and word[-1] in vowels
            prefix.append(prefix[-1] + is_vowel)
        return [prefix[r + 1] - prefix[l] for l, r in queries]