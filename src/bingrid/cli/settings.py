"""JSON settings files: the ``--config`` input and the ``.settings.json`` output.

One document shape serves both directions. On READ only ``generator`` and
``options`` are consulted (every other top-level key -- ``format_version``,
``resolved``, ``constants``, ``option_docs``, ``outputs``, ``created``,
``bingrid_version`` or anything unknown -- is ignored), so a written file can be
fed straight back in. An unknown key INSIDE ``options`` is an error: a typo must
never be silently ignored.

Options are keyed by the :class:`OptionSpec` ``dest`` and hold native JSON
values (number / string / true|false / null = auto). Validation here covers
only shape and type -- the things argparse would enforce on CLI input; value
ranges stay in the ``*Config`` validators and the generator prechecks.

Every validation failure raises :class:`SettingsError`, whose message names the
file, the key and the valid keys / choices; ``app.main`` prints it as
``error: ...`` on stderr and exits 2.
"""
from __future__ import annotations

import difflib
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from .schema import BoolStyle, ConstantDoc, GeneratorSpec, OptionSpec, OptionType

FORMAT_VERSION = 1

SETTINGS_SUFFIX = ".settings.json"


class SettingsError(ValueError):
    """A config-file problem; ``str(exc)`` is the message minus ``error: ``."""


# --- reading / validation ----------------------------------------------------

def _jtype(value: Any) -> str:
    """The JSON type name of a decoded value (for error messages)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _suggest(key: str, candidates: Sequence[str]) -> str:
    hit = difflib.get_close_matches(key, list(candidates), n=1, cutoff=0.6)
    return f' (did you mean "{hit[0]}"?)' if hit else ""


def read_settings(path: str) -> dict:
    """Read ``path`` and return its top-level JSON object."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SettingsError(f"config file not found: {path}") from None
    except UnicodeDecodeError:
        raise SettingsError(f"config file {path} is not valid UTF-8") from None
    except OSError as exc:
        raise SettingsError(
            f"cannot read config file {path}: {exc.strerror}"
        ) from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SettingsError(
            f"config file {path} is not valid JSON: {exc.msg} "
            f"(line {exc.lineno}, column {exc.colno})"
        ) from None
    if not isinstance(data, dict):
        raise SettingsError(
            f"config file {path}: top level must be a JSON object, "
            f"got {_jtype(data)}"
        )
    return data


def resolve_generator(
    data: dict, path: str, subcommand: "str | None", names: Sequence[str],
) -> str:
    """The generator to run: the file's ``generator`` and/or the subcommand.

    ``generator`` absent or ``null`` counts as absent: fine with a subcommand,
    an error without one. When both are given they must match.
    """
    joined = ", ".join(names)
    gen = data.get("generator")
    if gen is None:
        if subcommand is None:
            raise SettingsError(
                f'config file {path}: no "generator" key; add "generator": one '
                f"of {joined} or give a subcommand"
            )
        return subcommand
    if not isinstance(gen, str) or gen not in names:
        shown = gen if isinstance(gen, str) else json.dumps(gen)
        suggest = _suggest(gen, names) if isinstance(gen, str) else ""
        raise SettingsError(
            f'config file {path}: unknown generator "{shown}"{suggest}; '
            f"choose one of: {joined}"
        )
    if subcommand is not None and subcommand != gen:
        raise SettingsError(
            f'config file {path} is for generator "{gen}" but the subcommand '
            f'is "{subcommand}"; drop the subcommand or use a matching file'
        )
    return gen


def _flag_key(flag: str) -> str:
    return flag.lstrip("-").replace("-", "_")


def _flag_aliases(spec: GeneratorSpec) -> "dict[str, tuple[str, str, bool]]":
    """Flag-derived key -> (dest, flag, is_negative), where it differs from dest.

    e.g. drawer ``width`` -> ``drawer_width`` (``--width``), grid
    ``no_magnets`` -> ``magnets`` (``--no-magnets``, negative), ``3mf`` ->
    ``three_mf``. Used only to make the unknown-key message actionable.
    """
    out: "dict[str, tuple[str, str, bool]]" = {}
    for opt in spec.options:
        negative_single = (
            opt.type is OptionType.BOOL and opt.bool_style is BoolStyle.NEGATIVE_OFF
        )
        flags = [(opt.flag, negative_single)]
        if opt.negative_flag:
            flags.append((opt.negative_flag, True))
        for flag, negative in flags:
            key = _flag_key(flag)
            if key != opt.dest:
                out.setdefault(key, (opt.dest, flag, negative))
    return out


def _unknown_option_hint(key: str, spec: GeneratorSpec) -> str:
    aliases = _flag_aliases(spec)
    if key in aliases:
        dest, flag, negative = aliases[key]
        hint = f' ("{key}" is the {flag} flag; the JSON key is "{dest}"'
        if negative:
            hint += f'; use "{dest}": false'
        return hint + ")"
    dests = [o.dest for o in spec.options]
    hit = difflib.get_close_matches(key, dests + list(aliases), n=1, cutoff=0.6)
    if not hit:
        return ""
    dest = aliases[hit[0]][0] if hit[0] in aliases else hit[0]
    return f' (did you mean "{dest}"?)'


_EXPECTED = {
    OptionType.INT: "an integer",
    OptionType.FLOAT: "a number",
    OptionType.STR: "a string",
    OptionType.PATH: "a path string",
    OptionType.BOOL: "true or false",
    OptionType.CHOICE: "a string",
}


def _coerce(opt: OptionSpec, value: Any, path: str) -> Any:
    """Validate one option value (null, type, finite, choice) and coerce it."""
    key = opt.dest
    expected = _EXPECTED[opt.type]
    if opt.type is OptionType.CHOICE:
        expected = "one of: " + ", ".join(opt.choices)

    def wrong(extra: str = "") -> SettingsError:
        return SettingsError(
            f'config file {path}: option "{key}" must be {expected}, got '
            f"{_jtype(value)} {json.dumps(value)}{extra}"
        )

    if value is None:
        if opt.default is None:
            return None
        raise SettingsError(
            f'config file {path}: option "{key}" cannot be null (it has no '
            f"auto value); give {expected}"
        )
    is_bool = isinstance(value, bool)
    is_number = isinstance(value, (int, float)) and not is_bool
    if opt.type is OptionType.INT:
        if not isinstance(value, int) or is_bool:
            raise wrong()
        return value
    if opt.type is OptionType.FLOAT:
        if not is_number:
            raise wrong()
        if not math.isfinite(value):
            raise SettingsError(
                f'config file {path}: option "{key}" must be a finite number'
            )
        return float(value)
    if opt.type is OptionType.BOOL:
        if not is_bool:
            raise wrong()
        return value
    # STR / PATH / CHOICE all take a JSON string.
    if not isinstance(value, str):
        extra = ""
        if is_number and opt.type in (OptionType.STR, OptionType.PATH):
            extra = f' (quote it: "{value}")'
        raise wrong(extra)
    if opt.type is OptionType.PATH:
        return Path(value)
    if opt.type is OptionType.CHOICE and value not in opt.choices:
        raise SettingsError(
            f'config file {path}: option "{key}" must be one of: '
            f'{", ".join(opt.choices)}; got "{value}"'
            f"{_suggest(value, opt.choices)}"
        )
    return value


def validate_options(data: dict, path: str, spec: GeneratorSpec) -> "dict[str, Any]":
    """Validate the file's ``options`` against ``spec``; return coerced values.

    ``options`` may be partial (missing dests keep their schema default) or
    absent (``{}``). The result is ready for ``subparser.set_defaults``.
    """
    options = data.get("options", {})
    if not isinstance(options, dict):
        raise SettingsError(
            f'config file {path}: "options" must be a JSON object, got '
            f"{_jtype(options)}"
        )
    by_dest = {o.dest: o for o in spec.options}
    out: "dict[str, Any]" = {}
    for key, value in options.items():
        opt = by_dest.get(key)
        if opt is None:
            raise SettingsError(
                f'config file {path}: unknown option "{key}" for generator '
                f'"{spec.name}"{_unknown_option_hint(key, spec)}; valid '
                f"options: {', '.join(by_dest)}"
            )
        out[key] = _coerce(opt, value, path)
    return out


# --- writing -------------------------------------------------------------------

def _jsonify(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    return value


def snapshot_options(spec: GeneratorSpec, ns: Any) -> "dict[str, Any]":
    """Every option's effective value from the namespace, in spec order."""
    return {o.dest: _jsonify(getattr(ns, o.dest, o.default)) for o in spec.options}


_TYPE_NAMES = {
    OptionType.INT: "integer",
    OptionType.FLOAT: "number",
    OptionType.STR: "string",
    OptionType.PATH: "path",
    OptionType.BOOL: "boolean",
    OptionType.CHOICE: "choice",
}

_AUTO_RE = re.compile(r"default:\s*(auto[^)]*)\)")
_GENERIC_AUTO = (
    "null = not set; the generator derives it or the feature is unused "
    "(see help)"
)
_MM_RE = re.compile(r"\bmm\b")


def _units(opt: OptionSpec) -> "str | None":
    if opt.dest.endswith("_deg") or "angle" in opt.dest:
        return "deg"
    if opt.type is OptionType.FLOAT and _MM_RE.search(opt.help):
        return "mm"
    return None


def option_doc(opt: OptionSpec) -> "dict[str, Any]":
    """The ``option_docs`` entry for one option (derived from the spec)."""
    doc: "dict[str, Any]" = {"flag": opt.flag}
    if opt.negative_flag:
        doc["negative_flag"] = opt.negative_flag
    if opt.type is OptionType.BOOL:
        doc["flag_sets"] = opt.bool_style is not BoolStyle.NEGATIVE_OFF
    doc["type"] = _TYPE_NAMES[opt.type]
    if opt.type is OptionType.CHOICE:
        doc["choices"] = list(opt.choices)
    doc["default"] = _jsonify(opt.default)
    if opt.default is None:
        match = _AUTO_RE.search(opt.help)
        doc["auto"] = match.group(1).strip() if match else _GENERIC_AUTO
    if opt.required:
        doc["required"] = True
    units = _units(opt)
    if units:
        doc["units"] = units
    if opt.prompt_when:
        doc["requires"] = {dest: value for dest, value in opt.prompt_when}
    doc["help"] = opt.help
    return doc


def option_docs(spec: GeneratorSpec) -> "dict[str, dict[str, Any]]":
    return {o.dest: option_doc(o) for o in spec.options}


def constants_doc(constants: "Sequence[ConstantDoc]") -> "dict[str, dict[str, Any]]":
    out: "dict[str, dict[str, Any]]" = {}
    for c in constants:
        entry: "dict[str, Any]" = {"value": c.value}
        if c.units is not None:
            entry["units"] = c.units
        entry["help"] = c.help
        out[c.name] = entry
    return out


def _version() -> str:
    try:
        from importlib.metadata import PackageNotFoundError, version
    except ImportError:  # pragma: no cover - Python < 3.8
        return "unknown"
    try:
        return version("bingrid")
    except PackageNotFoundError:
        return "unknown"


def build_document(
    spec: GeneratorSpec,
    snapshot: "dict[str, Any]",
    config: Any,
    ns: Any,
    paths: "Sequence[Path]",
    output_dir: Path,
    now: "datetime | None" = None,
) -> "dict[str, Any]":
    """The full settings document, keys in a fixed order."""
    created = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    return {
        "format_version": FORMAT_VERSION,
        "generator": spec.name,
        "bingrid_version": _version(),
        "created": created,
        "options": dict(snapshot),
        "resolved": spec.resolved(config, ns) if spec.resolved else {},
        "constants": constants_doc(spec.constants),
        "option_docs": option_docs(spec),
        "outputs": [
            Path(os.path.relpath(p, output_dir)).as_posix() for p in paths
        ],
    }


def dumps(doc: "dict[str, Any]") -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def write_document(doc: "dict[str, Any]", output_dir: Path, base: str) -> Path:
    """Write ``<output_dir>/<base>.settings.json`` (overwriting) and return it."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{base}{SETTINGS_SUFFIX}"
    path.write_text(dumps(doc), encoding="utf-8")
    return path


def rnd(value: Any, places: int = 3) -> "float | None":
    """Round a derived float for the ``resolved`` block (None stays null)."""
    if value is None:
        return None
    return round(float(value), places)
