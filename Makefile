# 本仓只有声明（README / PRODUCT_PATCHES / LICENSE），没有代码与测试。
# 所以唯一值得机械化的检查是「声明里的数字 == 命令实测」，见 tools/check_claims.py。
# 依赖：make、python3（stdlib）、git；不解析 YAML，因此不需要 PyYAML。
.PHONY: ci claims deps-check

ci: deps-check claims

claims:
	python3 tools/check_claims.py

deps-check:
	@missing=""; \
	command -v make >/dev/null 2>&1 || missing="$$missing make"; \
	command -v python3 >/dev/null 2>&1 || missing="$$missing python3"; \
	command -v git >/dev/null 2>&1 || missing="$$missing git"; \
	if [ -n "$$missing" ]; then echo "FAIL 缺依赖:$$missing（make ci 需要 make/python3）"; exit 1; fi; \
	echo "DEPS ok | $$(python3 -V 2>&1) | make $$(make -v | sed -n 1p | awk '{print $$3}') | $$(git --version) | 本仓不用 PyYAML"
