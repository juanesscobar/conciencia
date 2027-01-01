"""Assemble conciencia-cli-demo.mp4 from the recorded terminal + UI footage.

Timeline: intro card -> live CLI session (typed commands, real output) ->
Mission Control /missions cut (CLI-created mission visible) -> outro card.
Captions are English overlays with timings taken from marks-cli.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_media import (  # noqa: E402
    ART, RAW, ASSETS, W, H, GREEN, CYAN, LIGHT, MUTED, font, card, caption, probe_duration, INTRO, OUTRO_DEMO,
)

CLI_INTRO = [
    {"text": "// AI LOUNGE LAUNCH  ·  2026  ·  DEVELOPER CLI", "size": 26, "color": GREEN, "y": 300},
    {"text": "CONCIENCIA", "size": 168, "color": GREEN, "y": 470, "glow": True, "glow_color": (0, 255, 65, 120)},
    {"text": "The Control Plane for AI Agents", "size": 58, "color": LIGHT, "y": 620},
    {"text": "conciencia  —  developer CLI", "size": 40, "color": CYAN, "y": 710},
    {"text": "conciencia.software  ·  ai.conciencia.software", "size": 26, "color": MUTED, "y": 860},
]


def build(out_name="conciencia-cli-demo.mp4", intro_dur=4.0, outro_dur=11.0):
    meta = json.load(open(os.path.join(RAW, "marks-cli.json")))
    term = os.path.join(RAW, "footage-cli-terminal.webm")
    ui = os.path.join(RAW, "footage-cli-ui.webm")
    d_term = probe_duration(term)
    d_ui = probe_duration(ui)
    print(f"terminal {d_term:.2f}s  ui {d_ui:.2f}s")

    # caption windows relative to the start of the combined footage
    m = {x["label"]: x["t"] for x in meta["terminal"]["marks"]}
    caps = [
        (0.0, m["cmd:conciencia"], "Conciencia CLI — the control plane from your terminal"),
        (m["cmd:conciencia"], m["cmd:conciencia mission list"], "Workspace overview: context, projects, AI workforce, active work"),
        (m["cmd:conciencia mission list"], m["cmd:conciencia mission create"], "Mission registry — the same data the web control plane uses"),
        (m["cmd:conciencia mission create"], m["cmd:conciencia approvals"], "Create a mission from the terminal: name, objective, type"),
        (m["cmd:conciencia approvals"], m["cmd:conciencia economics summary"], "Human approval queue with the exact next command"),
        (m["cmd:conciencia economics summary"], m["cmd:conciencia runtime list"], "Economics: cost, tokens and outcomes per mission and run"),
        (m["cmd:conciencia runtime list"], d_term, "Runtime readiness and execution permissions"),
        (d_term, d_term + d_ui, "The CLI-created mission is live in Mission Control"),
    ]

    intro = card(os.path.join(ASSETS, "intro-cli.png"), CLI_INTRO)
    outro = card(os.path.join(ASSETS, "outro-cli.png"), OUTRO_DEMO)
    cap_files = []
    for i, (_, _, text) in enumerate(caps):
        cap_files.append(caption(os.path.join(ASSETS, f"cap-cli-{i}.png"), text))

    inputs = [
        "-loop", "1", "-framerate", "25", "-t", f"{intro_dur}", "-i", intro,
        "-i", term,
        "-i", ui,
        "-loop", "1", "-framerate", "25", "-t", f"{outro_dur}", "-i", outro,
    ]
    for cf in cap_files:
        inputs += ["-i", cf]

    cap0 = 4
    chains = [
        f"[1:v]fps=25,scale=1920:1080:flags=lanczos,setsar=1,format=yuv420p,"
        f"fade=t=in:st=0:d=0.4,fade=t=out:st={max(d_term - 0.35, 0):.2f}:d=0.35[t1]",
        f"[2:v]fps=25,scale=1920:1080:flags=lanczos,setsar=1,format=yuv420p,"
        f"fade=t=in:st=0:d=0.4,fade=t=out:st={max(d_ui - 0.4, 0):.2f}:d=0.4[u1]",
        "[t1][u1]concat=n=2:v=1:a=0[f0]",
    ]
    prev = "f0"
    for i, (a, b, _) in enumerate(caps):
        nxt = f"f{i + 1}"
        chains.append(f"[{prev}][{cap0 + i}:v]overlay=0:0:enable='between(t,{a},{b})'[{nxt}]")
        prev = nxt
    chains.append(f"[0:v]fps=25,scale=1920:1080,setsar=1,format=yuv420p,fade=t=in:st=0:d=0.5[v0]")
    chains.append(f"[3:v]fps=25,scale=1920:1080,setsar=1,format=yuv420p,fade=t=in:st=0:d=0.5[v2]")
    chains.append(f"[v0][{prev}][v2]concat=n=3:v=1:a=0[v]")

    total = intro_dur + d_term + d_ui + outro_dur
    out_path = os.path.join(ART, out_name)
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
        "-filter_complex", ";".join(chains),
        "-map", "[v]", "-map", f"{cap0 + len(caps)}:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "25",
        "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
        out_path,
    ]
    print(f"total {total:.1f}s -> {out_path}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-4000:])
        raise SystemExit(r.returncode)
    print("done", out_path)


if __name__ == "__main__":
    build()
