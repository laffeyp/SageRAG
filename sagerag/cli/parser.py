"""The commands, their options and their help."""

from __future__ import annotations

import argparse
import sys

from sagerag.cli.commands import (
    _cmd_add,
    _cmd_build,
    _cmd_check,
    _cmd_fetch,
    _cmd_inspect,
    _cmd_open,
    _cmd_packs,
    _cmd_query,
    _cmd_remove,
    _cmd_serve,
)
from sagerag.cli.repl import _cmd_repl
from sagerag.document import Structure
from sagerag.indexing.build import DEFAULT_PROFILE, PROFILES
from sagerag.indexing.corpus import CORPORA_FOLDER, MANIFEST
from sagerag.packs.registry import TOP
from sagerag.packs.store import PAGE_LIMIT
from sagerag.retrieval.search import LAST_TRACE

OPTION_TOP = "--top"
OPTION_SENTENCES = "--sentences"
OPTION_COMPRESS = "--compress"
OPTION_TEMPLATE = "--template"
ADD = "add"
DIR_ARGUMENT = "dir"
OPTION_NAME = "--name"
OPTION_PROFILE = "--profile"
OPTION_FOR = "--for"
OPTION_CAPTIONS = "--captions"
OPTION_STRUCTURE = "--structure"
OPTION_SIGNALS_OUT = "--signals-out"
CHECK = "check"
PATH_ARGUMENT = "path"
REMOVE = "remove"
PACK_ARGUMENT = "pack"
DOC_ARGUMENT = "doc"
OPTION_YES = "--yes"
BUILD = "build"
NAME_ARGUMENT = "name"
OPTION_EMBED = "--embed"
PACKS = "packs"
FETCH = "fetch"
OPTION_MANIFEST = "--manifest"
OPTION_CORPORA_DIR = "--corpora-dir"
INSPECT = "inspect"
WHAT_ARGUMENT = "what"
OPTION_TRACE_PATH = "--trace-path"
QUERY = "query"
QUESTION_ARGUMENT = "question"
OPEN = "open"
DOCUMENT_ARGUMENT = "document"
PAGE_ARGUMENT = "page"
OPTION_NO_PAGER = "--no-pager"
REPL = "repl"
SERVE = "serve"
OPTION_DIR = "--dir"
OPTION_PAGES = "--pages"
K_METAVAR = "<k>"
N_METAVAR = "<n>"
SCORE_METAVAR = "<score>"
FILE_METAVAR = "<file>"
PROGRAM = "sagerag"
COMMAND_ARGUMENT = "command"
COMMAND_METAVAR = "<command>"
LABEL_ARGUMENT = "label"
LABEL_METAVAR = "LABEL"
STORE_TRUE = "store_true"
PATH_METAVAR = "PATH"
ADAPTER_MODEL_METAVAR = "ADAPTER:MODEL"
DIR_METAVAR = "DIR"
LAST_SEARCH = "last"

HELP = f"""\
usage: sagerag <command> [options]

Search your own documents and read the passages that match.

Commands:
  check <folder|file>        say what to look at in each book before building it
  add <folder|file>          name a folder of documents, or add a file to a pack
      --name <pack>          the pack's name (required)
      --profile <kind>       prose, technical, or code; sets the chunk size
                             (default {DEFAULT_PROFILE})
      --for <note>           what the pack is for; shown by packs and over MCP
      --captions             have a vision model describe the figures (slow)
      --structure <kind>     docling, or own: what divides and titles a PDF
                             (default docling)
  build [<pack>]             read, chunk, and embed one pack, or all of them
      --embed <model>        another embedding model: ollama:<name> or st:<name>
  packs                      list your packs
  remove <pack> <document>   take one document out; the file itself is kept
      --yes                  do not ask first

  query <pack> [<question>]  print the passages that match your question
      --top <k>              return k passages (default {TOP})
      --sentences <n>        keep the n most relevant sentences of each passage
      --compress <score>     drop sentences scoring below this, from 0 to 1;
                             try 0.3 to 0.5
      --template <file>      set the passages into your text, at {{{{passages}}}}
      --no-pager             print long results straight to the terminal
  open <pack> <document> <page>
                             read one page whole
  repl [<pack>]              keep asking; switch packs and settings as you go
      (same options as query)
  serve                      let an AI assistant search your packs, over MCP
      --dir <folder>         where registry.json and packs/ are (default: here)
      --pages <n>            let it open n pages per question; 0 for none
                             (default {PAGE_LIMIT})
      (same options as query, except --no-pager)

  inspect last               show how the last search ranked its passages
  fetch                      restore the documents listed in corpus.json

Examples:
  sagerag add ~/docs --name mydocs
  sagerag build mydocs
  sagerag query mydocs "your question" --top 3

'sagerag <command> --help' has the full detail on one command.
"""
EMBED_HELP = (
    "embedding backend as <adapter:model>, split on the first colon: "
    "'ollama:<model>' (e.g. ollama:embeddinggemma-2:latest) or "
    "'st:<hf-model-id>' (sentence-transformers); omitted = in-process default"
)


class _MainParser(argparse.ArgumentParser):
    """The top-level help is written out: argparse would list the commands and
    hide every option one level down."""

    def format_help(self) -> str:
        return HELP


def _positive(text: str) -> int:
    if not text.isdigit() or int(text) == 0:
        raise argparse.ArgumentTypeError(f"must be a whole number above 0, got {text!r}")
    return int(text)


def _add_search_options(parser, *, pager: bool) -> None:
    """The settings of a search, the same for `query`, `repl`, and `serve`."""
    parser.add_argument(
        OPTION_TOP,
        type=_positive,
        default=TOP,
        metavar=K_METAVAR,
        help="return k passages per question (default %(default)s)",
    )
    parser.add_argument(
        OPTION_SENTENCES, type=_positive, metavar=N_METAVAR, help="keep the n most relevant sentences of each passage"
    )
    parser.add_argument(
        OPTION_COMPRESS,
        type=float,
        metavar=SCORE_METAVAR,
        help="drop sentences scoring below this, 0 to 1; try 0.3 to 0.5",
    )
    parser.add_argument(
        OPTION_TEMPLATE,
        metavar=FILE_METAVAR,
        help="a text file with {{passages}} where the passages go, and {{pack}} for the "
        "pack's name; default: the commentary template",
    )
    if pager:
        parser.add_argument(
            OPTION_NO_PAGER,
            action=STORE_TRUE,
            help="print long results straight to the terminal, not through the pager",
        )


def main(argv=None) -> int:
    parser = _MainParser(prog=PROGRAM)
    sub = parser.add_subparsers(
        dest=COMMAND_ARGUMENT, required=True, metavar=COMMAND_METAVAR, parser_class=argparse.ArgumentParser
    )

    p_add = sub.add_parser(ADD, help="register a source dir (no build)")
    p_add.add_argument(DIR_ARGUMENT, help="a folder of documents, or one file")
    p_add.add_argument(OPTION_NAME, required=True, help="the pack's name")
    p_add.add_argument(
        OPTION_PROFILE,
        choices=sorted(PROFILES),
        default=DEFAULT_PROFILE,
        help="chunking profile for the pack's text kind (default: %(default)s)",
    )
    p_add.add_argument(
        OPTION_FOR,
        dest=LABEL_ARGUMENT,
        metavar=LABEL_METAVAR,
        help="a note on what the pack is for, shown by `packs`; it changes nothing else",
    )
    p_add.add_argument(
        OPTION_CAPTIONS,
        action=STORE_TRUE,
        help="have a vision model describe each figure and make the description "
        "searchable; it is the vision model's text, not the book's, and it is slow",
    )
    p_add.add_argument(
        OPTION_STRUCTURE,
        choices=list(Structure),
        default=Structure.DOCLING,
        help="how a PDF is divided and titled: by Docling's own structure, or by "
        "SageRAG's earlier rules (default: %(default)s)",
    )
    p_add.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_add.set_defaults(func=_cmd_add)

    p_check = sub.add_parser(CHECK, help="say what to look at in each book before building it")
    p_check.add_argument(PATH_ARGUMENT, help="a folder of documents, or one file")
    p_check.set_defaults(func=_cmd_check)

    p_remove = sub.add_parser(REMOVE, help="take one document out of a pack; the file itself is kept")
    p_remove.add_argument(PACK_ARGUMENT)
    p_remove.add_argument(DOC_ARGUMENT, help="the document's path relative to the pack's dir")
    p_remove.add_argument(OPTION_YES, action=STORE_TRUE, help="do not ask first")
    p_remove.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_remove.set_defaults(func=_cmd_remove)

    p_build = sub.add_parser(BUILD, help="build one or all registered packs")
    p_build.add_argument(NAME_ARGUMENT, nargs="?")
    p_build.add_argument(OPTION_EMBED, metavar=ADAPTER_MODEL_METAVAR, help=EMBED_HELP)
    p_build.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_build.set_defaults(func=_cmd_build)

    p_packs = sub.add_parser(PACKS, help="list built packs (read-only)")
    p_packs.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_packs.set_defaults(func=_cmd_packs)

    p_fetch = sub.add_parser(FETCH, help="restore corpora/ from corpus.json (verify sha256)")
    p_fetch.add_argument(OPTION_MANIFEST, default=MANIFEST, metavar=PATH_METAVAR)
    p_fetch.add_argument(OPTION_CORPORA_DIR, default=CORPORA_FOLDER, metavar=DIR_METAVAR)
    p_fetch.set_defaults(func=_cmd_fetch)

    p_inspect = sub.add_parser(INSPECT, help="print the last retrieve trace (read-only)")
    p_inspect.add_argument(WHAT_ARGUMENT, choices=[LAST_SEARCH])
    p_inspect.add_argument(OPTION_TRACE_PATH, default=LAST_TRACE, metavar=PATH_METAVAR)
    p_inspect.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_inspect.set_defaults(func=_cmd_inspect)

    p_query = sub.add_parser(QUERY, help="query a built pack and print the cited result")
    p_query.add_argument(PACK_ARGUMENT)
    p_query.add_argument(QUESTION_ARGUMENT, nargs="?", help="omit to open a read loop over the pack")
    _add_search_options(p_query, pager=True)
    p_query.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_query.set_defaults(func=_cmd_query)

    p_open = sub.add_parser(OPEN, help="read one page of a document whole")
    p_open.add_argument(PACK_ARGUMENT)
    p_open.add_argument(DOCUMENT_ARGUMENT, help="its file name as cited, or enough of it to tell it from the others")
    p_open.add_argument(PAGE_ARGUMENT, type=_positive, help="the page number as cited (p.42), or the part number")
    p_open.add_argument(
        OPTION_NO_PAGER, action=STORE_TRUE, help="print a long page straight to the terminal, not through the pager"
    )
    p_open.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_open.set_defaults(func=_cmd_open)

    p_repl = sub.add_parser(REPL, help="a read loop over the packs; switch packs with :<pack>")
    p_repl.add_argument(PACK_ARGUMENT, nargs="?", help="pack to start on (default: the first built pack)")
    _add_search_options(p_repl, pager=True)
    p_repl.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_repl.set_defaults(func=_cmd_repl)

    p_serve = sub.add_parser(SERVE, help="run the MCP stdio server (stdout is the protocol)")
    p_serve.add_argument(
        OPTION_DIR,
        metavar=PATH_METAVAR,
        help="run in this directory, where registry.json and packs/ live (default: current directory)",
    )
    p_serve.add_argument(
        OPTION_PAGES,
        type=int,
        default=PAGE_LIMIT,
        metavar=N_METAVAR,
        help="let the assistant open up to n pages for each question; 0 turns opening off (default %(default)s)",
    )
    _add_search_options(p_serve, pager=False)
    p_serve.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    p_serve.set_defaults(func=_cmd_serve)

    if not (sys.argv[1:] if argv is None else argv):
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130  # the shell's code for a run stopped by Ctrl-C
