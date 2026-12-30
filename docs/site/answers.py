"""The recorded answers for the start page, from the test of the example. Usage: answers.py EVAL.json > answers.json"""
import json
import sys

ROW = "Fifteen cards with sorted numbers are in a row."
PICTURES = {  # number of the question in the test: (picture, what is in it)
    2: ("14.68", f"{ROW} The cards from 3 to 40 are dark."),
    6: ("25.26", f"{ROW} Only card 61 is bright."),
    7: ("30.90", f"{ROW} Card 61 has a green border."),
    10: ("42.37", "Four bars show how many numbers are left before each look: 15, 7, 3 and 1."),
    11: ("51.00", "A table: 15 numbers need at most 4 looks, 30 need 5 and 60 need 6."),
}
answers = json.load(open(sys.argv[1], encoding="utf-8"))
json.dump([{"question": a["question"], "answer": a["answer"], "drawn": a["drawn"], "still": still, "picture": picture}
           for i, (still, picture) in PICTURES.items() for a in [answers[i - 1]]], sys.stdout, ensure_ascii=False)
