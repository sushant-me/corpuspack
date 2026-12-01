"""corpuspack command line."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .build import assemble, checksums, export, zip_dir
from .github import GitHub


def _split_repo(value: str) -> tuple[str, str]:
    if value.count("/") != 1:
        raise SystemExit("repo must be OWNER/NAME")
    return tuple(value.split("/", 1))  # type: ignore[return-value]


def cmd_build(args: argparse.Namespace) -> int:
    owner, name = _split_repo(args.repo)
    worktree = os.path.abspath(args.worktree)
    if not os.path.isdir(os.path.join(worktree, ".git")):
        raise SystemExit(f"{worktree} is not a git repository")
    out = os.path.abspath(args.out)
    if os.path.exists(out) and os.listdir(out) and not args.force:
        raise SystemExit(f"{out} is not empty; pass --force to overwrite")
    entry = export(owner, name, worktree, out, gh=GitHub(), gitleaks=args.gitleaks,
                   owner_login=owner)
    digest = checksums(out)
    print(f"{name}: {entry['prs_total']} PRs ({entry['prs_merged']} merged), "
          f"{entry['review_threads']} review thread(s), "
          f"{entry['source_files']} source files, {entry['binary_files_excluded']} excluded")
    print(f"bundle: {out}")
    print(f"checksums: {digest}")
    if args.zip:
        dest = f"{out}.zip"
        print(f"archive: {dest} sha256={zip_dir(out, dest)}")
    if entry["secret_findings"]:
        print(f"WARNING: {entry['secret_findings']} secret finding(s) — see secret-scan.txt",
              file=sys.stderr)
    return 0


def cmd_bundle(args: argparse.Namespace) -> int:
    out = os.path.abspath(args.out)
    totals = assemble([os.path.abspath(b) for b in args.bundles], out, name=args.name)
    checksums(out)
    print(f"{totals['repositories']} repositories: {totals['prs_total']} PRs "
          f"({totals['prs_merged']} merged), {totals['review_threads']} review thread(s), "
          f"{totals['secret_findings']} secret finding(s), {totals['pii_matches']} PII match(es)")
    print(f"bundle: {out}")
    if args.zip:
        dest = f"{out}.zip"
        print(f"archive: {dest} sha256={zip_dir(out, dest)}")
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    from .build import scan_secrets
    findings = scan_secrets(os.path.abspath(args.worktree), args.report, args.gitleaks)
    print(f"{len(findings)} finding(s); report at {args.report}")
    return 1 if findings else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="corpuspack",
                                description="Export a repository as a verifiable dataset bundle.")
    p.add_argument("--version", action="version", version=f"corpuspack {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="export one repository")
    b.add_argument("repo", help="OWNER/NAME")
    b.add_argument("--worktree", required=True, help="local clone of the repository")
    b.add_argument("--out", required=True, help="output directory (one bundle)")
    b.add_argument("--zip", action="store_true", help="also write <out>.zip")
    b.add_argument("--force", action="store_true", help="allow a non-empty output directory")
    b.add_argument("--gitleaks", default="gitleaks", help="gitleaks binary")
    b.set_defaults(func=cmd_build)

    a = sub.add_parser("bundle", help="combine exported bundles into one deliverable")
    a.add_argument("bundles", nargs="+", help="bundle directories produced by `build`")
    a.add_argument("--out", required=True)
    a.add_argument("--name", default="corpus")
    a.add_argument("--zip", action="store_true")
    a.set_defaults(func=cmd_bundle)

    s = sub.add_parser("scan", help="secret-scan one worktree")
    s.add_argument("--worktree", required=True)
    s.add_argument("--report", default="gitleaks.json")
    s.add_argument("--gitleaks", default="gitleaks")
    s.set_defaults(func=cmd_scan)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
