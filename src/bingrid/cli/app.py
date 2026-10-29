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
from typing import Sequence

from ..exporter import ModelExporter
from . import argparse_builder
from .registry import REGISTRY
from .schema import BoolStyle, GeneratorSpec, OptionSpec, OptionType

_SCALAR_ARGPARSE_TYPE = {
    OptionType.INT: int,
    OptionType.FLOAT: float,
    OptionType.STR: str,
    OptionType.PATH: Path,
}


def _build_top_parser() -> argparse.ArgumentParser:
    # --no-input is defined ONCE on a shared add_help=False parent attached to
    # both the top parser and every subparser, so the token is accepted in
    # either position. Its parsed value is never consulted for control flow.
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument(
        "--no-input", dest="no_input", action="store_true", default=False,
        help="never prompt; use defaults / fail cleanly (for non-TTY/CI)",
    )

    parser = argparse.ArgumentParser(
        prog="bingrid",
        description="Generate parametric Gridfinity models.",
        parents=[parent],
    )
    subparsers = parser.add_subparsers(dest="item")
    for spec in REGISTRY.specs():
        # The shared parent re-defines --no-input on each subparser so
        # `bingrid bin --no-input` also parses.
        argparse_builder.add_subparser(subparsers, spec, parents=[parent])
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
    parser = argparse.ArgumentParser(prog="bingrid", parents=[parent])
    subparsers = parser.add_subparsers(dest="item")
    for spec in REGISTRY.specs():
        sub = subparsers.add_parser(spec.name, parents=[parent])
        for opt in spec.options:
            _add_suppressed_option(sub, opt)
    ns, _ = parser.parse_known_args(list(argv))
    return set(vars(ns))


def _find_subcommand_index(argv: Sequence[str], names: Sequence[str]) -> int:
    """Index of the first non-dash token that is a registered name, else -1."""
    for i, token in enumerate(argv):
        if not token.startswith("-") and token in names:
            return i
    return -1


def _run_tail(
    spec: GeneratorSpec, ns: argparse.Namespace,
    explicit_dests: "set[str] | None" = None,
) -> int:
    """slim preset -> precheck -> build_config -> build_and_export -> summary.

    ``explicit_dests`` names the flags the user typed (for the interactive
    walkthrough: the slim dests the user answered over the shown slim default,
    recorded by ``prompter.walk_options``; ``None`` for the bare-subcommand
    reparse, which carries no explicit set); it gates ``holder.apply_slim_preset`` so ``--slim`` lowers
    only the four thickness / lip defaults the user left untouched. The preset
    runs on the namespace BEFORE ``build_config`` reads it, so both the holder
    and the battery generators inherit it (battery's ``build_config`` delegates
    to holder's resolution path).
    """
    from .generators import holder

    holder.apply_slim_preset(
        ns, explicit_dests if explicit_dests is not None else set()
    )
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
    paths = spec.build_and_export(config, ns, ModelExporter(ns.output_dir))
    print(spec.summary(config, paths))
    return 0


def main(argv: "Sequence[str] | None" = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    argv = list(argv)

    # Populate the registry (import-time side effect of cli.generators).
    from . import generators  # noqa: F401

    parser = _build_top_parser()
    names = REGISTRY.names()

    # Pre-scan the raw argv to decide the mode BEFORE parse_args fills defaults.
    no_input = "--no-input" in argv
    interactive = sys.stdin.isatty() and sys.stdout.isatty() and not no_input

    i = _find_subcommand_index(argv, names)

    if i < 0:
        # No subcommand token. Any top-level option other than --no-input
        # (e.g. -h/--help, or an unknown flag) is handed to argparse so it can
        # print help or its standard usage error.
        leftover = [t for t in argv if t != "--no-input"]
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
            return _run_tail(spec, ns, ns._slim_explicit_dests)
        print(
            f"error: no item given; choose one of: {', '.join(names)}",
            file=sys.stderr,
        )
        return 2

    # A subcommand was found; everything after it (minus --no-input) decides
    # Mode 3 vs Mode 1/4.
    rest = [t for t in argv[i + 1:] if t != "--no-input"]
    spec = REGISTRY.get(argv[i])

    if not rest:
        # Mode 3: subcommand, no options.
        if interactive:
            from . import prompter

            ns = prompter.walk_options(spec)
            return _run_tail(spec, ns, ns._slim_explicit_dests)
        ns = parser.parse_args([spec.name])
        return _run_tail(spec, ns)

    # Mode 1/4: subcommand + options; non-interactive regardless of TTY. The
    # explicit-dest set is computed from the SAME argv so --slim lowers only the
    # defaults the user did not type (see _explicit_dests / apply_slim_preset).
    ns = parser.parse_args(argv)
    return _run_tail(spec, ns, _explicit_dests(argv))
