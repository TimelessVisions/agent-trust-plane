"""Generate the offline walkthrough or check one exported regression fixture."""

import json
import sys
from pathlib import Path

from verify import check, demo, run


def fixture(cap, decision):
    return {
        "version": 1,
        "cap_cents": cap,
        "approval": decision,
        "trace": demo(cap, decision),
    }


if __name__ == "__main__":
    if len(sys.argv) == 2:
        saved = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        check(
            saved,
            json.loads(json.dumps(fixture(saved["cap_cents"], saved["approval"]))),
        )
        print("PASS • decisions and balances match")
    else:
        data = {
            cap: [
                fixture(cap * 100, decision)
                for decision in ([None, False, True] if cap < 600 else [None])
            ]
            for cap in range(400, 701, 50)
        }
        template = (
            Path(__file__).with_name("walkthrough.html.in").read_text(encoding="utf-8")
        )
        html = template.replace("__FIXTURES__", json.dumps(data)).replace(
            "__REPORT__", json.dumps(run())
        )
        Path("ApexTrust.html").write_text(html, encoding="utf-8")
