PYTHON ?= python3
BENCH = $(PYTHON) -B -m thai_ocr
export PDF EVIDENCE RELIABILITY ACCURACY
.PHONY: setup demo test download accuracy reliability report replay
setup:
	@$(PYTHON) -B -c 'import sys; assert sys.version_info >= (3,9), "Python 3.9+ required"; from thai_ocr import runner; print("Ready. Live image preparation requires macOS.")'
demo:
	$(BENCH) demo
test:
	$(PYTHON) -B -m unittest discover -v
download:
	$(BENCH) download
accuracy:
	$(BENCH) accuracy
reliability:
	@test -n "$$PDF" || { echo "Supply PDF=/path/to/file.pdf"; exit 1; }
	$(BENCH) reliability "$$PDF"
report:
	@test -n "$$RELIABILITY" && test -n "$$ACCURACY" || { echo "Supply RELIABILITY and ACCURACY summary.json paths"; exit 1; }
	$(BENCH) report "$$RELIABILITY" "$$ACCURACY"
replay:
	@test -n "$$EVIDENCE" || { echo "Supply EVIDENCE=/private/archive/root (see README)"; exit 1; }
	$(BENCH) replay "$$EVIDENCE"
