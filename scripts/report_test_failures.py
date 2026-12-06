"""JUnit XML から失敗したテスト名とメッセージを GitHub アノテーションで出す。

Gradle の `testReleaseUnitTest` はコンソールに失敗テスト名を出さない
ことがあり、アノテーションの上限もあって原因が分からなくなる。
XML を直接読む方が確実。
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def main(argv: list[str]) -> int:
    limit = 10
    args: list[str] = []
    it = iter(argv[1:])
    for a in it:
        if a == "--max":
            limit = int(next(it))
        else:
            args.append(a)
    results = Path("app/build/test-results/testReleaseUnitTest")
    files = sorted(results.glob("*.xml")) if not args else [Path(a) for a in args]
    failed = 0
    for path in files:
        if not path.is_file():
            continue
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue
        for tc in root.iter("testcase"):
            for fail in tc.findall("failure"):
                failed += 1
                if failed > limit:
                    continue
                msg = (fail.get("message") or "").replace("\n", " ")[:180]
                print(f"::error::FAILED {tc.get('name')} :: {msg}")
    if failed == 0:
        print("::error::(no JUnit failures found - check compile errors above)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
