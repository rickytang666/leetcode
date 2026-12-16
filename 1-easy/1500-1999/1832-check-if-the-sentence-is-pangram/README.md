# 1832. Check if the Sentence Is Pangram

**Difficulty:** Easy

**Tags:** `hash-table`, `string`

---

## Description

A **pangram** is a sentence where every letter of the English alphabet appears at least once.

Given a string `sentence` containing only lowercase English letters, return `true` _if_ `sentence` _is a **pangram**, or_ `false` _otherwise._

**Example 1:**

```
Input: sentence = "thequickbrownfoxjumpsoverthelazydog"
Output: true
Explanation: sentence contains at least one of every letter of the English alphabet.
```

**Example 2:**

```
Input: sentence = "leetcode"
Output: false
```

**Constraints:**

- `1 <= sentence.length <= 1000`
- `sentence` consists of lowercase English letters.

---

## Hints

<details>
<summary>Hint 1</summary>

Iterate over the string and mark each character as found (using a boolean array, bitmask, or any other similar way).
</details>

<details>
<summary>Hint 2</summary>

Check if the number of found characters equals the alphabet length.
</details>
