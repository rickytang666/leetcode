class Solution:
    def minimumRecolors(self, blocks: str, k: int) -> int:
        n = len(blocks)
        ans = w = blocks[:k].count('W')
        for right in range(k, n):
            w += (blocks[right] == 'W') - (blocks[right - k] == 'W')
            ans = min(ans, w)
        return ans