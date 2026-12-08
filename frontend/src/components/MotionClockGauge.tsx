import { animate, motion } from "framer-motion";
import { useEffect, useState } from "react";

interface MotionClockGaugeProps {
  percentage: number;
  passThreshold: number;
  passed: boolean;
  questionsCorrect: number;
  totalQuestions: number;
}

export function MotionClockGauge({
  percentage,
  passThreshold,
  passed,
  questionsCorrect,
  totalQuestions,
}: MotionClockGaugeProps) {
  const clamped = Math.max(0, Math.min(100, percentage));
  const [displayPct, setDisplayPct] = useState(0);

  useEffect(() => {
    const controls = animate(0, clamped, {
      duration: 1.25,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: (latest) => setDisplayPct(latest),
    });
    return () => controls.stop();
  }, [clamped]);

  const size = 240;
  const center = size / 2;
  const radius = 88;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - clamped / 100);

  const tone = passed
    ? {
        strokeStart: "#10B981",
        strokeEnd: "#06B6D4",
        badgeClass: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
        label: "PASSED",
        glow: "drop-shadow(0 0 12px rgba(16, 185, 129, 0.45))",
      }
    : clamped >= 50
      ? {
          strokeStart: "#F59E0B",
          strokeEnd: "#FB923C",
          badgeClass: "border-amber-500/40 bg-amber-500/15 text-amber-300",
          label: "BORDERLINE",
          glow: "drop-shadow(0 0 12px rgba(245, 158, 11, 0.4))",
        }
      : {
          strokeStart: "#F43F5E",
          strokeEnd: "#FB7185",
          badgeClass: "border-rose-500/40 bg-rose-500/15 text-rose-300",
          label: "NEEDS REVIEW",
          glow: "drop-shadow(0 0 12px rgba(244, 63, 94, 0.4))",
        };

  const ticks = Array.from({ length: 60 }, (_, idx) => {
    const angle = (idx * 6 - 90) * (Math.PI / 180);
    const isMajor = idx % 5 === 0;
    const innerR = isMajor ? 104 : 107;
    const outerR = 113;
    return {
      x1: center + innerR * Math.cos(angle),
      y1: center + innerR * Math.sin(angle),
      x2: center + outerR * Math.cos(angle),
      y2: center + outerR * Math.sin(angle),
      isMajor,
    };
  });

  const sweepDeg = (clamped / 100) * 360;

  return (
    <div className="flex flex-col items-center justify-center">
      <div className="relative flex items-center justify-center">
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="overflow-visible">
          <defs>
            <linearGradient id="motionClockGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor={tone.strokeStart} />
              <stop offset="100%" stopColor={tone.strokeEnd} />
            </linearGradient>
          </defs>

          {/* 60 Chronograph Perimeter Ticks */}
          {ticks.map((t, i) => (
            <line
              key={i}
              x1={t.x1}
              y1={t.y1}
              x2={t.x2}
              y2={t.y2}
              stroke={t.isMajor ? "#475569" : "#1E293B"}
              strokeWidth={t.isMajor ? 2 : 1}
              strokeLinecap="round"
            />
          ))}

          {/* Base Track Ring */}
          <circle
            cx={center}
            cy={center}
            r={radius}
            fill="none"
            stroke="#1E293B"
            strokeWidth={12}
          />

          {/* Animated Motion Arc */}
          <motion.circle
            cx={center}
            cy={center}
            r={radius}
            fill="none"
            stroke="url(#motionClockGrad)"
            strokeWidth={12}
            strokeLinecap="round"
            strokeDasharray={circumference}
            initial={{ strokeDashoffset: circumference }}
            animate={{ strokeDashoffset: dashOffset }}
            transition={{ duration: 1.25, ease: [0.22, 1, 0.36, 1] }}
            transform={`rotate(-90 ${center} ${center})`}
            style={{ filter: tone.glow }}
          />

          {/* Sweeping Clock Hand Tip */}
          <motion.g
            initial={{ rotate: 0 }}
            animate={{ rotate: sweepDeg }}
            transition={{ duration: 1.25, ease: [0.22, 1, 0.36, 1] }}
            style={{ originX: `${center}px`, originY: `${center}px` }}
          >
            <circle
              cx={center}
              cy={center - radius}
              r={5}
              fill="#F8FAFC"
              stroke={tone.strokeEnd}
              strokeWidth={2.5}
            />
          </motion.g>
        </svg>

        {/* Center Readout */}
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="font-mono text-4xl font-extrabold tracking-tight text-white">
            {displayPct.toFixed(1)}%
          </span>
          <span
            className={`mt-2 rounded-full border px-3 py-0.5 text-[11px] font-bold tracking-wider ${tone.badgeClass}`}
          >
            {tone.label}
          </span>
        </div>
      </div>

      <p className="mt-2 text-xs text-slate-400">
        Pass Threshold: <span className="font-semibold text-slate-200">{passThreshold}%</span> •{" "}
        <span className="font-semibold text-slate-200">
          {questionsCorrect}/{totalQuestions}
        </span>{" "}
        Topics Verified
      </p>
    </div>
  );
}
