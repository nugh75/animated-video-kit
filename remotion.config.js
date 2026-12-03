import fs from 'node:fs';
import path from 'node:path';
import { Config } from '@remotion/cli/config';

Config.setVideoImageFormat('jpeg');
Config.setOverwriteOutput(true);

// Chromium già pronto: variabile REMOTION_BROWSER_EXECUTABLE, file locale
// .remotion-browser o browser scaricato da scripts/setup-render.sh.
const browserFile = path.join(process.cwd(), '.remotion-browser');
const browser = (fs.existsSync(browserFile) ? fs.readFileSync(browserFile, 'utf8').trim() : '')
  || process.env.REMOTION_BROWSER_EXECUTABLE || '';
if (browser && fs.existsSync(browser)) Config.setBrowserExecutable(browser);

// Alias Webpack per disaccoppiare il framework pubblico dal sub-repo privato custom/.
// Se custom/Root.jsx non è presente (es. clone del solo repo pubblico), usa il fallback vuoto.
const customRoot = path.join(process.cwd(), 'custom', 'Root.jsx');
const emptyRoot = path.join(process.cwd(), 'engines', 'remotion', 'CustomRootEmpty.jsx');

Config.overrideWebpackConfig((current) => ({
  ...current,
  resolve: {
    ...current.resolve,
    alias: {
      ...(current.resolve?.alias || {}),
      '@comune': path.join(process.cwd(), 'engines', 'remotion', 'shared'),
      '@custom-root': fs.existsSync(customRoot) ? customRoot : emptyRoot,
    },
  },
}));
