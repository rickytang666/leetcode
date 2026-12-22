from typing import List

class Solution:
    def nextGreaterElement(self, nums1: List[int], nums2: List[int]) -> List[int]:
        next, stack = {}, []
        for x in nums2:
            while stack and x > stack[-1]:
                next[stack.pop()] = x
            stack.append(x)
        return [next.get(x, -1) for x in nums1]