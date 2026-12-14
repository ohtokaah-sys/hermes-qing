# 本仓只有声明（README / PRODUCT_PATCHES / LICENSE）加检查器（tools/）与其测试（tests/）。
# 机械化的三件事：①声明里的数字 == 命令实测（claims）②检查器自身行为（test）
# ③结构债基线数字由命令产出（baseline）。测试只用标准库 unittest，本机无 pytest。
# 依赖：make、python3（stdlib）、git；不解析 YAML，因此不需要 PyYAML。
.PHONY: ci claims test baseline baseline-check deps-check

ci: deps-check claims baseline-check test
	@echo "CI PASS：deps-check → claims → baseline-check → test"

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
