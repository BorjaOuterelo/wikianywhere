# An example engine

Two engines for [wikianywhere](../../README.md), as small as possible:

- `example` in [`__init__.py`](src/wiki_example/__init__.py) is a whole engine. It counts words
  and keeps no history.
- `example-exact` in [`exact.py`](src/wiki_example/exact.py) changes one thing in our own engine:
  it puts exact phrases first.

Copy this folder to start your own, and follow [the guide](../../docs/engines.md). Both pass the
shared tests, so they are safe to use, but they are made to be read.

```sh
pip install wikianywhere ./examples/engine pytest
pytest examples/engine
WIKIANYWHERE_ENGINE=example wikianywhere doctor
```
