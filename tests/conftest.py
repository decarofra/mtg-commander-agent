import os

# Unit tests use synthetic cards: keep them offline and on the oracle-text heuristics.
os.environ.setdefault("MTG_AGENT_NO_TAGGER", "1")
