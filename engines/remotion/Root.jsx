import { Composition } from 'remotion';
import { Intro } from './examples/Intro.jsx';
import { CustomCompositions } from '@custom-root';

const defaultProps = { titolo: 'Titolo del video', sottotitolo: 'Sottotitolo' };

// Una composizione = un video esportabile. Durata in frame: secondi × fps.
// Le composizioni personali/private vanno registrate in custom/Root.jsx (se presente).
export const RemotionRoot = () => (
  <>
    <CustomCompositions />
    <Composition id="Intro" component={Intro} durationInFrames={150} fps={30} width={1920} height={1080} defaultProps={defaultProps} />
    <Composition id="IntroVerticale" component={Intro} durationInFrames={150} fps={30} width={1080} height={1920} defaultProps={defaultProps} />
  </>
);
