# itinerary (pilot)

**Problem:** Reconstruct Itinerary: use every ticket once from JFK, lexically smallest itinerary.
**Signature:** `def findItinerary(tickets: list[list[str]]) -> list[str]:`

**Expected approach and traps:**
- Hierholzer's algorithm with neighbours kept in sorted order (heap): DFS, append airport after its edges are used, reverse. O(E log E).
- Traps: plain greedy DFS gets stuck in dead ends; duplicate tickets; must use all tickets.

**Results:** No answer code is recoverable for this problem. See [index.md](index.md).

**To verify for yourself:** paste it into the original LeetCode problem. The pilot's hidden checker was removed in `2e798f2`.
