"""One resource and one prompt for each pack.

A resource lists a pack's documents. Choosing a pack's prompt makes it active: a `retrieve`
that names no pack searches the active ones. Pages are not resources, because that would go
round the limit on opening them.
"""

from __future__ import annotations

import json
from urllib.parse import quote, unquote

from mcp import types

from sagerag.packs.store import documents
from sagerag.server.state import ServerState, _about, _names
from sagerag.server.tools import OPEN_NAME, TOOL_NAME, _text
from sagerag.signals import Tag

RESOURCE_PREFIX = "sagerag://pack/"


def handle_list_resources(state: ServerState) -> list[types.Resource]:
    out = [
        types.Resource(
            uri=RESOURCE_PREFIX + quote(n), name=n, mimeType="application/json", description=_about(state, n, e)
        )
        for n, e in state.built_packs().items()
    ]
    state.emit(Tag.RESOURCE_LISTED, resource_count=len(out))
    return out


def handle_read_resource(state: ServerState, uri: str) -> str:
    built = state.built_packs()
    name = unquote(uri.removeprefix(RESOURCE_PREFIX)) if uri.startswith(RESOURCE_PREFIX) else ""
    if name not in built:
        raise ValueError(f"no such resource: {uri}. Packs: {_names(state)}")
    docs = documents(state.pack_dir(name, built))
    state.emit(Tag.RESOURCE_READ, uri=uri)
    return json.dumps(
        {
            "pack": name,
            "note": built[name].label,
            "documents": [{"document": d.rel_path, "title": d.title, f"{d.unit}s": d.last} for d in docs],
        },
        indent=2,
        ensure_ascii=False,
    )


def handle_list_prompts(state: ServerState) -> list[types.Prompt]:
    out = [
        types.Prompt(
            name=n,
            description=f"Look things up in this pack. {_about(state, n, e)}",
            arguments=[types.PromptArgument(name="question", description="what to look up", required=False)],
        )
        for n, e in state.built_packs().items()
    ]
    state.emit(Tag.PROMPT_LISTED, prompt_count=len(out))
    return out


def handle_get_prompt(state: ServerState, name: str, arguments: dict | None) -> types.GetPromptResult:
    if name not in state.built_packs():
        raise ValueError(f"no such prompt: {name!r}. Packs: {_names(state)}")
    state.emit(Tag.PROMPT_ACTIVATED, prompt_name=name)
    if name not in state.active:
        state.active.append(name)
        state.emit(Tag.SESSION_PACKS_CHANGED, packs=list(state.active))
    read_on = f", and read the pages worth reading with `{OPEN_NAME}`" if state.page_limit else ""
    text = (
        f'Look this up in the SageRAG pack "{name}": search it with `{TOOL_NAME}`{read_on}. Cite the document and page.'
    )
    question = ((arguments or {}).get("question") or "").strip()
    if question:
        text += f"\n\n{question}"
    return types.GetPromptResult(messages=[types.PromptMessage(role="user", content=_text(text))])
