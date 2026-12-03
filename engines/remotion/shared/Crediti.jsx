import { AbsoluteFill, useVideoConfig } from 'remotion';

// Testi delle dichiarazioni: copia esatta delle regole del preset.
const dichiarazioneVoce = (voce) => {
  if (voce.tipo === 'clonata') return `Voce sintetica generata con IA a partire dalla voce di ${voce.persona}, con il suo consenso.`;
  if (voce.tipo === 'registrata') return `Voce: ${voce.persona}.`;
  if (voce.persona) return `Voce sintetica di ${voce.persona} generata con IA (${voce.modello}).`;
  return `Voce sintetica generata con IA (${voce.modello}).`;
};

export const Crediti = ({ crediti }) => {
  const { width } = useVideoConfig();
  const scala = Math.max(width / 1920, 0.6);
  const licenza = crediti.licenza ? `${crediti.licenza.codice} — ${crediti.licenza.url}` : 'Licenza da definire';
  const righe = [];
  if (crediti.autori && crediti.autori.length) {
    const etichetta = crediti.autori.length === 1 ? 'Autore' : 'Autori';
    righe.push(`${etichetta}: ${crediti.autori.join(', ')}.`);
  }
  for (const elemento of crediti.elementi || []) {
    let riga = elemento.cosa;
    if (elemento.autore) riga += ` — ${elemento.autore}`;
    if (elemento.fonte) riga += ` (${elemento.fonte})`;
    righe.push(`${riga}: ${elemento.licenza}.`);
  }
  const esclusi = (crediti.elementi || []).filter((elemento) => elemento.esclusa_da_cc);
  if (esclusi.length) righe.push(`Esclusi dalla licenza Creative Commons: ${esclusi.map((elemento) => elemento.cosa).join(', ')}.`);
  for (const voce of crediti.voci || []) righe.push(dichiarazioneVoce(voce));

  return (
    <AbsoluteFill style={{ backgroundColor: '#0f172a', color: '#e2e8f0', fontFamily: 'DejaVu Sans, sans-serif', padding: 80 * scala, justifyContent: 'center' }}>
      <h1 style={{ color: '#f8fafc', fontSize: 84 * scala, margin: '0 0 24px' }}>Licenza e crediti</h1>
      {crediti.titolo ? <p style={{ color: '#38bdf8', fontSize: 44 * scala, margin: '0 0 32px' }}>{crediti.titolo}</p> : null}
      <p style={{ fontSize: 36 * scala, margin: '0 0 16px' }}>Licenza: {licenza}</p>
      {righe.map((riga, indice) => <p key={indice} style={{ fontSize: 30 * scala, margin: '0 0 10px' }}>{riga}</p>)}
    </AbsoluteFill>
  );
};
