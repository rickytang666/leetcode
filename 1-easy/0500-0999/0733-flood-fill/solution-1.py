from typing import List
from collections import deque

class Solution:
    def floodFill(self, image: List[List[int]], sr: int, sc: int, color: int) -> List[List[int]]:
        old = image[sr][sc]

        if old == color:
            return image
        
        directions = [(0, 1), (1, 0), (0, -1), (-1, 0)]
        m, n = len(image), len(image[0])
        image[sr][sc] = color
        q = deque([(sr, sc)])

        while q:
            x, y = q.popleft()
            for dx, dy in directions:
                nx, ny = x + dx, y + dy
                if nx in range(m) and ny in range(n) and image[nx][ny] == old:
                    image[nx][ny] = color
                    q.append((nx, ny))

        return image