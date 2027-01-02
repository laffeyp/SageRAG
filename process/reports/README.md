# Findings

What was measured on SageRAG, one line for each question. A report says what was run, on what, and what came out. The scripts and the raw results are in `eval/`.

| Date | Question | Answer | Report |
|---|---|---|---|
| 2027-01-02 | Does a 15% overlap between passages help? | No. No difference on books or on code. Removed. | [passage overlap](SPIKE-2027-01-02-passage-overlap.md) |
| 2027-01-02 | Is 200 tokens the right size for source code? | Yes, of 200, 400 and 700: the function is in the first 2,500 tokens for 89% of questions, against 81% and 73%. | [passage size for code](SPIKE-2027-01-02-passage-size-code.md) |
| 2027-01-02 | Are passages filed under the right chapter? | Most. Docling misses some chapter titles; one book had all its passages under "Preface". Fixed from the PDF's bookmarks. | [chapter titles](SPIKE-2027-01-02-chapter-titles.md) |
| 2027-01-02 | Does a model use the MCP server as intended? | In one session, no. It searched six times at the default settings and opened no page. The text and the defaults were changed. | [a model using the server](SPIKE-2027-01-02-model-using-the-server.md) |

A new test gets a file `SPIKE-<date>-<subject>.md` here and a row in this table. Choices settled by published work and not by a test are in `../planning/2027-01-01-core-against-best-practice/`.
