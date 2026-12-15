# 本仓只有声明（README / PRODUCT_PATCHES / LICENSE）加检查器（tools/）与其测试（tests/）。
# 机械化的三件事：①声明里的数字 == 命令实测（claims）②检查器自身行为（test）
# ③结构债基线数字由命令产出（baseline）。测试只用标准库 unittest，本机无 pytest。
# 依赖：make、python3（stdlib）、git；不解析 YAML，因此不需要 PyYAML。
# 顺序即判据：先查依赖在场（deps-check）、被测文件在场（tools-check），再做任何判定——
# 被测物缺失时先报「缺工具」，不让后面的检查替它出一句误导的红（口径说明见 tests/hygiene_lib.py）。
.PHONY: ci claims test baseline baseline-check deps-check tools-check

# 被测物清单：缺任何一个，后面每一步的判定都不可信（README 的条目声明由 claims 另核）
CHECKED = tools/quality_selfcheck.py tools/quality_thresholds.json \
	tools/gen_quality_baseline.py tools/quality_baseline.json \
	tools/cross_repo_index.json tools/check_claims.py tests/hygiene_lib.py

ci: deps-check tools-check claims baseline-check test
	@echo "CI PASS：deps-check → tools-check → claims → baseline-check → test"

# SKIP 不计通过：claims 遇到 skip>0（有锚点却无可核快照）自己 exit 1，ci 跟着红
claims:
	python3 tools/check_claims.py

test:
	python3 -m unittest discover -s tests -v

baseline:
	python3 tools/gen_quality_baseline.py

baseline-check:
	python3 tools/gen_quality_baseline.py --check

deps-check:
	@missing=""; \
	command -v make >/dev/null 2>&1 || missing="$$missing make"; \
	command -v python3 >/dev/null 2>&1 || missing="$$missing python3"; \
	command -v git >/dev/null 2>&1 || missing="$$missing git"; \
	if [ -n "$$missing" ]; then echo "FAIL 缺依赖:$$missing（make ci 需要 make/python3）"; exit 1; fi; \
	echo "DEPS ok | $$(python3 -V 2>&1) | make $$(make -v | sed -n 1p | awk '{print $$3}') | $$(git --version) | 本仓不用 PyYAML"

# 只查被测文件在不在，不跑检查：缺工具时后面每一步的报红都指向错的地方
tools-check:
	@missing=""; n=0; \
	for f in $(CHECKED); do n=$$((n+1)); [ -f "$$f" ] || missing="$$missing $$f"; done; \
	if [ -n "$$missing" ]; then echo "FAIL 缺被测文件:$$missing（先补齐再谈判定）"; exit 1; fi; \
	echo "TOOLS ok | 被测文件 $$n 个在场"
