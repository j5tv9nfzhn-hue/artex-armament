"""apply 前的提示词关键词扫描：发现"派满/空槽/必须派 N 条/最多 8 条"就拦。

扫描范围：
- prompts/*.md（v2 追加段源文件）
- db/apply.sql 里所有 $arm$...$arm$ 的提示词正文

不扫描 db/apply.sql 的 replace() 搜索参数（那是补丁目标，不是提示词指令）；
实际文本由 db/apply.sql 末尾的 VERIFY_SQL 断言检查。
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = [
    re.compile(r"派满"),
    re.compile(r"空槽"),
    re.compile(r"必须派\s*\d+\s*条"),
    re.compile(r"最多\s*8\s*条"),
]


def scan(text: str, label: str) -> list[str]:
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for pattern in FORBIDDEN:
            if pattern.search(line):
                hits.append(f"{label}:{lineno}: {pattern.pattern}: {line.strip()}")
    return hits


def main() -> None:
    hits = []
    for path in sorted((ROOT / "prompts").glob("*.md")):
        hits += scan(path.read_text(encoding="utf-8"), str(path.relative_to(ROOT)))

    apply_sql = (ROOT / "db" / "apply.sql").read_text(encoding="utf-8")
    for index, body in enumerate(re.findall(r"\$arm\$(.*?)\$arm\$", apply_sql, re.S), 1):
        hits += scan(body, f"db/apply.sql $arm$ body #{index}")

    if hits:
        for hit in hits:
            print(hit)
        sys.exit(1)
    print("OK: no forbidden prompt keywords")


if __name__ == "__main__":
    main()
