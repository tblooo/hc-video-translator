"""Stage CLI for the ES->EN dubbing pipeline.

Usage (run from repo root):
  python -m pipeline.run ingest     <loom_url> [--category DIR] [--voice V] [--slug S] [--src es] [--tgt en]
  python -m pipeline.run transcribe <slug> [--model M] [--lang es]
  python -m pipeline.run segments   <slug>
  python -m pipeline.run generate   <slug> [--voice V] [--model M]
  python -m pipeline.run assemble   <slug>
  python -m pipeline.run qa         <slug>

Typical flow: ingest -> transcribe -> segments -> (fill 03_script/script_en.json)
-> generate -> assemble -> qa. The localization step (writing script_en.json) is
done by Claude for maximum quality; see .claude/commands/dub.md.
"""
import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pipeline.run")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ingest"); s.add_argument("url")
    s.add_argument("--slug"); s.add_argument("--voice")
    s.add_argument("--src"); s.add_argument("--tgt")
    s.add_argument("--category", help="destination directory; nested ok "
                   "(e.g. START_HERE/GUIDE1); else auto-derived from the title prefix")

    s = sub.add_parser("transcribe"); s.add_argument("slug")
    s.add_argument("--model"); s.add_argument("--lang")

    s = sub.add_parser("segments"); s.add_argument("slug")

    s = sub.add_parser("generate"); s.add_argument("slug")
    s.add_argument("--voice"); s.add_argument("--model")

    s = sub.add_parser("assemble"); s.add_argument("slug")
    s = sub.add_parser("qa"); s.add_argument("slug")

    args = ap.parse_args(argv)

    if args.cmd == "ingest":
        from .ingest import ingest
        slug = ingest(args.url, slug=args.slug, voice=args.voice, src=args.src,
                      tgt=args.tgt, category=args.category)
        print(slug)
    elif args.cmd == "transcribe":
        from .transcribe import transcribe
        transcribe(args.slug, model=args.model, lang=args.lang)
    elif args.cmd == "segments":
        from .segments import build_segments
        build_segments(args.slug)
    elif args.cmd == "generate":
        from .tts_generate import generate
        generate(args.slug, voice=args.voice, model=args.model)
    elif args.cmd == "assemble":
        from .assemble import assemble
        assemble(args.slug)
    elif args.cmd == "qa":
        from .qa_check import qa
        qa(args.slug)
    else:
        ap.print_help(); sys.exit(1)


if __name__ == "__main__":
    main()
