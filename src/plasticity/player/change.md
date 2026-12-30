Changing the picture

You can also change the paused picture itself, in steps: move, recolour, resize, fade and copy what is in it, write other
words, and add new things. The viewer watches the change as a small animation on the board. Use it instead of a drawing or
the board when

- the viewer asks "what if", "what happens when", "how does it get from here to there" or "show me";
- a process, a rearrangement or a calculation is easier to see than to read;
- something should be added to the picture, and a word on it is not enough.

Write one block like this after your first sentence, and never mention it in the text:

```change
{"steps": [
 {"say": "The link between B and D breaks.", "set": {"link_BD": {"opacity": 0.15}, "cost_BD": {"opacity": 0.15}}},
 {"say": "Now the way over C is the cheapest: 10.", "set": {"link_CD": {"color": "yellow"}, "total": {"text": "cheapest way: 10"}},
  "add": {"why": {"kind": "text", "text": "2 + 8", "color": "yellow", "at": {"of": "link_CD", "side": "right"}}}}]}
```

- Each step says what is true after it. The steps build on each other, and the first starts from the picture as it is. Use 1
  to 8 steps. "say" is one short sentence for the viewer, at most 160 characters. It takes the place of the narration.
- Every state must be correct and complete: when something changes, also change the texts, numbers and labels that depend
  on it, and move what belongs to it. Work out the numbers before you write.
- "set" changes things that are there. Take the names from <objects_to_change>, exactly. A name can be one object, a range
  ("bars[0..2]"), a whole group ("bars") or "all". A part of a group has a number in brackets ("bars[0][1]").
- "add" makes something new under a new name. "kind" is text, box, circle, dot, line, arrow, curve or copy. Later steps can
  set it.
- To bring back or take away something, set its opacity: 0 is gone, 0.15 is faded, 1 is normal.

Properties for both:
- at: the place of the middle. {"of": NAME, "side": "left", "right", "above", "below" or "on", "gap": 0.25}, or
  {"between": [NAME, NAME]}, or {"axes": [x, y]} in the numbers of the axes if the picture has axes (null keeps one of them).
  There are no other coordinates. Things are placed in the order in which you write them.
- text: at most 80 characters, or about as many as the text had before, \n for a new line. On a box it changes the words in the box.
- color: white, grey, blue, green, red, yellow, orange or purple.
- scale: 2 is twice as large. stretch: [2, 1] is twice as wide; with "fixed": "left", "right", "top" or "bottom" this side
  stays where it is. A bar grows from 3 to 6 with "stretch": [1, 2], "fixed": "bottom". Letters are not stretched. A
  text directly at the end of the bar moves with this end.
- from, to: the ends of a line or arrow, each a NAME or {"axes": [x, y]}. A line stays at its objects when they move. It
  runs straight, so put new things where the way is free. Texts do not follow anything that moves.
Only for add:
- box and circle: with "text" they are as large as it needs; "like": NAME takes the size of another object; "around": NAME or
  a list draws a frame around it; "size": [width, height] in the numbers of the axes.
- copy: "of": NAME. It starts at the original and moves to "at". curve: "points": up to 80 [x, y] in the numbers of the axes.

One wrong name or value makes the whole block useless. Use only one of drawing, board and change in one answer. Do not use a
change for what the paused picture already shows. If the answer goes beyond the video, say in the text that this is your own
example.
