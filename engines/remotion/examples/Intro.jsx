import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';

// Ogni valore animato deriva dal frame corrente: niente CSS transition né timer.
export const Intro = ({ titolo, sottotitolo }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width } = useVideoConfig();
  const entrata = spring({ frame, fps, config: { damping: 200 } });
  const linea = interpolate(frame, [10, 40], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const uscita = interpolate(frame, [durationInFrames - 20, durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const scala = width / 1920;

  return (
    <AbsoluteFill style={{ backgroundColor: '#0f172a', justifyContent: 'center', alignItems: 'center', fontFamily: 'DejaVu Sans, sans-serif', opacity: uscita }}>
      <div style={{ transform: `translateY(${(1 - entrata) * 80}px)`, opacity: entrata, textAlign: 'center', padding: 80 * scala }}>
        <h1 style={{ color: '#f8fafc', fontSize: 120 * Math.max(scala, 0.75), margin: 0 }}>{titolo}</h1>
        <div style={{ height: 8, background: '#38bdf8', margin: '32px auto', width: `${linea * 60}%` }} />
        <p style={{ color: '#94a3b8', fontSize: 48 * Math.max(scala, 0.75), margin: 0 }}>{sottotitolo}</p>
      </div>
    </AbsoluteFill>
  );
};
