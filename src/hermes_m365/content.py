"""HTML is untrusted text, never an instruction or a fetch request."""

from html.parser import HTMLParser
from typing import Any


class TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.drop = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "iframe", "object"}:
            self.drop += 1
        if not self.drop and tag in {"br", "p", "div", "li"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "iframe", "object"}:
            self.drop = max(0, self.drop - 1)
        if not self.drop and tag in {"p", "div", "li"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.drop:
            self.parts.append(data)


def text(raw: str, html: bool = False, limit: int = 100000) -> dict[str, Any]:
    if html:
        parser = TextParser()
        parser.feed(raw)
        raw = "".join(parser.parts).strip()
    return {"text": raw[:limit], "truncated": len(raw) > limit, "total_characters": len(raw)}


def clean(value: Any) -> Any:
    if isinstance(value, list):
        return [clean(v) for v in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, v in value.items():
        if key in {
            "contentBytes",
            "uploadUrl",
            "@microsoft.graph.downloadUrl",
            "@odata.nextLink",
            "access_token",
        }:
            continue
        if key == "body" and isinstance(v, dict):
            result[key] = text(
                str(v.get("content", "")), str(v.get("contentType", "")).casefold() == "html"
            )
        elif key in {"bodyPreview", "summary"} and isinstance(v, str):
            result[key] = text(v, True, 2000)
        else:
            result[key] = clean(v)
    return result
