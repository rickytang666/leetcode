class Solution:
    def sortVowels(self, s: str) -> str:
        v = set("aeiouAEIOU")
        vs = sorted(c for c in s if c in v)
        ans = []
        i = 0
        for c in s:
            if c in v:
                ans.append(vs[i])
                i += 1
            else:
                ans.append(c)
        return "".join(ans)