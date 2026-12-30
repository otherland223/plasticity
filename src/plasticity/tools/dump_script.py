"""Turn script.jsonl into a readable narration script for review.

Usage: python -m plasticity.tools.dump_script [script.jsonl] > review/script.md
"""
import sys

from ..script_log import latest_rows


def main():
    scene = None
    for r in latest_rows(sys.argv[1] if len(sys.argv) > 1 else "script.jsonl"):
        if r["scene"] != scene:
            scene = r["scene"]
            print(f"\n## {scene}\n")
        cap = (r["caption"] or "").replace("\n", " ")
        extra = f"   [caption: {cap}]" if cap and cap != r["spoken"] else ""
        print(f"- ({r['t']:.0f}s, {r['dur']:.1f}s) {r['spoken']}{extra}")


if __name__ == "__main__":
    main()
