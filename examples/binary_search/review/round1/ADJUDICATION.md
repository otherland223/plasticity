# Fact review

> Note of 29 December 2026: this is the first round, made with an early version. Its check after the changes looked only at the changed lines, not at each required change. The sentence that the third AI did not know the reviewers is too strong: the words of a finding can give it away. The current round has replaced it.

**No open changes after a review by AI.**

Two AI reviewers looked for errors independently. One knew the brief, the other saw only what a viewer sees. A third AI decided on each finding without knowing which reviewer it came from.

- 6 findings: 0 accepted, 6 accepted with another repair, 0 rejected. 0 more problems found by the adjudicator.
- 2026-12-27, claude-opus-5-6 (claude-cli), with web search.
- No human expert is part of this process. Errors can remain.

## Findings

### A1, B1: S02_Counting L06

> look 1 — 15 left / look 2 — 7 left / look 3 — 3 left / look 4 — 1 left

**Problem (major).** The bars show how many numbers are left before each look, but "look 1: 15 left" reads as the result of look 1. The viewer has just seen look 1 leave 7 cards and look 3 leave one card ("One card is left"). The voice is also saying that every look removes at least half, while the first row seems to show a look that removed nothing.

**Decision: accepted, with another repair.** The rows show the count before each look, but "look 1: 15 left" reads as its result, which contradicts both the voice and scene 1. "Before look N" with "N left" is the clearest fix: it keeps four rows for four looks and matches the voice, while "look 1: 15 to check" or "to search" could suggest that one look checks 15 cards.

**Evidence.** Source: left = [15, 7, 3, 1] is paired with f"look {i + 1}" and f"{n} left". The L02 frame shows 7 bright cards after look 1, L03 shows 3 after look 2, and L04 shows 1 after look 3. Calculation: floor(15/2) = 7.

### A2, B2: S02_Counting L07

> A million sorted numbers need at most twenty.

**Problem (major).** The number is correct, but it arrives with no step between 15 numbers in 4 looks and a million in 20. A newcomer watching once cannot do the repeated doubling in their head, so the main payoff has to be taken on trust. The chart still shows only the 15-number example.

**Decision: accepted, with another repair.** Doubling is learning goal 2, but no list is ever doubled on screen, and the jump from 15 to a million has to be taken on trust. I use B's split and growing table with shorter wording; A's chain alone would still not show why doubling adds one look.

**Evidence.** S02_Counting draws only the bars 15, 7, 3, 1 and the final text. Calculation: floor(log2 n) + 1 gives 15 → 4, 30 → 5, 60 → 6, 1,000 → 10 (512 &lt;= 1,000 &lt; 1,024) and 1,000,000 → 20 (524,288 &lt;= 1,000,000 &lt; 1,048,576). Doubling n always raises this maximum by exactly 1. The worst-case formula is confirmed at https://en.wikipedia.org/wiki/Binary_search

### B3: S01_Halving L02

> Forty is too small, so the whole left half is out.

**Problem (major).** The key reasoning step is skipped. Forty being too small rules out the left half only because the list is sorted, so everything left of forty is even smaller. 'Sorted' is mentioned once in L01 and never connected to the elimination. A beginner can miss that the method fails on an unsorted list, which is the condition in learning goal 1.

**Decision: accepted, with another repair.** Sorting is the reason the left half can be dropped, and the script never connects the two, although learning goal 1 depends on it. The new caption adds the reason but keeps "Look at the middle one", which introduces the word "look", and "out", which L03 uses again.

**Evidence.** "Sorted" appears in L01 and L07 only, never as a reason. https://en.wikipedia.org/wiki/Binary_search says binary search works on sorted arrays and eliminates the half in which the target cannot lie.

### B4: S01_Halving L05

> Sixty-one. Found in four looks.

**Problem (minor).** The looks are never counted while they happen. There is no counter on screen, and the yellow borders of the cards already checked (40, 68, 53) are dimmed until they are almost invisible. L04 also ends with 'One card is left', so a viewer may count three looks and not see that checking the last card is the fourth. The number of looks is what scene 2 builds on.

**Decision: accepted, with another repair.** No look is counted as it happens, and "One card is left" can hide that checking the last card is the fourth look. An on-screen counter solves this; L05 can stay, because "Found in four looks" states the total that scene 2 builds on.

**Evidence.** S01_Halving has no counter object, and the range `out` includes mid, so the checked card is dimmed to 0.15 too. In the L05 frame the borders of 40, 53 and 68 are barely visible.


## Changes

1. **S01_Halving L02** (text; B3)
   - old: Look at the middle one. Forty is too small, so the whole left half is out.
   - new: Look at the middle one. Forty is too small. The list is sorted, so the whole left half is even smaller: all of it is out.
2. **S01_Halving L02** (visual; B4)
   - new: Add a counter below the row of cards (about y = -1.0, size 30, yellow). It shows "look 1" when card 40 is highlighted in L02, "look 2" for 68 in L03, "look 3" for 53 in L04 and "look 4" for 61 in L05. Change the number at the same moment as the yellow border appears, and keep "look 4" visible until the scene ends.
3. **S02_Counting L06** (visual; A1, B1)
   - new: Change the row labels to "before look 1", "before look 2", "before look 3", "before look 4". Keep the bars and "15 left", "7 left", "3 left", "1 left". Right-align the labels so they end about 0.25 left of the bars (bars start at x = -3.2); centred at x = -4.3 the longer text would almost touch them.
4. **S02_Counting L07** (text; A2, B2)
   - old: So a list twice as long costs only one more look. A million sorted numbers need at most twenty.
   - new: Double the list to thirty: one look leaves at most fifteen. So a list twice as long costs only one more look.
5. **S02_Counting L07** (text; A2, B2)
   - new: Keep doubling: a thousand sorted numbers need at most ten looks, a million at most twenty.
6. **S02_Counting L07** (visual; A2, B2)
   - new: When L07 starts, fade out the bars and build a table row by row. During L07: "15 numbers: at most 4 looks", "30 numbers: at most 5 looks", "60 numbers: at most 6 looks", with a small "×2" and "+1 look" between neighbouring rows. During the new line that follows L07: "…", then "1,000 numbers: at most 10 looks", then the existing yellow line "1,000,000 numbers: at most 20 looks" as the last row. Put no "×2" next to the "…", and keep all rows above y = -2.2 so they stay clear of the two-line caption.
7. **S02_Counting L07** (sources; A2, B2)
   - new: Extend this claim in sources.json with the new table values: 15 → 4, 30 → 5, 60 → 6, 1,000 → 10 (2^9 = 512 &lt;= 1,000 &lt; 2^10 = 1,024), 1,000,000 → 20. Add a claim that doubling the list raises the maximum by exactly one look, because floor(log2(2n)) = floor(log2 n) + 1.

## Not settled

- The second text change for L07 has old = null: it is a new narrated line directly after L07, so later line numbers and timings shift.
- The source of explainer.vlib was not supplied, so I could not check how voice and animation are synchronised. In S01 the cards dim about 0.5 s after the animation starts; if it runs alongside the voice, the left half may fade before the reason is spoken. Check this in the new render and delay the dimming to the second half of L02 if needed.
- The positions given for the counter, the longer row labels and the table are estimates from the frames and source code. Check them for overlaps in a new render.

## Check after the changes

2026-12-27, claude-opus-5-6: a new reviewer checked the 3 changed lines.

It found nothing.
