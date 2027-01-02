# Passages under the wrong chapter

*2027-01-02. Packs as built on 2026-12-30. Fix: sprint 077, `9c52942`.*

**Question.** A model using the server said that page 182 of *Clean Architecture* was cited under the chapter before its own. Is that so, and how common is it?

**Method.** For each book with bookmarks, each passage was compared with the last bookmark that has bookmarks under it and stands on an earlier page. A passage counts as misfiled when that title is not in its heading path.

**Result.** In `sw-arch`, 110 of 2,376 passages checked, in two books of ten. The causes, seen in the stored pages: Docling read the title as a table (*Clean Architecture*, chapter 18), as three separate headings (*Design Patterns*, chapter 2), or not at all (*Introduction to Algorithms*, part I). Everything after a missed title stays under the one before.

After the fix, the three worst books were read again:

| Book | Misfiled before | After |
|---|---|---|
| *Introduction to Algorithms* | 2,340 of 2,340 | 0 |
| *Clean Architecture* | 53 of 281 | 0 |
| *Design Patterns* | 57 of 395 | 11 |

The words of each book stayed within 10 of what they were.

**Conclusion.** The PDF's bookmarks are now used wherever Docling has no heading for one.

**Limits.** The count over the 83 books of `pdfs` gave 4,455 of 23,246, and it is too high: it does not know that "Parte Uno" is a part number, so most of one Spanish book's 1,610 are false. The 11 left in *Design Patterns* are in its appendices ("A: Glossary") and may be false in the same way; they were not looked into. A pack built before the fix keeps its old headings until its PDFs are read again. The effect on search was not measured.
