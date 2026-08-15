import subprocess
import json
import os

os.makedirs('.scratch', exist_ok=True)
issue_nums = [68, 69, 58, 53, 52, 75, 70, 74, 73]

for num in issue_nums:
    cmd = ['gh', 'issue', 'view', str(num), '--json', 'number,title,body,comments']
    res = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8')
    if res.returncode == 0:
        data = json.loads(res.stdout)
        with open(f'.scratch/issue_{num}.json', 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"Fetched #{num}: {data['title']}")
    else:
        print(f"Error fetching #{num}: {res.stderr}")
