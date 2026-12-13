# Oracle fixtures

Frozen outputs of the removed legacy `psychtool` package, one JSON file per function (`{"function": ..., "cases": [{"input": ..., "output": ...}]}`). The differential tests in `tests/next` compare the rebuilt `psychtool_next` functions against them. The encoding is described in `tests/next/oracle_fixtures.py`.

They were written once by `tests/oracle_record.py`, which called the legacy package on synthetic inputs. The legacy package and the recorder were removed in casemoor-rename task 3.3. The last commit that still has both is `5e3f197` (`git show 5e3f197:tests/oracle_record.py`). The files are plain data. Do not edit them to make a test pass; a difference between the rebuilt function and a fixture is a behavior change to review.
