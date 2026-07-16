"""Stage 6 — Automated QA: duration parity, per-segment overrun, stream sanity."""
import json
import sys

from .utils import (ffprobe_duration, final_video, load_manifest, paths,
                    read_json, save_manifest, sh)


def _streams(path):
    out = sh(["ffprobe", "-v", "error", "-show_entries",
              "stream=index,codec_type,codec_name", "-of", "json", str(path)])
    return json.loads(out.stdout)["streams"]


def qa(slug):
    p = paths(slug)
    man = load_manifest(slug)
    master = float(man.get("duration") or ffprobe_duration(p["original"]))
    out = final_video(slug)
    d_dub = ffprobe_duration(p["dub_track"])
    d_fin = ffprobe_duration(out)
    streams = [(s["codec_type"], s["codec_name"]) for s in _streams(out)]

    print(f"master (orig) : {master:.3f}s")
    print(f"dub_track     : {d_dub:.3f}s  (Δ {abs(d_dub - master) * 1000:.0f} ms)")
    print(f"final mp4     : {d_fin:.3f}s  (Δ {abs(d_fin - master) * 1000:.0f} ms)")
    print(f"final streams : {streams}")

    segs = sorted(read_json(p["script_en"])["segments"], key=lambda s: s["start"])
    print("\n seg  start   window  spoken   end    next    overrun")
    rows, overruns = [], []
    for k, seg in enumerate(segs):
        i = seg["id"]
        fit = p["audio"] / f"seg_{i:02d}_fit.wav"
        sd = ffprobe_duration(fit) if fit.exists() else 0.0
        start = float(seg["start"])
        end = start + sd
        nxt = float(segs[k + 1]["start"]) if k + 1 < len(segs) else master
        overrun = max(0.0, end - nxt)
        flag = "  <-- OVERRUN" if overrun > 0.05 else ""
        print(f" {i:>3}  {start:6.2f}  {nxt - start:6.2f}  {sd:6.2f}  {end:6.2f}  "
              f"{nxt:6.2f}  {overrun:6.2f}{flag}")
        rows.append({"id": i, "start": round(start, 2), "window": round(nxt - start, 2),
                     "spoken": round(sd, 2), "overrun": round(overrun, 2)})
        if overrun > 0.05:
            overruns.append(i)

    has_video = any(t == "video" for t, _ in streams)
    has_audio = any(t == "audio" for t, _ in streams)
    parity_ok = abs(d_fin - master) < 0.15
    metrics = {"master": round(master, 3), "dub_track": round(d_dub, 3),
               "final": round(d_fin, 3), "streams": streams, "overruns": overruns,
               "duration_parity_ok": parity_ok, "segments": rows}
    (p["final"] / "qa_metrics.json").write_text(json.dumps(metrics, indent=2))

    verdict = "PASS" if (parity_ok and not overruns and has_video and has_audio) else "CHECK"
    print(f"\noverruns: {overruns or 'none'} | parity: {'ok' if parity_ok else 'OFF'} "
          f"| streams: {'ok' if has_video and has_audio else 'BAD'} | => {verdict}")
    save_manifest(slug, stage="qa", qa_verdict=verdict, overruns=overruns)
    return metrics


if __name__ == "__main__":
    qa(sys.argv[1])
