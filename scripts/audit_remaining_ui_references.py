"""只读审计：页面和组件中的残留引用。仅扫描，不修改任何内容。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = [
    ROOT / "app.py",
    ROOT / "src" / "visualization" / "components.py",
]
TARGETS.extend(sorted((ROOT / "pages").glob("*.py")))

PATTERNS = [
    "case_frame",
    "selected_museum",
    "active_museums",
    "source_scope",
    "选择博物馆",
    "馆藏",
    "人工复核",
    "裁剪编号",
    "无可确认装饰纹样",
    "HP000",
]


def main():
    for fp in TARGETS:
        if not fp.exists():
            continue
        try:
            lines = fp.read_text(encoding="utf-8").splitlines()
        except Exception:
            continue
        for i, line in enumerate(lines, 1):
            for pat in PATTERNS:
                if pat in line:
                    print(f"{fp.relative_to(ROOT)}:{i}: [{pat}] {line.strip()[:120]}")
                    break


if __name__ == "__main__":
    main()
