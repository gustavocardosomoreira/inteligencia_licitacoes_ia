import json
import glob
import os

issue_order = [68, 69, 58, 53, 52, 75, 70, 74, 73]

for num in issue_order:
    fpath = f".scratch/issue_{num}.json"
    if os.path.exists(fpath):
        with open(fpath, "r", encoding="utf-8") as f:
            d = json.load(f)
        print(f"Issue #{d['number']}: {d['title']} | Body: {len(d['body'])} chars | Comments: {len(d['comments'])}")
