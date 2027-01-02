# A model using the MCP server

*2027-01-02. One session of Claude Code on real work, read from its transcript. Server at `38697ae`.*

**Question.** Does a model that is given the server use it as intended: a short list of places, then the page?

**Result.** No.

- It sent six searches within four seconds, before reading any result.
- All six used the defaults. Each returned 2,700 to 4,500 words.
- It opened no page.
- The tool's description told it to set `sentences` to 2 for a short list. It quoted this afterwards.
- Told to use the options, it sent `sentences: 2, top: 5`. The same question then returned 309 words.

Its own criticisms were checked against the packs. Of five, two were right: a passage under the wrong chapter (see [chapter titles](SPIKE-2027-01-02-chapter-titles.md)), and list numbers that end up on the line before, in at most 42 of 4,485 passages. "Matches words over meaning" was wrong: it had asked when to "merge code", and got a passage on merging code. "Repeats" were two different passages of one page.

**Reading.** The description named whole passages as the default and the short list as an option, so the default was the instruction that counted. Text that a model reads only after its first call would have come too late for all six.

**Changed.** Over MCP a passage is four sentences unless `sentences` says otherwise. The server's text now says what the system is, in standard terms.

**Limits.** One session and one model. Whether the new text works better has not been tested. That needs the same tasks given to fresh sessions with the old text and the new, including a small model, and a count of how often a page is opened.
