"""Build conciencia-unified-product-demo.mp4 (80-100s): Mission Control + CLI."""
from __future__ import annotations
import os, subprocess, sys
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from build_media import (ART, RAW, ASSETS, W, H, GREEN, CYAN, LIGHT, MUTED, font, card, caption, probe_duration, INTRO)

CLI_FINAL = [
    {"text": "CONCIENCIA", "size": 132, "color": GREEN, "y": 300, "glow": True, "glow_color": (0, 255, 65, 120)},
    {"text": "AI Agent Control Plane & Developer CLI.", "size": 54, "color": LIGHT, "y": 455},
    {"text": "One control plane. Multiple agents. Full operational visibility.", "size": 34, "color": CYAN, "y": 545},
    {"text": "https://conciencia.software", "size": 46, "color": GREEN, "y": 700},
    {"text": "Become a beta tester: https://conciencia.software", "size": 28, "color": MUTED, "y": 790},
]


def label_png(path, text):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(22)
    b = d.textbbox((0, 0), text, font=f)
    bw, bh = b[2] - b[0] + 36, b[3] - b[1] + 22
    x0, y0 = W - bw - 26, 22
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=10, fill=(5, 8, 14, 190), outline=(0, 255, 65, 150), width=2)
    d.text((x0 + bw // 2, y0 + bh // 2 + 1), text, font=f, fill=(255, 210, 80, 255), anchor="mm")
    img.save(path)
    return path


def build():
    demo = os.path.join(RAW, "footage-demo.webm")
    term = os.path.join(RAW, "footage-cli-terminal.webm")
    ui = os.path.join(RAW, "footage-cli-ui.webm")
    d_demo, d_term, d_ui = probe_duration(demo), probe_duration(term), probe_duration(ui)

    intro_dur, outro_dur = 4.0, 10.0
    s1 = 11.8   # dashboard slice of demo (4.2 -> 16.0)
    s4 = 19.0   # governance -> audit -> costs slice (41.0 -> 60.0)
    segs = [(demo, 4.2, s1), (term, 0, d_term), (ui, 0, d_ui), (demo, 41.0, min(41.0 + s4, d_demo))]
    offs, t = [], 0.0
    for _, a, b in segs:
        offs.append(t)
        t += (b - a)
    f_total = t

    # English captions (footage-relative)
    tr0 = offs[1]  # terminal start
    marks = [(1.99, "Conciencia CLI — the control plane from the terminal"),
             (8.52, "Workspace overview: context, projects, AI workforce, active work"),
             (14.3, "Mission registry — the same data the web control plane uses"),
             (23.55, "Create a mission from the terminal: name, objective, type"),
             (29.21, "Human approval queue with the exact next command"),
             (34.95, "Economics: cost, tokens and outcomes per mission"),
             (40.13, "Runtime readiness and execution permissions")]
    caps = [(0.0, tr0, "Mission Control: missions, agents, approvals and costs in one place")]
    for i, (m, txt) in enumerate(marks):
        a = tr0 + m
        b = tr0 + (marks[i + 1][0] if i + 1 < len(marks) else d_term)
        caps.append((a, b, txt))
    caps.append((offs[2], offs[3], "The mission created from the CLI is live in Mission Control"))
    caps.append((offs[3], offs[3] + 8.0, "Human approval gates — human-in-the-loop by design"))
    caps.append((offs[3] + 8.0, f_total, "Audit trail and cost visibility"))

    intro = card(os.path.join(ASSETS, "intro-unified.png"), INTRO)
    outro = card(os.path.join(ASSETS, "outro-unified.png"), CLI_FINAL)
    label = label_png(os.path.join(ASSETS, "label-synthetic.png"), "SYNTHETIC DEMONSTRATION DATA")
    cap_files = [caption(os.path.join(ASSETS, f"cap-unified-{i}.png"), c[2]) for i, c in enumerate(caps)]

    inputs = ["-loop", "1", "-framerate", "25", "-t", f"{intro_dur}", "-i", intro]
    seg_idx = []
    for (src, a, b) in segs:
        inputs += ["-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", src]
        seg_idx.append(len(seg_idx) + 1)
    inputs += ["-loop", "1", "-framerate", "25", "-t", f"{outro_dur}", "-i", outro]
    outro_idx = len(seg_idx) + 1
    first_cap = outro_idx + 1
    for cf in cap_files:
        inputs += ["-i", cf]
    label_idx = first_cap + len(cap_files)
    inputs += ["-i", label]

    chains, prev = [], None
    for k, i in enumerate(seg_idx):
        n = f"s{k}"
        dur = segs[k][2] - segs[k][1]
        chains.append(f"[{i}:v]fps=25,scale=1920:1080:flags=lanczos,setsar=1,format=yuv420p,"
                      f"trim=duration={dur:.2f},setpts=PTS-STARTPTS[{n}]")
    chains.append("".join(f"[s{k}]" for k in range(len(seg_idx))) + f"concat=n={len(seg_idx)}:v=1:a=0[f0]")
    prev = "f0"
    for i, (a, b, _) in enumerate(caps):
        nxt = f"c{i}"
        chains.append(f"[{prev}][{first_cap + i}:v]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[{nxt}]")
        prev = nxt
    chains.append(f"[{prev}][{label_idx}:v]overlay=0:0[lbl]")
    chains.append("[0:v]fps=25,scale=1920:1080,setsar=1,format=yuv420p,fade=t=in:st=0:d=0.5[v0]")
    chains.append(f"[{outro_idx}:v]fps=25,scale=1920:1080,setsar=1,format=yuv420p,fade=t=in:st=0:d=0.5[vz]")
    chains.append("[v0][lbl][vz]concat=n=3:v=1:a=0[v]")

    total = intro_dur + f_total + outro_dur
    out = os.path.join(ART, "conciencia-unified-product-demo.mp4")
    cmd = ["ffmpeg", "-y", *inputs,
           "-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
           "-filter_complex", ";".join(chains), "-map", "[v]", "-map", f"{label_idx + 1}:a",
           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "25",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out]
    print(f"total {total:.1f}s -> {out}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-3000:]); sys.exit(r.returncode)
    print("done", out)


if __name__ == "__main__":
    build()
