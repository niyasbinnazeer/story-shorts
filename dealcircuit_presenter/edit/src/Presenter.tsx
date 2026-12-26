import { loadFont } from "@remotion/fonts";
import { Audio } from "@remotion/media";
import React from "react";
import {
  AbsoluteFill,
  Easing,
  Img,
  interpolate,
  OffthreadVideo,
  random,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

loadFont({ family: "Inter Tight", url: staticFile("InterTight.ttf"), weight: "100 900" });
loadFont({ family: "Instrument Serif", url: staticFile("InstrumentSerif-Italic.ttf"), style: "italic", weight: "400" });
loadFont({ family: "JetBrains Mono", url: staticFile("JetBrainsMono.ttf"), weight: "100 800" });
const SANS = "'Inter Tight', sans-serif";
const SERIF = "'Instrument Serif', serif";
const MONO = "'JetBrains Mono', monospace";

const FPS = 30;
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.bezier(0.22, 1, 0.36, 1);
const soft = Easing.bezier(0.65, 0, 0.35, 1);
const INK = "#F4F1EA";
const AMBER = "#F5B544";

type Seg = {
  id: string;
  kind: "video" | "insert";
  src?: string;
  len: number; // seconds on screen
  voice: string;
  voiceLen: number;
  text: string;
  stat?: string;
  unit?: string;
  serif?: string;
  label?: string;
};

// Shot list (seconds); voice starts 0.15 s into each shot
export const SEGS: Seg[] = [
  { id: "s1", kind: "video", src: "s1_talk.mp4", len: 6.0, voice: "s1.wav", voiceLen: 5.72,
    text: "These are boAt's Airdopes 141, and boAt says they last forty-two hours." },
  { id: "s2", kind: "insert", len: 3.8, voice: "s2.wav", voiceLen: 3.31,
    text: "boAt rates them at up to forty-two hours with the case.",
    stat: "42", unit: "HRS", serif: "with the case", label: "BOAT · AIRDOPES 141" },
  { id: "s3", kind: "video", src: "s3_wan.mp4", len: 3.8, voice: "s3.wav", voiceLen: 3.3,
    text: "Five minutes of charging gives seventy-five minutes." },
  { id: "s4", kind: "insert", len: 3.55, voice: "s4.wav", voiceLen: 3.03,
    text: "They're IPX4 rated, so a sweaty run is fine.",
    stat: "IPX4", unit: "", serif: "sweat resistant", label: "WHY IT'S WORTH IT" },
  { id: "s5", kind: "video", src: "s5_talk.mp4", len: 4.05, voice: "s5.wav", voiceLen: 3.87,
    text: "Today's price and the link are in the description. Would you buy these?" },
];
const END = 1.6; // end card seconds, overlapping the last shot's final 0.5 s
const starts: number[] = [];
SEGS.reduce((t, s) => (starts.push(t), t + s.len), 0);
const LAST_END = starts[starts.length - 1] + SEGS[SEGS.length - 1].len;
export const TOTAL_FRAMES = Math.round((LAST_END + END - 0.5) * FPS);
const F = (s: number) => Math.round(s * FPS);
const XFADE = 8; // frames of overlap between shots

/* ---------- presenter footage: slow push-in, soft fade between shots ---------- */
const Footage: React.FC<{ src: string; dur: number }> = ({ src, dur }) => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ opacity: interpolate(f, [0, XFADE], [0, 1], clamp) }}>
      <AbsoluteFill style={{ scale: `${interpolate(f, [0, dur], [1.0, 1.06], { ...clamp, easing: soft })}` }}>
        <OffthreadVideo src={staticFile(src)} muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />
      </AbsoluteFill>
      {/* scrim so captions read on any background */}
      <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(0,0,0,0.35) 0%, transparent 14%, transparent 52%, rgba(0,0,0,0.82) 100%)" }} />
    </AbsoluteFill>
  );
};

/* ---------- product close-up from the brand photo ---------- */
const Glow: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ background: "#09090B" }}>
      <div style={{ position: "absolute", width: 1300, height: 1300, borderRadius: 1300, left: -300, top: 100,
        background: "radial-gradient(circle, rgba(245,181,68,0.22), transparent 65%)",
        translate: `${Math.sin(f / 70) * 120}px ${Math.cos(f / 90) * 80}px` }} />
      <div style={{ position: "absolute", width: 1400, height: 1400, borderRadius: 1400, left: 200, top: 800,
        background: "radial-gradient(circle, rgba(99,102,241,0.2), transparent 65%)",
        translate: `${Math.cos(f / 80) * 140}px ${Math.sin(f / 60) * 90}px` }} />
      {new Array(50).fill(0).map((_, i) => (
        <div key={i} style={{ position: "absolute", left: random("x" + i) * 1080,
          top: (random("y" + i) * 1920 - f * (0.4 + random("v" + i)) + 1920) % 1920,
          width: 3, height: 3, borderRadius: 3, background: INK, opacity: 0.1 + random("o" + i) * 0.15 }} />
      ))}
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 45%, transparent 50%, rgba(0,0,0,0.55) 100%)" }} />
    </AbsoluteFill>
  );
};

const Reveal: React.FC<{ at: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ at, children, style }) => {
  const f = useCurrentFrame();
  return (
    <div style={{ overflow: "hidden", paddingBottom: "0.1em", ...style }}>
      <div style={{ translate: interpolate(f, [at, at + 14], ["0px 110%", "0px 0%"], { ...clamp, easing: ease }),
        filter: `blur(${interpolate(f, [at, at + 10], [8, 0], clamp)}px)` }}>{children}</div>
    </div>
  );
};

const Label: React.FC<{ at: number; text: string; top: number }> = ({ at, text, top }) => {
  const f = useCurrentFrame();
  const w = interpolate(f, [at, at + 16], [0, 70], { ...clamp, easing: ease });
  return (
    <div style={{ position: "absolute", top, width: "100%", display: "flex", justifyContent: "center", alignItems: "center",
      gap: 22, fontFamily: MONO, fontWeight: 500, fontSize: 36, letterSpacing: "0.28em", color: AMBER,
      opacity: interpolate(f, [at, at + 10], [0, 1], clamp) }}>
      <span style={{ width: w, height: 2, background: AMBER }} />{text}<span style={{ width: w, height: 2, background: AMBER }} />
    </div>
  );
};

const Insert: React.FC<{ seg: Seg; dur: number }> = ({ seg, dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({ frame: f, fps, config: { damping: 18, stiffness: 90, mass: 0.9 } });
  const size = 700;
  const drift = interpolate(f, [0, dur], [0, 1], clamp);
  return (
    <AbsoluteFill style={{ opacity: interpolate(f, [0, XFADE], [0, 1], clamp) }}>
      <Glow />
      <Label at={4} text={seg.label ?? ""} top={210} />
      <div style={{ position: "absolute", left: 540 - size / 2, top: 360, width: size, height: size,
        scale: `${interpolate(enter, [0, 1], [0.7, 1]) * interpolate(drift, [0, 1], [1, 1.05])}`,
        opacity: interpolate(f, [0, 8], [0, 1], clamp),
        translate: `0px ${interpolate(enter, [0, 1], [120, 0]) + Math.sin(f / 18) * -14}px`,
        perspective: 1400 }}>
        <div style={{ position: "absolute", left: "16%", right: "16%", bottom: -30, height: 50, borderRadius: "50%",
          background: "rgba(0,0,0,0.75)", filter: "blur(24px)" }} />
        <div style={{ width: "100%", height: "100%",
          rotate: `y ${interpolate(enter, [0, 1], [-28, 0]) + Math.sin(f / 26) * 9}deg` }}>
          <Img src={staticFile("product0.png")} style={{ width: "100%", height: "100%", objectFit: "contain" }} />
          {/* light sweep across the product */}
          <div style={{ position: "absolute", inset: 0, overflow: "hidden",
            WebkitMaskImage: `url(${staticFile("product0.png")})`, WebkitMaskSize: "contain",
            WebkitMaskRepeat: "no-repeat", WebkitMaskPosition: "center" }}>
            <div style={{ position: "absolute", top: -300, width: 160, height: 1400,
              background: "linear-gradient(90deg, transparent, rgba(255,255,255,0.35), transparent)", rotate: "18deg",
              translate: interpolate(f, [10, 40], ["-400px 0px", "1000px 0px"], { ...clamp, easing: soft }) }} />
          </div>
        </div>
      </div>
      <div style={{ position: "absolute", top: 1110, width: "100%", display: "flex", justifyContent: "center",
        alignItems: "baseline", gap: 26 }}>
        <Reveal at={10}>
          <span style={{ fontFamily: SANS, fontWeight: 800, fontSize: 190, letterSpacing: "-0.05em", color: INK, lineHeight: 1 }}>{seg.stat}</span>
          {seg.unit ? <span style={{ fontFamily: MONO, fontWeight: 700, fontSize: 42, letterSpacing: "0.16em", color: AMBER, marginLeft: 14 }}>{seg.unit}</span> : null}
        </Reveal>
      </div>
      <Reveal at={16} style={{ position: "absolute", top: 1300, width: "100%", textAlign: "center",
        fontFamily: SERIF, fontStyle: "italic", fontSize: 92, color: INK }}>{seg.serif}</Reveal>
    </AbsoluteFill>
  );
};

/* ---------- captions, lit word by word as she speaks ---------- */
const Caption: React.FC<{ text: string; voiceFrames: number; insert: boolean }> = ({ text, voiceFrames, insert }) => {
  const f = useCurrentFrame() - 4; // voice starts a few frames in
  const words = text.split(" ");
  const weights = words.map((w) => w.length + 2);
  const total = weights.reduce((a, b) => a + b, 0);
  let acc = 0;
  const at = weights.map((w) => { const s = (acc / total) * voiceFrames; acc += w; return s; });
  return (
    <div style={{ position: "absolute", top: insert ? 1500 : 1430, left: 90, right: 90, textAlign: "center",
      fontFamily: SANS, fontWeight: 650, fontSize: 58, lineHeight: 1.22, color: INK,
      textShadow: "0 3px 20px rgba(0,0,0,0.65)", opacity: interpolate(f, [-4, 2], [0, 1], clamp) }}>
      {words.map((w, i) => {
        const on = f >= at[i];
        const current = on && (i === words.length - 1 || f < at[i + 1]);
        return (
          <span key={i} style={{ display: "inline-block", marginRight: 15, color: current ? AMBER : INK,
            opacity: on ? 1 : 0.55, translate: `0px ${interpolate(f, [at[i], at[i] + 5], [10, 0], clamp)}px` }}>{w}</span>
        );
      })}
    </div>
  );
};

const Pill: React.FC<{ text: string; side: "left" | "right" }> = ({ text, side }) => (
  <div style={{ position: "absolute", top: 70, [side]: 48, padding: "12px 22px", borderRadius: 40,
    background: "rgba(10,10,12,0.55)", border: "1px solid rgba(244,241,234,0.25)", backdropFilter: "blur(8px)",
    fontFamily: MONO, fontWeight: 600, fontSize: 26, letterSpacing: "0.18em", color: INK }}>{text}</div>
);

const EndCard: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ opacity: interpolate(f, [0, 10], [0, 1], clamp) }}>
      <Glow />
      <Label at={6} text="DEALCIRCUIT" top={760} />
      <Reveal at={8} style={{ position: "absolute", top: 860, width: "100%", textAlign: "center",
        fontFamily: SERIF, fontStyle: "italic", fontSize: 150, color: INK, lineHeight: 1 }}>Link in bio</Reveal>
      <div style={{ position: "absolute", top: 1060, width: "100%", textAlign: "center", fontFamily: MONO,
        fontWeight: 500, fontSize: 36, letterSpacing: "0.2em", color: "rgba(244,241,234,0.6)",
        opacity: interpolate(f, [16, 26], [0, 1], clamp) }}>DEALCIRCUIT.IN</div>
    </AbsoluteFill>
  );
};

const Progress: React.FC = () => {
  const f = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  return <div style={{ position: "absolute", top: 0, left: 0, height: 6, background: AMBER,
    width: `${interpolate(f, [0, durationInFrames - 1], [0, 100], clamp)}%` }} />;
};

export const Presenter: React.FC = () => {
  const total = TOTAL_FRAMES;
  return (
    <AbsoluteFill style={{ background: "#000", overflow: "hidden" }}>
      {SEGS.map((s, i) => {
        const from = F(starts[i]);
        const dur = F(s.len) + (i < SEGS.length - 1 ? XFADE : 0);
        return (
          <Sequence key={s.id} name={s.id} from={from} durationInFrames={dur} layout="absolute-fill">
            {s.kind === "video" ? <Footage src={s.src!} dur={dur} /> : <Insert seg={s} dur={dur} />}
          </Sequence>
        );
      })}
      {SEGS.map((s, i) => (
        <Sequence key={"c" + s.id} from={F(starts[i])} durationInFrames={F(s.len)} layout="absolute-fill">
          <Caption text={s.text} voiceFrames={F(s.voiceLen)} insert={s.kind === "insert"} />
        </Sequence>
      ))}
      <Sequence from={F(LAST_END - 0.5)} durationInFrames={total - F(LAST_END - 0.5)} layout="absolute-fill">
        <EndCard />
      </Sequence>
      <Pill text="AI PRESENTER" side="left" />
      <Sequence from={0} durationInFrames={Math.round(total / 3) + 15} layout="absolute-fill">
        <Pill text="AFFILIATE" side="right" />
      </Sequence>
      <Progress />
      {SEGS.map((s, i) => (
        <Sequence key={"v" + s.id} from={F(starts[i] + 0.15)} durationInFrames={F(s.voiceLen) + 4}>
          <Audio src={staticFile(s.voice)} />
        </Sequence>
      ))}
      <Audio src={staticFile("Immersed.mp3")} volume={(f) => interpolate(f, [0, 15, total - 20, total], [0, 0.1, 0.1, 0], clamp)} />
    </AbsoluteFill>
  );
};
