"""Dispatcher / entry point for the unified ``bingrid`` command.

``main(argv)`` resolves argv, populates the registry (by importing
``cli.generators``), builds the top parser from the registry, and routes to one
of four invocation modes via a raw-argv pre-scan (so "user passed nothing" is
distinguishable from "user passed values equal to defaults"):

1. subcommand + options  -> non-interactive run
2. no subcommand         -> interactive item menu, else error (no sensible default)
3. subcommand, no options -> interactive walkthrough, else schema defaults
4. subcommand + options  -> same as mode 1

Module scope imports ONLY schema/registry/argparse_builder/prompter — NOT
``cli.generators`` — so importing this module (or ``bingrid.cli``) exposes
``main`` without registering any generator.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import NamedTuple, Sequence

from ..exporter import ModelExporter
from . import argparse_builder, settings
from .registry import REGISTRY
from .schema import BoolStyle, GeneratorSpec, OptionSpec, OptionType

_SCALAR_ARGPARSE_TYPE = {
    OptionType.INT: int,
    OptionType.FLOAT: float,
    OptionType.STR: str,
    OptionType.PATH: Path,
}


def _build_top_parser() -> argparse.ArgumentParser:
    # --no-input / --config / --no-settings-json are defined ONCE on a shared
    # add_help=False parent attached to both the top parser and every
    # subparser, so each token is accepted in either position. Their parsed
    # values are never consulted for control flow (a subparser's copy resets
    # the top-level value); the raw-argv pre-scan (_scan_globals) is the
    # source of truth.
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument(
        "--no-input", dest="no_input", action="store_true", default=False,
        help="never prompt; use defaults / fail cleanly (for non-TTY/CI)",
    )
    parent.add_argument(
        "--config", dest="config", metavar="FILE.json", default=None,
        help="read every option from a JSON settings file (CLI flags still win)",
    )
    parent.add_argument(
        "--no-settings-json", dest="no_settings_json", action="store_true",
        default=False,
        help="do not write <name>.settings.json next to the outputs",
    )

    parser = argparse.ArgumentParser(
        prog="bingrid",
        description="Generate parametric Gridfinity models.",
        parents=[parent],
    )
    subparsers = parser.add_subparsers(dest="item")
    subs: "dict[str, argparse.ArgumentParser]" = {}
    for spec in REGISTRY.specs():
        # The shared parent re-defines the global flags on each subparser so
        # `bingrid bin --no-input` also parses.
        subs[spec.name] = argparse_builder.add_subparser(
            subparsers, spec, parents=[parent]
        )
    # Read only by main's --config branch (set_defaults on the subparser).
    parser._bingrid_subparsers = subs
    return parser


def _add_suppressed_option(sub: argparse.ArgumentParser, opt: OptionSpec) -> None:
    """Add ``opt`` to a sentinel parser with ``default=argparse.SUPPRESS``.

    Mirrors the four argument shapes of ``argparse_builder._add_option``
    (scalar ``type=``, CHOICE ``choices=``, and the three BOOL styles) but
    forces ``default=argparse.SUPPRESS`` on every argument so a dest lands in
    the parsed namespace ONLY when the user actually passed its flag. This is
    the explicit-vs-default detector: the real builder bakes concrete defaults
    (so it cannot tell "typed the default" from "unset"), and it is load-bearing
    and shared by every option, so rather than thread SUPPRESS through it we
    duplicate the small construction here against a throwaway parser. For a PAIR
    bool, BOTH the positive (store_true) and negative (store_false) flags map to
    the same dest with SUPPRESS and NO set_defaults, so passing either member
    (e.g. --stacking-lip or --no-stacking-lip) counts as explicit.
    """
    dest = opt.dest
    if opt.type in _SCALAR_ARGPARSE_TYPE:
        sub.add_argument(
            opt.flag, dest=dest, type=_SCALAR_ARGPARSE_TYPE[opt.type],
            default=argparse.SUPPRESS, help=argparse.SUPPRESS,
        )
        return
    if opt.type is OptionType.CHOICE:
        sub.add_argument(
            opt.flag, dest=dest, type=str, choices=list(opt.choices),
            default=argparse.SUPPRESS, help=argparse.SUPPRESS,
        )
        return
    if opt.type is OptionType.BOOL:
        if opt.bool_style is BoolStyle.POSITIVE_ON:
            sub.add_argument(
                opt.flag, dest=dest, action="store_true",
                default=argparse.SUPPRESS, help=argparse.SUPPRESS,
            )
        elif opt.bool_style is BoolStyle.NEGATIVE_OFF:
            sub.add_argument(
                opt.flag, dest=dest, action="store_false",
                default=argparse.SUPPRESS, help=argparse.SUPPRESS,
            )
        else:  # BoolStyle.PAIR -- no set_defaults, so dest appears iff passed
            sub.add_argument(
                opt.flag, dest=dest, action="store_true",
                default=argparse.SUPPRESS, help=argparse.SUPPRESS,
            )
            sub.add_argument(
                opt.negative_flag, dest=dest, action="store_false",
                default=argparse.SUPPRESS, help=argparse.SUPPRESS,
            )
        return


def _explicit_dests(argv: Sequence[str]) -> "set[str]":
    """The set of option dests the user passed explicitly in ``argv``.

    Builds a throwaway parser that mirrors the registry's subparsers but whose
    every argument defaults to ``argparse.SUPPRESS`` (see
    ``_add_suppressed_option``), parses the SAME argv against it, and returns
    the dests present in the result -- i.e. the flags the user actually typed.
    This feeds ``holder.apply_slim_preset`` so ``--slim`` lowers only the
    defaults the user left untouched. Kept beside ``_build_top_parser`` for
    symmetry; it NEVER changes the real parser's emitted arguments.
    """
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument(
        "--no-input", dest="no_input", action="store_true",
        default=argparse.SUPPRESS, help=argparse.SUPPRESS,
    )
    # The global flags must exist here too, or `--config f.json can ...` makes
    # the throwaway top parser take `f.json` as the subcommand.
    parent.add_argument(
        "--config", dest="config", default=argparse.SUPPRESS,
        help=argparse.SUPPRESS,
    )
    parent.add_argument(
        "--no-settings-json", dest="no_settings_json", action="store_true",
        default=argparse.SUPPRESS, help=argparse.SUPPRESS,
    )
    parser = argparse.ArgumentParser(prog="bingrid", parents=[parent])
    subparsers = parser.add_subparsers(dest="item")
    for spec in REGISTRY.specs():
        sub = subparsers.add_parser(spec.name, parents=[parent])
        for opt in spec.options:
            _add_suppressed_option(sub, opt)
    ns, _ = parser.parse_known_args(list(argv))
    return set(vars(ns)) - _GLOBAL_DESTS


_GLOBAL_DESTS = frozenset({"item", "no_input", "config", "no_settings_json"})


class _Globals(NamedTuple):
    """The shared-parent flags, read from the raw argv (see _scan_globals)."""

    no_input: bool
    no_settings_json: bool
    config_path: "str | None"
    skip: "frozenset[int]"


def _value_flags(parser: argparse.ArgumentParser) -> "frozenset[str]":
    """Every subparser option string that consumes the next token as a value."""
    flags = set()
    for sub in parser._bingrid_subparsers.values():
        for flag, action in sub._option_string_actions.items():
            if action.nargs != 0 and flag.startswith("--"):
                flags.add(flag)
    return frozenset(flags)


def _scan_globals(parser: argparse.ArgumentParser, argv: Sequence[str]) -> _Globals:
    """Pre-scan the raw argv for the shared-parent flags.

    ``skip`` holds the indices of the global-flag tokens (and the ``--config``
    value) plus the value token of every other value-taking option, so
    ``_find_subcommand_index`` never mistakes a value (a config file named
    ``can``, or ``--name bin``) for the subcommand. The last ``--config`` wins,
    as in argparse; a ``--config`` with no value is handed to argparse for its
    standard "expected one argument" error (exit 2).
    """
    value_flags = _value_flags(parser)
    no_input = no_settings_json = False
    config_path = None
    skip: "set[int]" = set()
    i = 0
    while i < len(argv):
        token = argv[i]
        if token == "--config":
            if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                parser.parse_args(argv)  # exits 2: expected one argument
            config_path = argv[i + 1]
            skip.update((i, i + 1))
            i += 2
            continue
        if token.startswith("--config="):
            config_path = token.split("=", 1)[1]
            skip.add(i)
        elif token == "--no-input":
            no_input = True
            skip.add(i)
        elif token == "--no-settings-json":
            no_settings_json = True
            skip.add(i)
        elif token in value_flags and i + 1 < len(argv):
            skip.add(i + 1)
            i += 2
            continue
        i += 1
    return _Globals(no_input, no_settings_json, config_path, frozenset(skip))


def _find_subcommand_index(
    argv: Sequence[str], names: Sequence[str], skip: "frozenset[int]" = frozenset(),
) -> int:
    """Index of the first non-dash token that is a registered name, else -1.

    Indices in ``skip`` (global flags and option values) are never taken.
    """
    for i, token in enumerate(argv):
        if i in skip:
            continue
        if not token.startswith("-") and token in names:
            return i
    return -1


def _run_tail(
    spec: GeneratorSpec, ns: argparse.Namespace,
    explicit_dests: "set[str] | None" = None,
    write_settings: bool = True,
) -> int:
    """slim preset -> precheck -> build_config -> build_and_export ->
    settings file -> summary.

    ``explicit_dests`` names the flags the user typed (for the interactive
    walkthrough: the slim dests the user answered over the shown slim default,
    recorded by ``prompter.walk_options``; ``None`` for the bare-subcommand
    reparse, which carries no explicit set); it gates ``holder.apply_slim_preset`` so ``--slim`` lowers
    only the four thickness / lip defaults the user left untouched. The preset
    runs on the namespace BEFORE ``build_config`` reads it, so both the holder
    and the battery generators inherit it (battery's ``build_config`` delegates
    to holder's resolution path).

    The options snapshot for ``<base>.settings.json`` is taken right after the
    slim preset and BEFORE ``build_config``: battery / can ``build_config``
    write resolved values (preset dims, auto proud...) back onto the
    namespace, which must not leak into ``options`` (they belong in
    ``resolved``). ``write_settings=False`` (``--no-settings-json``) skips the
    file. A failure to write it keeps the model files and exits 1.
    """
    from .generators import holder

    holder.apply_slim_preset(
        ns, explicit_dests if explicit_dests is not None else set()
    )
    snapshot = settings.snapshot_options(spec, ns)
    if spec.precheck is not None:
        message = spec.precheck(ns)
        if message is not None:
            print(f"error: {message}")
            return 2
    try:
        config = spec.build_config(ns)
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    exporter = ModelExporter(ns.output_dir)
    paths = spec.build_and_export(config, ns, exporter)
    if write_settings:
        base = (
            spec.base_name(config, ns, exporter) if spec.base_name else spec.name
        )
        doc = settings.build_document(
            spec, snapshot, config, ns, paths, exporter.output_dir
        )
        try:
            paths = list(paths) + [
                settings.write_document(doc, exporter.output_dir, base)
            ]
        except OSError as exc:
            print(spec.summary(config, paths))
            target = exporter.output_dir / (base + settings.SETTINGS_SUFFIX)
            print(
                f"error: could not write settings file {target}: {exc.strerror}",
                file=sys.stderr,
            )
            return 1
    print(spec.summary(config, paths))
    return 0


def _run_config(
    parser: argparse.ArgumentParser, argv: "list[str]", g: _Globals,
    subcommand_index: int,
) -> int:
    """``--config FILE``: load + validate, inject as subparser defaults, run.

    Precedence is CLI flag > config file > schema default: the validated
    options become the subparser's defaults (``set_defaults`` updates every
    action sharing the dest, so PAIR / NEGATIVE_OFF / POSITIVE_ON booleans all
    behave), and any flag typed on the command line still overwrites them.
    Always non-interactive. Every dest present in the file counts as explicit
    for the --slim preset, so a saved slim file replays exactly.
    """
    i = subcommand_index
    path = g.config_path
    try:
        data = settings.read_settings(path)
        name = settings.resolve_generator(
            data, path, argv[i] if i >= 0 else None, REGISTRY.names()
        )
        spec = REGISTRY.get(name)
        options = settings.validate_options(data, path, spec)
    except settings.SettingsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    parser._bingrid_subparsers[spec.name].set_defaults(**options)
    # With no subcommand, prepend it so trailing override flags parse in the
    # generator's subparser.
    parse_argv = list(argv) if i >= 0 else [spec.name, *argv]
    ns = parser.parse_args(parse_argv)
    return _run_tail(
        spec, ns, _explicit_dests(parse_argv) | set(options),
        write_settings=not g.no_settings_json,
    )


# Global flags that never count as "options" when choosing the mode.
_GLOBAL_FLAGS = frozenset({"--no-input", "--no-settings-json"})


def main(argv: "Sequence[str] | None" = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    argv = list(argv)

    # Populate the registry (import-time side effect of cli.generators).
    from . import generators  # noqa: F401

    parser = _build_top_parser()
    names = REGISTRY.names()

    # Pre-scan the raw argv to decide the mode BEFORE parse_args fills defaults.
    g = _scan_globals(parser, argv)
    interactive = sys.stdin.isatty() and sys.stdout.isatty() and not g.no_input
    write = not g.no_settings_json

    i = _find_subcommand_index(argv, names, g.skip)

    if g.config_path is not None:
        # --config: always non-interactive, with or without a subcommand.
        return _run_config(parser, argv, g, i)

    if i < 0:
        # No subcommand token. Any top-level option other than the global
        # flags (e.g. -h/--help, or an unknown flag) is handed to argparse so
        # it can print help or its standard usage error.
        leftover = [t for t in argv if t not in _GLOBAL_FLAGS]
        if leftover:
            parser.parse_args(argv)  # -h exits; unknown flag -> usage error, exit 2
            # A bare positional that is not a registered name reaches here only
            # if argparse accepted it; fall through to the no-item error.
        # Mode 2: no subcommand.
        if interactive:
            from . import prompter

            name = prompter.select_item(REGISTRY.specs())
            spec = REGISTRY.get(name)
            ns = prompter.walk_options(spec)
            return _run_tail(spec, ns, ns._slim_explicit_dests, write_settings=write)
        print(
            f"error: no item given; choose one of: {', '.join(names)}",
            file=sys.stderr,
        )
        return 2

    # A subcommand was found; everything after it (minus the global flags) decides
    # Mode 3 vs Mode 1/4.
    rest = [t for t in argv[i + 1:] if t not in _GLOBAL_FLAGS]
    spec = REGISTRY.get(argv[i])

    if not rest:
        # Mode 3: subcommand, no options.
        if interactive:
            from . import prompter

            ns = prompter.walk_options(spec)
            return _run_tail(spec, ns, ns._slim_explicit_dests, write_settings=write)
        ns = parser.parse_args([spec.name])
        return _run_tail(spec, ns, write_settings=write)

    # Mode 1/4: subcommand + options; non-interactive regardless of TTY. The
    # explicit-dest set is computed from the SAME argv so --slim lowers only the
    # defaults the user did not type (see _explicit_dests / apply_slim_preset).
    ns = parser.parse_args(argv)
    return _run_tail(spec, ns, _explicit_dests(argv), write_settings=write)
