"""In-house LookML parser for the Phase 1 IR surface."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from strata_lookml.safe_paths import resolves_within

FIELD_KINDS = {"dimension", "dimension_group", "measure", "filter", "parameter"}
LIST_KEYS = FIELD_KINDS | {"view", "explore", "join", "include", "dashboard", "lookml_dashboard"}
_NEXT_PROPERTY = re.compile(r"\w+\s*:|\}")


@dataclass(frozen=True)
class ParsedDeclaration:
    kind: str
    name: str
    body: dict[str, Any]
    source_file: str
    refinement: bool = False


@dataclass(frozen=True)
class ParsedFile:
    path: str
    file_type: str
    properties: dict[str, Any] = field(default_factory=dict)
    declarations: list[ParsedDeclaration] = field(default_factory=list)
    # Set by `parse_repo` on a file it could not read; the file then has no content.
    error: str | None = None
    error_line: int | None = None


class LookMLParseError(ValueError):
    """Raised when the Phase 1 parser cannot read a LookML file."""

    def __init__(self, source: str, detail: str, line: int) -> None:
        super().__init__(f"{source}:{line}: {detail}")
        self.detail = detail
        self.line = line


class _LookMLScanner:
    def __init__(self, text: str, source: str) -> None:
        self.text = text
        self.source = source
        self.pos = 0

    def parse(self) -> list[tuple[str, Any]]:
        """The whole file. A brace that does not pair up is an error: whatever follows an extra
        `}`, or a block that is never closed, would be dropped or land in the wrong object."""
        entries = self._statements()
        if not self._eof():
            raise self._error("'}' closes nothing", self.pos)
        return entries

    def _statements(self) -> list[tuple[str, Any]]:
        """Up to the `}` that ends this block, or the end of the file; consumes neither."""
        entries: list[tuple[str, Any]] = []
        while True:
            self._skip_space_and_comments()
            if self._eof() or self._peek() == "}":
                return entries
            entries.append(self._statement())

    def _statement(self) -> tuple[str, Any]:
        key = self._read_key()
        self._skip_horizontal_space()
        self._expect(":")
        value = self._value(key)
        return key, value

    def _value(self, key: str) -> Any:
        self._skip_horizontal_space()
        if _is_semicolon_terminated(key):
            return self._semicolon_value(key)
        self._skip_to_value()
        if self._eof():
            return ""
        ch = self._peek()
        if ch == "{":
            return self._block()
        if ch == "[":
            return self._list()
        if ch in {'"', "'"}:
            value = self._quoted()
            if self._at_block():
                return {"name": value, "body": self._block()}
            return value
        value = self._raw_value()
        self._skip_horizontal_space()
        if self.text.startswith(";;", self.pos):  # a stray terminator after a plain value
            self.pos += 2
            return value
        if self._at_block():
            return {"name": value, "body": self._block()}
        return value

    def _skip_to_value(self) -> None:
        """A value may start on a later line, unless what stands there is the next property."""
        start = self.pos
        self._skip_space_and_comments()
        crossed = "\n" in self.text[start : self.pos]
        if crossed and _NEXT_PROPERTY.match(self.text, self.pos):
            self.pos = start

    def _at_block(self) -> bool:
        """True, at its `{`, when the value just read names a block; the brace may stand on a
        later line."""
        start = self.pos
        self._skip_space_and_comments()
        if not self._eof() and self._peek() == "{":
            return True
        self.pos = start
        return False

    def _semicolon_value(self, key: str) -> str:
        start = self.pos
        while not self._eof():
            if self.text.startswith(";;", self.pos):
                value = self.text[start : self.pos].strip()
                self.pos += 2
                return value
            self.pos += 1
        raise self._error(f"{key} has no closing ;;", start)

    def _block(self) -> list[tuple[str, Any]]:
        opened = self.pos
        self._expect("{")
        entries = self._statements()
        if self._eof():
            raise self._error("'{' is never closed", opened)
        self.pos += 1
        return entries

    def _list(self) -> list[Any]:
        opened = self.pos
        self._expect("[")
        items: list[Any] = []
        raw = ""
        while not self._eof():
            ch = self._peek()
            if ch in {'"', "'"}:
                if raw.strip():
                    items.extend(self._split_raw_list(raw))
                    raw = ""
                items.append(self._quoted())
                continue
            if ch == "]":
                self.pos += 1
                if raw.strip():
                    items.extend(self._split_raw_list(raw))
                return items
            if ch == "#":
                self._skip_line()
                continue
            raw += ch
            self.pos += 1
        raise self._error("unterminated list", opened)

    def _quoted(self) -> str:
        quote = self._peek()
        opened = self.pos
        self.pos += 1
        chars: list[str] = []
        while not self._eof():
            ch = self._peek()
            self.pos += 1
            if ch == "\\" and not self._eof():
                chars.append(self._peek())
                self.pos += 1
                continue
            if ch == quote:
                return "".join(chars)
            chars.append(ch)
        raise self._error("unterminated string", opened)

    def _raw_value(self) -> str:
        """An unquoted value: one word, so `{ type: yesno hidden: yes }` holds two properties."""
        start = self.pos
        while not self._eof():
            ch = self._peek()
            if ch.isspace() or ch in "{}#" or self.text.startswith(";;", self.pos):
                break
            self.pos += 1
        return self.text[start : self.pos]

    def _read_key(self) -> str:
        start = self.pos
        while not self._eof():
            ch = self._peek()
            if ch == ":":
                key = self.text[start : self.pos].strip()
                if not key:
                    raise self._error("empty key", start)
                return key
            if ch in "{}\n":
                break
            self.pos += 1
        raise self._error(f"expected ':' near {self.text[start : self.pos]!r}", start)

    def _error(self, detail: str, pos: int) -> LookMLParseError:
        return LookMLParseError(self.source, detail, self.text.count("\n", 0, pos) + 1)

    def _skip_space_and_comments(self) -> None:
        while not self._eof():
            ch = self._peek()
            if ch.isspace():
                self.pos += 1
                continue
            if ch == "#":
                self._skip_line()
                continue
            if self.text.startswith("//", self.pos):
                self._skip_line()
                continue
            return

    def _skip_horizontal_space(self) -> None:
        while not self._eof() and self._peek() in " \t\r":
            self.pos += 1

    def _skip_line(self) -> None:
        while not self._eof() and self._peek() != "\n":
            self.pos += 1

    def _split_raw_list(self, raw: str) -> list[str]:
        return [item.strip() for item in raw.split(",") if item.strip()]

    def _expect(self, text: str) -> None:
        if not self.text.startswith(text, self.pos):
            raise self._error(f"expected {text!r}", self.pos)
        self.pos += len(text)

    def _peek(self) -> str:
        return self.text[self.pos]

    def _eof(self) -> bool:
        return self.pos >= len(self.text)


def parse_file(path: str | Path, repo_root: str | Path | None = None) -> ParsedFile:
    file_path = Path(path)
    source = _source_name(file_path, repo_root)
    entries = _LookMLScanner(file_path.read_text(encoding="utf-8"), source).parse()
    properties: dict[str, Any] = {}
    declarations: list[ParsedDeclaration] = []

    for key, value in entries:
        if isinstance(value, dict) and "name" in value and "body" in value:
            name = str(value["name"])
            refinement = name.startswith("+")
            body = _body_to_dict(value["body"])
            declarations.append(
                ParsedDeclaration(
                    kind=_normalize_kind(key),
                    name=name[1:] if refinement else name,
                    body=body,
                    source_file=source,
                    refinement=refinement,
                )
            )
        else:
            _merge_property(properties, key, value)

    return ParsedFile(
        path=source,
        file_type=_file_type(file_path),
        properties=properties,
        declarations=declarations,
    )


def lkml_paths(repo_path: str | Path) -> list[Path]:
    """The .lkml files the IR is built from, sorted."""
    root = Path(repo_path)
    real_root = root.resolve()
    return sorted(p for p in root.rglob("*.lkml") if _is_lkml_file(p, real_root))


def _is_lkml_file(path: Path, real_root: Path) -> bool:
    # Only LookML inside the repo is read, so a link to anything else is skipped.
    if not resolves_within(path, real_root) or path.is_dir():
        return False
    return not path.is_symlink() or path.resolve().suffix == ".lkml"


def parse_repo(repo_path: str | Path) -> list[ParsedFile]:
    """Parse every file. One that cannot be read is kept, empty, with its `error`, so the rest
    of the repo is still analysed; the resolver reports it."""
    root = Path(repo_path)
    parsed: list[ParsedFile] = []
    for path in lkml_paths(root):
        try:
            parsed.append(parse_file(path, root))
        except LookMLParseError as exc:
            parsed.append(_unread(path, root, exc.detail, exc.line))
        except UnicodeDecodeError:
            parsed.append(_unread(path, root, "not UTF-8 text", None))
        except RecursionError:
            parsed.append(_unread(path, root, "nested too deeply", None))
        except OSError as exc:
            parsed.append(_unread(path, root, f"cannot be read ({exc.strerror})", None))
    return parsed


def _unread(path: Path, root: Path, error: str, line: int | None) -> ParsedFile:
    return ParsedFile(
        path=_source_name(path, root),
        file_type=_file_type(path),
        error=error,
        error_line=line,
    )


def _body_to_dict(entries: list[tuple[str, Any]]) -> dict[str, Any]:
    body: dict[str, Any] = {}
    for key, value in entries:
        if isinstance(value, dict) and "name" in value and "body" in value:
            item = {"name": value["name"], **_body_to_dict(value["body"])}
            _merge_property(body, _normalize_kind(key), item)
        elif isinstance(value, list) and value and all(isinstance(item, tuple) for item in value):
            _merge_property(body, _normalize_kind(key), _body_to_dict(value))
        else:
            _merge_property(body, _normalize_kind(key), value)
    return body


def _merge_property(target: dict[str, Any], key: str, value: Any) -> None:
    norm = _normalize_kind(key)
    if norm in LIST_KEYS:
        existing = target.setdefault(norm, [])
        if isinstance(value, list) and norm not in FIELD_KINDS | {"join"}:
            existing.extend(value)
        else:
            existing.append(value)
        return
    if norm in target:
        existing = target[norm]
        if not isinstance(existing, list):
            target[norm] = [existing]
        target[norm].append(value)
        return
    target[norm] = value


def _normalize_kind(kind: str) -> str:
    return kind.strip().replace("-", "_")


def _is_semicolon_terminated(key: str) -> bool:
    key = _normalize_kind(key)
    return key.startswith("sql") or key in {"html", "expression", "expression_custom_filter"}


def _file_type(path: Path) -> str:
    name = path.name
    if name.endswith(".view.lkml"):
        return "view"
    if name.endswith(".model.lkml"):
        return "model"
    if name.endswith(".dashboard.lookml"):
        return "lookml_dashboard"
    return "lookml"


def _source_name(path: Path, repo_root: str | Path | None) -> str:
    if repo_root is None:
        return path.as_posix()
    try:
        return path.relative_to(Path(repo_root)).as_posix()
    except ValueError:
        return path.as_posix()
