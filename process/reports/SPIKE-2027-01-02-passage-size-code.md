# Passage size for source code

*2027-01-02. Code at `23f3ae3`. Script: `eval/passage_sizes.py code`. Results: `eval/passage_sizes-code.json`.*

**Question.** `--profile code` cuts passages at 200 tokens. The number came from a vendor's blog. Is it right?

**Method.** As CodeSearchNet does (Husain et al., 2019): a docstring is the question, and its function is the answer. Every third module of Python's standard library was taken up to 300,000 tokens. The docstrings were removed from the code. 300 first sentences were asked, of functions whose `def` line occurs once.

**Result.**

| Size | Passages | Function in the first five | Function in the first 2,500 tokens |
|---|---|---|---|
| 200 | 1,826 | 72.7% | **89.0%** |
| 400 | 892 | 75.7% | 81.0% |
| 700 | 496 | **79.0%** | 73.3% |

For the same amount of text, 200 beats 400 (35 questions gained, 11 lost) and 700 (58 and 11); p is below 0.01 for both. In the first five, 700 beats 200 (40 and 21, p = 0.02), and five passages of 700 are three and a half times as much text.

**Conclusion.** 200 stays. It finds the function in the least text.

**Limits.** One language and one well-documented library. A docstring is written by someone who knows the code; a real question may be vaguer. Cutting at functions was not tried.
