# 本仓只有声明（README / PRODUCT_PATCHES / LICENSE）加检查器（tools/）与其测试（tests/）。
# 机械化的三件事：①声明里的数字 == 命令实测（claims）②检查器自身行为（test）
# ③结构债基线数字由命令产出（baseline）。测试只用标准库 unittest，本机无 pytest。
# 依赖：python3（stdlib）+ git；`make` 只用于转发（Windows 上直接 `python tools/ci_entry.py`）；
# 不解析 YAML，因此不需要 PyYAML。
# 顺序即判据：先查依赖在场（deps-check）、被测文件在场（tools-check），再做任何判定——
# 被测物缺失时先报「缺工具」，不让后面的检查替它出一句误导的红（口径说明见 tests/hygiene_lib.py）。
.PHONY: ci claims test baseline baseline-check deps-check tools-check

# 被测物清单与五步实现都在 tools/ci_entry.py（纯标准库 Python，单源）：
# 这里只留转发，Windows/PowerShell 上没有 make 也能跑同一个入口（`python tools/ci_entry.py`）。
# 依赖口径：链内只需 python3 + git；make 只是启动器，不再是链内依赖。
ci:
	python3 tools/ci_entry.py

# SKIP 不计通过：claims 遇到 skip>0（有锚点却无可核快照）自己 exit 1，ci 跟着红
claims:
	python3 tools/check_claims.py

test:
	python3 -m unittest discover -s tests -v

baseline:
	python3 tools/gen_quality_baseline.py

baseline-check:
	python3 tools/gen_quality_baseline.py --check

# 依赖/被测物两步也走同一入口：清单只写在 tools/ci_entry.py 一处（两处写死必然漂）
deps-check:
	python3 tools/ci_entry.py --only deps-check

# 只查被测文件在不在，不跑检查：缺工具时后面每一步的报红都指向错的地方
tools-check:
	python3 tools/ci_entry.py --only tools-check
