# Fact review

**No open changes after a review by AI.**

Two AI reviewers looked for errors independently. One knew the brief, the other saw only what a viewer sees. A third AI decided on each finding. It was not told which reviewer a finding came from, but the words of a finding can give it away.

- 6 findings: 0 accepted, 5 accepted with another repair, 1 rejected. 0 more problems found by the adjudicator.
- 2026-12-29, claude-opus-5-6 (claude-cli), with web search.
- No human expert is part of this process. Errors can remain.

## Findings

### B1: S01_Halving L02

> Look at the middle one. Forty is too small. The list is sorted, so the whole left half is even smaller: all of it is out.

**Problem (major).** The picture runs ahead of the voice. The border on 40 and the greying of 3 to 40 appear to be over about one second after the line starts, while the voice is still saying 'Look at the middle one'. Card 40 is then almost invisible when the voice compares it with 61, and the left half is gone several seconds before the reason (the list is sorted) is spoken. The central step looks like an unexplained jump. L03 (68) and L04 (53) have the same problem: the card being judged is already dark when it is judged.

**Decision: accepted, with another repair.** The cards go dark about 1.2 s after each line starts, so the left half disappears before the voice gives the reason (the list is sorted), which is the core of learning goal 1. I keep the text and tie the dimming to a fraction of each line's duration, because fixed seconds would break with another voice.

**Evidence.** S01_Halving plays the highlight (0.5 s) and the dimming (0.7 s) directly after self.say(line), with no wait. Calculation for L06: 35.9 - 31.6 = 4.3 s, but its animations take 1.0 + 3 x 0.6 = 2.8 s. That would leave 1.5 s for ten spoken words, so animation and voice must overlap. In L02, 'so the whole left half' starts only after 13 of about 26 words, roughly 5 s into a 10.3 s line.

### B4: S02_Counting L07

> at most 4 looks

**Problem (minor).** The first scene ends with 'Found in four looks', and then the table says 'at most 4 looks' without explaining 'at most'. The viewer never hears that a search can end earlier, for example after one look if the target is 40. It is easy to think that 15 numbers always take four looks, or that 'at most' is only a cautious phrase.

**Decision: accepted, with another repair.** The brief says that 'at most' matters because a lucky search ends earlier, but the video never shows or says this, and the table's 'at most 4 looks' appears without a link to the bars. I put the lucky case in L05 and the limit of four in L06, where the bars show the reason for it.

**Evidence.** No line in L01 to L08 mentions an earlier end. In the source, 40 is the first card checked: (0 + 14) // 2 = 7 and NUMBERS[7] = 40. https://en.wikipedia.org/wiki/Binary_search gives one iteration as the best case, when the target is the middle element.

### B5: S01_Halving L05

> Sixty-one. Found in four looks.

**Problem (minor).** The method is never named. No narrated line and no on-screen text shown says 'binary search'. The headings are only 'Halve the search' and 'Count the looks'. A newcomer finishes the video without the term needed to look the method up or recognise it later.

**Decision: accepted, with another repair.** The method's name is missing from all narration and on-screen text, so a newcomer cannot look it up. Naming it in L06, after the viewer has seen it work, is better than a longer heading.

**Evidence.** stages_long is 'Halve the search' and 'Count the looks', and none of the eight captions or supplied frames contains 'binary search'. The standard name is confirmed at https://en.wikipedia.org/wiki/Binary_search

### B3: S02_Counting L07

> Double the list to thirty: one look leaves at most fifteen.

**Problem (minor).** The viewer has learned to look at 'the middle one', but thirty cards have no single middle card. Every list shown so far (15, 7, 3, 1) had an exact middle. The video does not say which card to take, so a careful beginner cannot see where 'at most fifteen' comes from: the two sides have 14 and 15 cards.

**Decision: rejected.** The sentence is true whichever of the two middle cards is taken, and 'at most' already covers the uneven split. The simplification creates no false belief, and explaining the two middle cards would distract from the point about doubling.

**Evidence.** Calculation: 30 - 1 = 29 cards remain, split 14 and 15, so at most 15 are left for either choice. https://en.wikipedia.org/wiki/Binary_search describes rounding the middle position down, and rounding up as an alternative.

### A1, B2: S02_Counting L08

> Keep doubling: a thousand sorted numbers need at most ten looks, a million at most twenty.

**Problem (minor).** Both limits are correct, but the doubling shown on screen does not reach them. The table starts at 15 and doubles to 30 and 60. If the viewer keeps doubling, ten looks cover 960 numbers and twenty looks cover 983,040. Both fall just short of 1,000 and 1,000,000, so a viewer who checks the step gets eleven and twenty-one looks. The jump from 60 to 1,000 is also not shown.

**Decision: accepted, with another repair.** Both limits are correct, but 'Keep doubling' from 15 leads to 960 and 983,040, so a viewer who checks it can conclude 11 and 21 looks. A's fix calls 31 'twice as long' as 15, which is wrong, and B's fix gives up the memorable round numbers. My version keeps 1,000 and 1,000,000 and makes both checkable.

**Evidence.** Calculation: 15 x 2^6 = 960 and 15 x 2^16 = 983,040. The largest part left from 1,000 is 500, 250, 125, 62, 31, 15: six looks, plus four for 15 numbers = 10. 1,000 x 2^10 = 1,024,000 >= 1,000,000, so 10 + 10 = 20 looks are enough. The worst-case formula floor(log2 n) + 1 is confirmed at https://en.wikipedia.org/wiki/Binary_search


## Changes

1. **S01_Halving L02** (visual; B1)
   - new: Keep the yellow border and the 'look 1' counter at the start of the line, but keep card 40 and the left half fully bright at first. Start dimming 3 to 40 only when the voice says 'so the whole left half is even smaller', at about 50 % of the line's duration (about 5 s after the line starts with the current voice). In the code, add a wait between the highlight animation and the dimming animation, computed as a fraction of the line's duration.
2. **S01_Halving L03** (visual; B1)
   - new: Same repair: highlight 68 and show 'look 2' at the start, and keep 68 to 90 bright. Start dimming them at 'so the right part is out', at about 65 % of the line's duration (about 4 s after the line starts with the current voice).
3. **S01_Halving L04** (visual; B1)
   - new: Same repair: highlight 53 and show 'look 3' at the start. Dim 47 and 53 only after 'too small', at about 55 % of the line's duration (about 2 s after the line starts with the current voice), so that 61 stands alone when the voice says 'One card is left'.
4. **S01_Halving L05** (text; B4)
   - old: Sixty-one. Found in four looks.
   - new: Sixty-one. Found in four looks. Looking for forty would have taken only one.
5. **S02_Counting L06** (text; B4, B5)
   - old: Every look removes at least half of what is left.
   - new: This is binary search: every look removes at least half of what is left, so fifteen numbers need at most four looks.
6. **S02_Counting L08** (text; A1, B2)
   - old: Keep doubling: a thousand sorted numbers need at most ten looks, a million at most twenty.
   - new: A thousand numbers: six looks leave at most fifteen, so ten are enough. Double a thousand ten times and you pass a million: at most twenty looks.
7. **S02_Counting L08** (visual; A1, B2)
   - new: Keep the rows '1,000 numbers: at most 10 looks' and '1,000,000 numbers: at most 20 looks', and add a teal note (size 22, buff 0.6) to the right of each: '6 looks down to 15, + 4' for 1,000 and '10 doublings: + 10 looks' for 1,000,000. Shift the lower table left so that its 'at most' column lines up with the 'at most' column of the upper table; at the current position the notes would almost touch the right edge. Show the 1,000 row and its note at the start of the line, and the yellow 1,000,000 row and its note only when the voice says 'Double a thousand ten times', at about half of the line's duration.
8. **S02_Counting L08** (sources; A1, B2, B4)
   - new: Add three claims to sources.json. (1) 'Six looks reduce 1,000 numbers to at most 15, so 6 + 4 = 10 looks are enough.' Source: arithmetic, repeated floor(n/2): 1,000, 500, 250, 125, 62, 31, 15. (2) 'Ten doublings of 1,000 pass a million, so 10 + 10 = 20 looks are enough.' Source: arithmetic, 1,000 x 2^10 = 1,024,000 >= 1,000,000. (3) 'A search for 40 in the list shown ends after one look.' Source: 40 is the middle (8th) of the 15 numbers; the best case of binary search is one iteration, https://en.wikipedia.org/wiki/Binary_search

## Not settled

- The source of explainer.vlib was not supplied. That voice and animation overlap follows from the line timings, but I could not check whether self.say() makes the line's duration available for the waits. If it does not, splitting L02, L03 and L04 into two say() calls each would give the same timing.
- The dimming points (50 %, 65 %, 55 %) are estimates from word counts, not from the audio. Check them in a new render.
- L05, L06 and L08 become longer, so later timings shift. The width of the new two-line captions and the teal notes beside the lower table are estimated from the frames and must be checked for overlaps and the right edge.

## Check 1 after the changes

2026-12-29, claude-opus-5-6: a new reviewer confirmed 8 of 8 required changes, and looked at 3 lines that were new or moved.

- 1, S01_Halving L02: confirmed. At 20 % and 40 % of L02, card 40 is highlighted with 'look 1' and all cards are bright; at 60 % the cards 3 to 40 are dimmed.
- 2, S01_Halving L03: confirmed. At 20 % to 60 % of L03, card 68 is highlighted with 'look 2' and 68 to 90 are bright; at 80 % they are dimmed.
- 3, S01_Halving L04: confirmed. At 40 % and 60 % of L04, card 53 is highlighted with 'look 3' and 47 is still bright; at 80 % only 61 is bright. At 20 % the picture still shows 'look 2', a short delay at the start that does not bring the problem back.
- 4, S01_Halving L05: confirmed. Voice and caption of L05 now say 'Looking for forty would have taken only one.' after 'Found in four looks.'
- 5, S02_Counting L06: confirmed. L06 now names binary search and concludes that fifteen numbers need at most four looks, in both voice and caption, and the bars 15, 7, 3, 1 match.
- 6, S02_Counting L08: confirmed. L08 has the proposed text in voice and caption, with the reasons for ten and for twenty looks.
- 7, S02_Counting L08: confirmed. The 1,000 row and its teal note are there at 20 % and 40 %, the yellow 1,000,000 row and its note appear by 60 %, the 'at most' columns line up, and the notes stay inside the frame.
- 8, S02_Counting L08: confirmed. The sources list contains all three new claims with the arithmetic and the Wikipedia link, and the Wikipedia article confirms one iteration when the target is the middle element.

It found no new problem.
