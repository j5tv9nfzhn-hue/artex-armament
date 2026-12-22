"""对账 artex.exe 内置的 planner v1 与数据库里的 v1。

每次换二进制后、跑 db/apply.sql 之前先跑这个；对不上就停，说明
BASE_PATCHES 的替换目标可能已经不存在，apply 会静默失败。

用法：
    set PGPASSWORD=...
    python scripts/check_builtin_v1.py

可选环境变量：
    ARTEX_EXE  artex.exe 路径（默认 C:\\Users\\Administrator\\Desktop\\ARTEX程序\\artex.exe）
    PSQL       psql.exe 路径（默认 E:\\PostgreSQL\\bin\\psql.exe）
"""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

START = "你是一个网络安全平台授权渗透测试系统的".encode("utf-8")
END = "简洁、聚焦、高效。".encode("utf-8")


def _find_exe() -> Path:
    explicit = os.environ.get("ARTEX_EXE")
    if explicit:
        return Path(explicit)
    for name in ("artex.exe", "artex"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return Path(r"C:\Users\Administrator\Desktop\ARTEX程序\artex.exe")


def _find_psql() -> str:
    explicit = os.environ.get("PSQL")
    if explicit:
        return explicit
    found = shutil.which("psql")
    if found:
        return found
    for candidate in (r"E:\PostgreSQL\bin\psql.exe",
                      r"C:\Program Files\PostgreSQL\16\bin\psql.exe",
                      r"C:\Program Files\PostgreSQL\15\bin\psql.exe"):
        if Path(candidate).is_file():
            return candidate
    return "psql"


def main() -> None:
    if "PGPASSWORD" not in os.environ:
        sys.exit("PGPASSWORD is not set")

    exe = _find_exe()
    psql = _find_psql()
    data = exe.read_bytes()
    first = data.find(START)
    second = data.find(START, first + 1)
    if second < 0:
        sys.exit("planner v1 start marker not found twice")
    end = data.find(END, second)
    if end < 0:
        sys.exit("planner v1 end marker not found")
    v1 = data[second:end + len(END)].decode("utf-8")

    env = {**os.environ, "PGCLIENTENCODING": "UTF8"}
    sql = (
        "SELECT template_text FROM agent_prompts "
        "WHERE agent_id=(SELECT id FROM agents WHERE key='planner') AND version=1"
    )
    db = subprocess.check_output(
        [psql, "-h", "127.0.0.1", "-U", "artex", "-d", "artex", "-At", "-c", sql],
        env=env,
    ).decode("utf-8").replace("\r\n", "\n").rstrip("\n")

    print(f"binary v1: {len(v1)} chars, sha1={hashlib.sha1(v1.encode()).hexdigest()}")
    print(f"db v1:     {len(db)} chars, sha1={hashlib.sha1(db.encode()).hexdigest()}")
    if v1 != db:
        sys.exit("MISMATCH: binary v1 != db v1")
    print("OK: binary v1 == db v1")


if __name__ == "__main__":
    main()
