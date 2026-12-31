"""Title paths and the pages that are not the book (sprints 039-040). Pure functions."""
from sagerag.ingestion.titles import (
    at_an_end,
    in_contents_or_index,
    is_page_list,
    is_toc_like,
    path_at,
    title_paths,
)

OUTLINE = [(0, "Part 2 The Patterns", 10), (1, "Chapter 11 Behavioral Patterns", 10),
           (2, "Unit of Work", 11), (2, "Lazy Load", 13), (0, "Index", 20)]


def doc(*parts):
    """[(page, markdown)] -> (markdown, page_map, offset_of)."""
    text, pages, at = "", [], {}
    for page, part in parts:
        if not pages or pages[-1][1] != page:
            pages.append((len(text), page))
        at[part] = len(text)
        text += part + "\n\n"
    return text, pages, at


def test_a_recurring_heading_is_placed_under_its_outline_entry():
    body = [(11, "## Unit of Work"), (11, "keeps a list"), (12, "## How It Works"), (12, "a"),
            (13, "## Lazy Load"), (13, "an object that"), (13, "## How It Works"), (13, "b"),
            (14, "## How It Works"), (14, "c")]
    text, pages, at = doc(*body)
    paths = title_paths(text, pages, OUTLINE)
    head = ("Part 2 The Patterns", "Chapter 11 Behavioral Patterns")
    assert path_at(paths, at["an object that"]) == (*head, "Lazy Load")
    assert path_at(paths, at["a"]) == (*head, "Unit of Work", "How It Works")
    assert path_at(paths, at["b"]) == (*head, "Lazy Load", "How It Works")


def test_an_entry_whose_heading_was_not_extracted_takes_effect_on_the_next_page():
    text, pages, at = doc((11, "## Unit of Work"), (11, "a"), (13, "still unit of work"), (14, "now lazy"))
    paths = title_paths(text, pages, OUTLINE)
    assert path_at(paths, at["still unit of work"])[-1] == "Unit of Work"
    assert path_at(paths, at["now lazy"])[-1] == "Lazy Load"


def test_without_an_outline_a_recurring_heading_goes_under_the_last_topic():
    body = []
    for i, name in enumerate(["Extract Method", "Inline Method", "Move Field"]):
        body += [(i + 1, f"## {name}"), (i + 1, f"## Motivation"), (i + 1, f"why {name}")]
    text, pages, at = doc(*body)
    paths = title_paths(text, pages, [])
    assert path_at(paths, at["why Inline Method"]) == ("Inline Method", "Motivation")


def test_a_numbered_heading_holds_the_unnumbered_ones_after_it():
    text, pages, at = doc((1, "## 5.2 Circuit Breaker"), (1, "a"), (2, "## Don't do it if it hurts"), (2, "b"),
                          (3, "## 5.3 Bulkheads"), (3, "c"))
    paths = title_paths(text, pages, [(0, "Part I Stability", 1), (0, "Part II Capacity", 9)])
    assert path_at(paths, at["b"]) == ("Part I Stability", "5.2 Circuit Breaker", "Don't do it if it hurts")
    assert path_at(paths, at["c"]) == ("Part I Stability", "5.3 Bulkheads")


def test_a_hash_line_in_code_is_not_a_heading():
    text, pages, at = doc((1, "## Shell"), (1, "```\n# comment\nls\n```"), (1, "after"))
    assert path_at(title_paths(text, pages, []), at["after"]) == ("Shell",)


def test_page_lists_and_contents_are_told_from_prose():
    contents = "\n".join(f"Rule number {i}   {i * 3}" for i in range(12))
    index = "\n".join(f"term {c}, {i}, {i + 40}-{i + 41}" for i, c in enumerate("abcdefghij", 10))
    prose = "\n".join(["The war ended in 1945", "and nobody", "remembered it.", "He was 40."] * 4)
    assert is_page_list(contents) and is_page_list(index) and not is_page_list(prose)
    assert is_toc_like("4.1 A . . . . . 46 4.2 B . . . . . 61 4.3 C . . . . . 65") and not is_toc_like("He said.... She said.... They all said....")


def test_contents_at_the_front_and_index_at_the_back_only():
    assert in_contents_or_index(("Contents",), 5, 400)
    assert not in_contents_or_index(("Contents", "Chapter 1"), 15, 400)
    assert in_contents_or_index(("Back Matter", "Index"), 390, 400)
    assert not in_contents_or_index(("Databases", "Index"), 100, 400)
    assert not in_contents_or_index(("Index",), None, None)
    assert at_an_end(12, 400) and at_an_end(390, 400) and at_an_end(None, None) and not at_an_end(170, 400)
