# Reproduces everything from the downloaded subset: raw -> marts -> tests -> executed notebooks (Power BI reads the marts).
.PHONY: all install data marts test notebooks clean

export PYTHONPATH := $(CURDIR)/src
NOTEBOOKS := $(wildcard notebooks/*.py)

all: data marts test notebooks

install:
	pip install -r requirements.txt

data:
	python -m lastmile.data

marts:
	python -m lastmile.marts

test:
	pytest -q

notebooks:
	jupytext --to ipynb $(NOTEBOOKS)
	jupyter nbconvert --to notebook --execute --inplace notebooks/*.ipynb

clean:
	rm -rf data/marts/*
