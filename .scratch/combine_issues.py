import json
import os

issue_order = [68, 69, 58, 53, 52, 75, 70, 74, 73]

output_md = []

for num in issue_order:
    fpath = f".scratch/issue_{num}.json"
    with open(fpath, "r", encoding="utf-8") as f:
        d = json.load(f)
    
    output_md.append(f"# Issue #{d['number']}: {d['title']}\n")
    output_md.append("## Body\n")
    output_md.append(d['body'] + "\n")
    
    if d.get('comments'):
        output_md.append("## Comments\n")
        for i, c in enumerate(d['comments'], 1):
            author = c.get('author', {}).get('login', 'unknown')
            created = c.get('createdAt', '')
            output_md.append(f"### Comment {i} by @{author} ({created})\n")
            output_md.append(c.get('body', '') + "\n")
    else:
        output_md.append("*(No comments)*\n")
    output_md.append("\n---\n")

full_content = "\n".join(output_md)

with open(".scratch/all_fetched_issues.md", "w", encoding="utf-8") as f:
    f.write(full_content)

print(f"Wrote all issues to .scratch/all_fetched_issues.md ({len(full_content)} chars)")
